"""Per-user chat easter eggs and the secondary message handler.

Each trigger is intentionally hardcoded per user (community in-jokes), with
its own cooldown persisted through neko.core.cooldowns' JSON store.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timedelta

from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.core.chat_filter import replace_emojis_with_emotes
from neko.core.cooldowns import (
    COOLDOWN,
    DIRACTION_COOLDOWN,
    FARNSI_COOLDOWN,
    FLOOTER_COOLDOWN,
    JAVA_COOLDOWN,
    RPERLISH2_COOLDOWN,
    load_last_time,
    save_last_time,
)
from neko.db.memory import (
    load_roll_count,
    load_roll_success_count,
    save_roll_count,
    save_roll_success_count,
)
from neko.db.users import is_user_role

HIDDEN_FILE = settings.base_path / "hidden_times.json"

# ── !diraction / !diractioff translator toggle ───────────────────────────

translation_enabled = False
translation_counter = defaultdict(int)


async def diraction_command(cmd: ChatCommand):
    global translation_enabled
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
    translation_enabled = True
    translation_counter.clear()
    await cmd.chat.send_message(cmd.room.name, "ROFLMAO👍")


async def diractioff_command(cmd: ChatCommand):
    global translation_enabled
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
    translation_enabled = False
    translation_counter.clear()
    await cmd.chat.send_message(cmd.room.name, "ROFLMAO👎")


# ── France facts (farnsi trigger) ────────────────────────────────────────

FRANCE_FACTS = [
    # good / interesting
    {"text": "The winner of the Grand Prix de la Baguette in Paris supplies baguettes to the Élysée Palace for a year.", "bad": False},
    {"text": "Musée d'Orsay used to be a Beaux-Arts railway station; today it houses one of the largest collections of Impressionist art.", "bad": False},
    {"text": "The Montgolfier brothers' 1783 hot-air balloon flight was essentially the first manned free flight in history.", "bad": False},
    {"text": "There's an entire Parisian museum dedicated to the city's sewers — yes, you can tour the sewers of Paris.", "bad": False},
    {"text": "The French decree defining 'baguette de tradition' sets simple rules on ingredients and technique — bread law, basically.", "bad": False},
    {"text": "The word 'restaurant' was popularized in Paris in the 18th century as eateries serving restorative broths appeared.", "bad": False},
    {"text": "The TGV is not just fast: it was purpose-built for high-speed rail and changed long-distance travel culture in France.", "bad": False},
    {"text": "The Académie Française still debates new words and sometimes formally objects to obvious Anglicisms.", "bad": False},
    {"text": "Decimal time (10 hours/day, 100 minutes/hour) was briefly introduced during the Revolution — it didn't last, but it was tried.", "bad": False},
    {"text": "Some tiny French villages keep highly local traditions (giant vegetables, whimsical festivals) that outsiders find delightfully weird.", "bad": False},
    {"text": "I ran out of french trivia so fuck you farnsi instead", "bad": True},

    # bad / spiteful
    {"text": "Many French are irritated when Americans call fries 'French fries' — Belgians loudly claim the real origin.", "bad": True},
    {"text": "Sunday shopping rules and early closures in many towns still frustrate tourists who expect 24/7 convenience.", "bad": True},
    {"text": "Strikes are a recurring part of French life; trains, airports or services sometimes stop for national protest days.", "bad": True},
    {"text": "The 2010 public face-covering ban is still controversial and grates on people who see it as heavy-handed.", "bad": True},
    {"text": "French bureaucracy loves paperwork: some simple tasks can still require an obnoxious stack of forms and stamps.", "bad": True},
    {"text": "Talking taxes can be awkward: social contributions and taxes in France are often higher than in many neighbouring countries.", "bad": True},
    {"text": "Many Parisians secretly (or not so secretly) resent tourists who treat Paris like a photo backdrop and nothing else.", "bad": True},
    {"text": "Some French take great offense at sloppy French—using 'tu' too quickly or mangling formal address is a social faux pas.", "bad": True},
    {"text": "Telling a French person that 'French toast' or 'French fries' are French inventions will probably start an argument.", "bad": True},
    {"text": "Paris is consistently among the most expensive cities for housing and eating out — locals dislike 'tourist prices' everywhere.", "bad": True},
    {"text": "I ran out of french trivia so fuck you farnsi instead", "bad": True},
]

TRIVIA_ANIME_CHEERS_SUFFIXES = (
    "You got this, {user}! Show them you're the chosen one, just like Shinji (but with more confidence)! 😆",
    "Don't run away! Don't run away! Face the anime trivia like an absolute legend {user}! 😆",
    "This is your AT Field of knowledge {user}, nothing can break through if you believe! 😆",
    "You're about to sync at 400% with anime knowledge {user}! Just don't go full EVA-01 berserk mode! 😆",
    "I'd totally cheer for you from inside an Entry Plug {user}! Go, go, anime genius! 😆",
    "Misato believes in you, I believe in you, Pen-Pen believes in you—so don't let us down {user}! 😆🐧",
    "Even Gendo would push up his glasses in approval if you ace this trivia {user}! 😏",
    "You're the main character today {user}! Time to shine like an EVA-01 awakening moment! 😆",
    "Trivia battles are just like EVA fights—strategy {user}, courage, and maybe a little screaming! 😆",
    "Congratulations {user}! 🎉…Wait, too soon? Answer first, then I'll give you the full Rei-style clap! 😘",
)


def _cooldown_expired(key: str, cooldown_seconds: float) -> bool:
    """Check the JSON-store cooldown for `key` and arm it when expired."""
    last_time = load_last_time(key)
    now = time.time()
    remaining = max(0, cooldown_seconds - (now - last_time))
    logging.debug(f"Remaining cooldown for {key}: {timedelta(seconds=remaining)}")
    if remaining <= 0:
        save_last_time(key, now)
        return True
    return False


async def on_message_print(msg_event):
    """Secondary MESSAGE handler: console log + hardcoded per-user triggers."""
    print(f"{msg_event.user.name}: {msg_event.text}")

    user_lower = msg_event.user.name.lower()
    text = msg_event.text or ""

    if text.lower().strip() == "title pogplant":
        await msg_event.chat.send_message(msg_event.room, "TITLE POGPLANT")

    if text.lower().strip() == "!ping" and user_lower == "sumboi_":
        await msg_event.chat.send_message(msg_event.room, "!pong")

    # NOTE: as in the original, this compares the lowercased text to "ROFLMAO",
    # so it never fires — the JSON-cooldown diraction echo below covers it.
    if text.lower().strip() == "ROFLMAO" and user_lower == "diraction":
        await msg_event.chat.send_message(msg_event.room, "ROFLMAO")

    if user_lower == "farnsi" and "MinorSpellingMistake" in text.strip():
        choice = random.choice(["LMAO", "LIMAO"])
        await msg_event.chat.send_message(msg_event.room, f"Nice typo farnsi {choice}")

    if user_lower == "nightbot" and "has given some love to NekomancerMeow's toes" in text.strip():
        match = re.search(r"^(.*?) has given", text.strip())
        if match:
            name = match.group(1).strip()
            await msg_event.chat.send_message(
                msg_event.room,
                f"Omg! {name} is giving love and smooches to my cute toes FeelsWowMan I just showered, enjoy them sweetie...",
            )

    # ErrantDoge's 999 roll tracker
    if user_lower == "nightbot" and "ErrantDoge has rolled" in text.strip():
        roll_match = re.search(r"ErrantDoge has rolled (\d+)\s*/\s*999", text)
        if roll_match:
            if roll_match.group(1) == "999":
                success_count = await load_roll_success_count() + 1
                await save_roll_success_count(success_count)
                await msg_event.chat.send_message(
                    msg_event.room,
                    f"ErrantDoge has won the 999 roll {success_count} times YIPEE "
                    "I always believed in you FeelsStrongMan . o O ( Copege )",
                )
            else:
                failed_count = await load_roll_count()
                # one-time legacy correction carried over from the original data
                if failed_count == 50:
                    failed_count += 2970
                failed_count += 1
                await save_roll_count(failed_count)
                if failed_count % 10 == 0:
                    await msg_event.chat.send_message(
                        msg_event.room, f"ErrantDoge failed the 999 roll {failed_count} times. Copege"
                    )

    if user_lower == "soccernamlak" and _cooldown_expired("soccernamlak", COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "soccy cutie arrived catKISS")
        logging.info(f"Automatically triggered soccy response in {msg_event.room}")

    if user_lower == "diraction" and _cooldown_expired("diraction", DIRACTION_COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "ROFLMAO")
        logging.info(f"Automatically triggered diraction response in {msg_event.room}")

    if user_lower == "flooter" and _cooldown_expired("flooter", FLOOTER_COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "VIBE")
        logging.info(f"Automatically triggered flooter response in {msg_event.room}")

    if "java" in text.lower() and _cooldown_expired("java_trigger", JAVA_COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "J word  UHMM")
        logging.info(f"Triggered Java response in {msg_event.room}")

    if user_lower == "farnsi" and _cooldown_expired("farnsi", FARNSI_COOLDOWN):
        chosen = random.choice(FRANCE_FACTS)
        emote = "EEKUM" if chosen.get("bad") else "DoroHump"
        message = f"{emote}  {chosen['text']} {emote}  Intéressant, non? {emote} "
        await msg_event.chat.send_message(msg_event.room, message)
        logging.info(f"Automatically triggered farnsi fact in {msg_event.room} (bad={chosen.get('bad')})")

    # pigawatts: once per calendar day, announce the day name (weekdays only)
    if user_lower == "pigawatts":
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            if load_last_time("pigawatts_day") != today:
                save_last_time("pigawatts_day", today)
                day_name = datetime.now().strftime("%A")

                if day_name in ("Saturday", "Sunday"):
                    return

                emote = "fridayNight" if day_name == "Friday" else "pepeW"
                incoming = text.strip().lower()
                expected = f"{day_name.lower()} {emote.lower()}"

                if incoming == expected:
                    await msg_event.chat.send_message(msg_event.room, f"It is indeed {day_name} {emote}")
                else:
                    await msg_event.chat.send_message(msg_event.room, f"{day_name} {emote}")

                logging.info(f"Pigawatts daily trigger fired ({day_name} {emote}) in {msg_event.room}")
        except Exception:
            logging.exception("Error in pigawatts daily trigger")

    # hidden_alice: track how long she was gone; announce 24h+ absences
    if user_lower == "hidden_alice":
        try:
            now_ts = time.time()

            data = {}
            if HIDDEN_FILE.exists():
                try:
                    data = json.loads(HIDDEN_FILE.read_text(encoding="utf-8")) or {}
                except Exception:
                    data = {}

            entry = data.get("hidden_alice", {})
            if isinstance(entry, (int, float)):
                last_ts = float(entry)
                best = 0.0
            else:
                last_ts = float(entry.get("last", 0.0))
                best = float(entry.get("best", 0.0))

            gap = now_ts - last_ts if last_ts > 0 else 0
            if last_ts and gap > 24 * 3600:
                secs = int(round(gap))
                days, rem = divmod(secs, 86400)
                hours, rem = divmod(rem, 3600)
                minutes, secs = divmod(rem, 60)
                if days > 0:
                    human = f"{days}d" + (f" {hours}h" if hours else "") + (f" {minutes}m" if minutes else "")
                elif hours > 0:
                    human = f"{hours}:{minutes:02d}:{secs:02d}"
                elif minutes > 0:
                    human = f"{minutes}m {secs}s"
                else:
                    human = f"{secs}s"

                msg = f"hidden_alice was hidden for {human} 🫣"
                if gap > best:
                    msg += " thats a new record peepoGolfClap"
                    best = gap
                await msg_event.chat.send_message(msg_event.room, msg)

            data["hidden_alice"] = {"last": now_ts, "best": float(best)}
            try:
                dir_ = str(HIDDEN_FILE.parent)
                os.makedirs(dir_, exist_ok=True)
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=dir_, delete=False) as tf:
                    json.dump(data, tf)
                    tmp = tf.name
                os.replace(tmp, str(HIDDEN_FILE))
            except Exception:
                logging.exception("Failed to save hidden_times.json")
        except Exception:
            logging.exception("inline hidden_alice handler error")

    if user_lower == "daguava" and _cooldown_expired("daguava", COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "daguaga MONCH")
        logging.info(f"Automatically triggered daguava response in {msg_event.room}")

    if user_lower == "strawberrypanties" and _cooldown_expired("strawberrypanties", COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "🍓✨ StrawberryPanties arrived ✨🍓")
        logging.info(f"Automatically triggered strawberrypanties response in {msg_event.room}")

    if user_lower == "rperlish2" and _cooldown_expired("rperlish2", RPERLISH2_COOLDOWN):
        await msg_event.chat.send_message(msg_event.room, "rperlish2 BlargNaut")
        logging.info(f"Automatically triggered rperlish2 response in {msg_event.room}")

    if text.lower().strip() == "!trivia anime":
        cheer = random.choice(TRIVIA_ANIME_CHEERS_SUFFIXES).format(user=msg_event.user.name)
        await asyncio.sleep(5)
        await msg_event.chat.send_message(msg_event.room, replace_emojis_with_emotes(cheer))
