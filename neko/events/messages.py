"""Primary chat message handler: rate limits, command dispatch, AI mentions."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime

from neko.commands import easter_eggs
from neko.commands.emotemon import battle
from neko.commands.gambling import award_passive_points_for_speaking
from neko.commands.registry import command_dispatcher
from neko.commands.utility import deliver_pending_reminders
from neko.config import settings
from neko.core import runtime
from neko.core.chat_filter import filter_message, replace_emojis_with_emotes
from neko.core.cooldowns import check_cooldown
from neko.core.messaging import bot_active, commands_allowed_in
from neko.core.rate_limit import enforce_user_cooldown
from neko.db.memory import update_response_memory
from neko.db.users import is_user_banned, is_user_role, track_interaction
from neko.integrations.moonmoon_api import IGNORED_BOTS
from neko.integrations.ollama import clean_qwen_response, qwen_handler

BOT_MENTION_RE = re.compile(r"\b(nekomancermeow|nekomeow|nekomancer)\b", re.IGNORECASE)

# Gacha-chat easter egg state
GACHA_TRIGGER_USERS = ("hawke", "eufie2", "thegoldscythe")
GACHA_TRIGGER_THRESHOLD = 10
GACHA_TRIGGER_COOLDOWN = 3600 * 12
last_gacha_trigger = 0.0


def _make_cmd(chat, room, user, verb: str, parameter: str = ""):
    """Minimal ChatCommand stand-in to reuse command handlers from events."""

    class FakeCmd:
        pass

    cmd = FakeCmd()
    cmd.chat = chat
    cmd.room = room
    cmd.user = user
    cmd.verb = verb
    cmd.parameter = parameter
    return cmd


async def on_ready(event):
    print(f"✅ Bot is ready! Joining channels: {', '.join(settings.channels)}")
    for room in settings.channels:
        await event.chat.join_room(room)


async def on_message(event):
    global last_gacha_trigger

    room_name = getattr(event.room, "name", None)
    room_name = room_name.lower() if isinstance(room_name, str) else None

    if not commands_allowed_in(room_name):
        return

    chat_inst = event.chat
    username = (event.user.name or "").lower()
    message = event.text or ""

    asyncio.create_task(award_passive_points_for_speaking(username))

    try:
        # 1. Initial checks
        if not bot_active.get(room_name, True) and not message.lower().startswith("!bot"):
            return

        if username == settings.bot_nick or await is_user_banned(username):
            return

        # Deliver pending reminders as soon as the user shows up (before command
        # handling so `!remind` itself doesn't skip delivery)
        try:
            await deliver_pending_reminders(chat_inst, event.room, username)
        except Exception:
            logging.exception("Failed to deliver pending reminders")

        # 2. Commands first — each kind has its own rate-limit bucket
        text = event.text or ""
        if text.startswith("!"):
            cmd = text.lstrip("!").split()[0].lower()
            kind = "capture" if cmd.endswith("pture") else "command"
            if await enforce_user_cooldown(username, event=event, kind=kind):
                logging.debug(f"Ignoring {kind} from {username} due to rate limit")
                return
            await command_dispatcher(event)
            return

        # Non-command messages: message rate limit + bot filter
        if await enforce_user_cooldown(username, event=event, kind="message"):
            logging.debug(f"Ignoring message from {username} due to rate limit")
            return

        if username in IGNORED_BOTS:
            return

        # 3. History tracking (rolling window)
        runtime.message_count[room_name] = runtime.message_count.get(room_name, 0) + 1
        runtime.message_history.append(
            {
                "user": event.user.name,
                "text": event.text,
                "time": datetime.now().isoformat(),
                "channel": room_name,
            }
        )
        del runtime.message_history[: -runtime.MESSAGE_HISTORY_LIMIT]

        await command_dispatcher(event)

        # 4. Bot mention -> AI personality reply
        if BOT_MENTION_RE.search(message):
            await track_interaction(username)

            final_response = None
            try:
                if not await is_user_role(username, "is_god"):
                    on_cd, remaining = await check_cooldown("qwen", username, 30, 30)
                    if on_cd:
                        logging.info(f"Cooldown active for {username}. Remaining: {remaining}s")
                        return

                prompt = BOT_MENTION_RE.sub("", message).strip()
                if not prompt:
                    return

                response = await qwen_handler(prompt)
                final_response = clean_qwen_response(response or "")
                final_response = replace_emojis_with_emotes(final_response)
                if final_response.endswith("."):
                    final_response = final_response[:-1]
                final_response = filter_message(final_response)

            except Exception as e:
                logging.error(f"Qwen generation failed: {e}")
                final_response = None  # never leak error text to chat

            finally:
                if final_response:
                    await chat_inst.send_message(room_name, username + " " + final_response)
                    if all(msg not in final_response for msg in ["DinkDonk", "scrajj", "Error"]):
                        await update_response_memory(final_response)

        # 5. Gacha-chat easter egg
        counts = sum(
            1 for msg in runtime.message_history if msg["user"].lower() in GACHA_TRIGGER_USERS
        )
        if counts >= GACHA_TRIGGER_THRESHOLD:
            if time.time() - last_gacha_trigger > GACHA_TRIGGER_COOLDOWN:
                await chat_inst.send_message(room_name, "Gacha chat arrived peepoCheering")
                last_gacha_trigger = time.time()
                runtime.message_history.clear()

        # 6. diraction "ROFLMAO" translator
        if username == "diraction" and message == "ROFLMAO":
            # During the boss join window: auto-join with the ROFLMAO emote
            if battle.BOSS_JOIN_OPEN:
                from neko.commands.emotemon import world

                p = world.players.get(username)
                if p:
                    em = next((e for e in p.emotes if e.emote_id == "ROFLMAO"), None)
                    if em:
                        battle.participants[username] = em
                        battle.moves[username] = "Strong"
                return

            # Outside the join window: alternate myemotes / emoteinfo when enabled
            if easter_eggs.translation_enabled:
                from neko.commands.emotemon.roster import emoteinfo_command, my_emotes_command

                easter_eggs.translation_counter[username] += 1
                if easter_eggs.translation_counter[username] % 2 == 1:
                    fake_cmd = _make_cmd(chat_inst, event.room, event.user, "myemotes")
                    return await my_emotes_command(fake_cmd)
                fake_cmd = _make_cmd(chat_inst, event.room, event.user, "emoteinfo", "ROFLMAO")
                return await emoteinfo_command(fake_cmd)

            return

    except Exception:
        logging.error("Critical error in on_message", exc_info=True)
