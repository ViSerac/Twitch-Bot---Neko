"""Utility commands: jokes, love messages (!onred), chatter count, reminders."""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections import defaultdict, deque
from typing import Dict

import aiohttp
from jokeapi import Jokes
from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.core.chat_filter import ban_wrapper
from neko.db.pool import acquire_conn

# Set at bootstrap so commands can call the Helix API
twitch_global = None


def set_twitch(twitch) -> None:
    global twitch_global
    twitch_global = twitch


# ── Jokes (!joke / !jpg) ─────────────────────────────────────────────────

JOKES_CACHE_FILE = settings.base_path / "recent_jokes.json"
RECENT_JOKES_KEPT = 100

_recent_jokes: Dict[str, deque] = defaultdict(lambda: deque(maxlen=RECENT_JOKES_KEPT))
_recent_jokes_set: Dict[str, set] = defaultdict(set)


def load_recent_jokes() -> None:
    if not JOKES_CACHE_FILE.exists():
        return
    try:
        data = json.loads(JOKES_CACHE_FILE.read_text(encoding="utf-8"))
        for room, jokes in data.items():
            _recent_jokes[room] = deque(jokes, maxlen=RECENT_JOKES_KEPT)
            _recent_jokes_set[room] = set(jokes)
    except Exception as e:
        logging.warning(f"Failed to load recent jokes cache: {e}")


def save_recent_jokes() -> None:
    try:
        data = {room: list(dq) for room, dq in _recent_jokes.items()}
        JOKES_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        JOKES_CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        logging.warning(f"Failed to save recent jokes cache: {e}")


def _is_duplicate(room_name: str, text: str) -> bool:
    return text in _recent_jokes_set[room_name]


def _add_recent(room_name: str, text: str) -> None:
    dq = _recent_jokes[room_name]
    s = _recent_jokes_set[room_name]
    if len(dq) >= dq.maxlen:
        s.discard(dq.popleft())
    dq.append(text)
    s.add(text)
    save_recent_jokes()  # persist immediately (small file)


async def jokes_api(cmd: ChatCommand):
    """!joke — random dad joke (icanhazdadjoke 90% / JokeAPI 10%), deduped per room."""
    provider_weights = ("jokeapi", "icanhaz")
    weights = (0.1, 0.9)
    room_name = cmd.room.name

    async def _fetch_icanhaz(session):
        headers = {"Accept": "application/json", "User-Agent": "NekomancerMeow"}
        try:
            async with session.get("https://icanhazdadjoke.com/", headers=headers, timeout=6) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("joke")
        except Exception:
            pass
        return None

    max_attempts = 6
    last_fetched_joke = None

    async with aiohttp.ClientSession() as session:
        for _ in range(max_attempts):
            provider = random.choices(provider_weights, weights=weights, k=1)[0]
            joke_text = None

            if provider == "icanhaz":
                joke_text = await _fetch_icanhaz(session)
            else:
                try:
                    j = await Jokes()
                    res = await j.get_joke(
                        blacklist=["nsfw", "religious", "racist", "sexist", "explicit"],
                        joke_type="single",
                        category=["misc", "dark", "pun", "spooky", "christmas"],
                    )
                    joke_text = res.get("joke") if isinstance(res, dict) else None
                except Exception:
                    pass

            if not joke_text:
                await asyncio.sleep(0.12)
                continue

            last_fetched_joke = joke_text

            if not _is_duplicate(room_name, joke_text):
                _add_recent(room_name, joke_text)
                await cmd.chat.send_message(room_name, joke_text + " 4Head")
                return

            await asyncio.sleep(0.12)

        if last_fetched_joke:
            if not _is_duplicate(room_name, last_fetched_joke):
                _add_recent(room_name, last_fetched_joke)
            await cmd.chat.send_message(room_name, last_fetched_joke + " 4Head")


# ── !onred love messages ─────────────────────────────────────────────────

ONRED_TOKEN_FILE = settings.base_path / "onred_tokens.json"
ONRED_TOKEN_CHANCE = 0.05

ONRED_MESSAGES = list(dict.fromkeys([
    "FeelsGoodMan I super love you, {username}! PogChamp <3",
    "FeelsGoodMan {username}, love for you, bud! <3",
    "FeelsGoodMan {username}, you are the source of my joy, the center of my world, and the whole of my heart <3",
    "FeelsGoodMan You're extraordinary {username}. I love you <3",
    "FeelsGoodMan I really love you, {username}! <3",
    "FeelsGoodMan {username}, I love you <3",
    "FeelsGoodMan I Love you {username}. Ehehe~ <3",
    "FeelsGoodMan You're a gift to all of us, {username}. We love you <3",
    "FeelsGoodMan You should be loved more often {username}. I love you <3",
    "FeelsGoodMan {username}, we're lucky to have you in our lives. Love you! <3",
    "FeelsGoodMan {username}, keep reading to reveal a special message!-----I love you! <3",
    "FeelsGoodMan You're awesome, {username}, I love you <3",
    "FeelsGoodMan {username}, I tried to think of way to describe how much I love you, but my love for you defies all words <3",
    "FeelsGoodMan {username}, you're really something special <3",
    "FeelsGoodMan Love for you, {username}! <3",
    "FeelsGoodMan You deserve a hug right now, {username}, I love you <3",
    "FeelsGoodMan Love ya, {username} <3",
    "FeelsGoodMan {username}, I love your style B)",
    "FeelsGoodMan {username}, our relationship is meant to be. Something that was written in the stars and drawn into our destiny <3",
    "FeelsGoodMan The world would be a better place if more people were like you, {username}! <3",
    "FeelsGoodMan {username}, when I see you, my heart always skips a beat <3",
    "FeelsGoodMan Hey, {username}, I love you <3",
    "FeelsGoodMan {username}, my heart is perfect because you are in it <3",
    "FeelsGoodMan {username}, I love you a lot ;)",
    "FeelsGoodMan Our community is better because {username} is here. We love you <3",
    "FeelsGoodMan You're loved, {username}. I love you <3",
    "FeelsGoodMan {username}, last night I looked up and matched each star with a reason why I love you; I was doing great, until I ran out of stars <3",
    "FeelsGoodMan {username}, you are the sun in my day, the wind in my sky, the waves in my ocean, and the beat in my heart <3",
    "FeelsGoodMan Being around you makes me happy, {username}. I love you <3",
    "FeelsGoodMan Much love, {username} <3",
    "FeelsGoodMan I love your smile, {username} <3",
    "FeelsGoodMan {username}, even after the stars go out and the tides no longer turn, I love you <3",
    "FeelsGoodMan If you look up loved in the dictionary, it's a picture of {username} <3",
]))

ONRED_TOKEN_MESSAGE = "FeelsGoodMan {username} just gained a love token! You now have {tokens} tokens! FeelsAmazingMan <3"

_onred_pool: list = []


def _load_onred_tokens() -> Dict[str, int]:
    if not ONRED_TOKEN_FILE.exists():
        return {}
    try:
        data = json.loads(ONRED_TOKEN_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        tokens = {}
        for key, value in data.items():
            try:
                tokens[str(key).lower()] = int(value)
            except (TypeError, ValueError):
                continue
        return tokens
    except (OSError, json.JSONDecodeError):
        return {}


def _save_onred_tokens(tokens: Dict[str, int]) -> None:
    try:
        ONRED_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        ONRED_TOKEN_FILE.write_text(json.dumps(tokens, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        logging.exception("Failed to save onred token file")


def _next_onred_message() -> str:
    """Shuffle-bag: no repeats until the whole pool has been used."""
    global _onred_pool
    if not _onred_pool:
        _onred_pool = ONRED_MESSAGES.copy()
        random.shuffle(_onred_pool)
    return _onred_pool.pop()


async def onred_command(cmd: ChatCommand):
    username = cmd.user.name
    token_key = username.lower()
    tokens = _load_onred_tokens()

    if random.random() < ONRED_TOKEN_CHANCE:
        current_tokens = int(tokens.get(token_key, 0)) + 1
        tokens[token_key] = current_tokens
        _save_onred_tokens(tokens)
        message = ONRED_TOKEN_MESSAGE.format(username=username, tokens=current_tokens)
    else:
        message = _next_onred_message().format(username=username)

    await cmd.chat.send_message(cmd.room, message)


# ── !lurkers chatter count ───────────────────────────────────────────────


@ban_wrapper
async def cmd_chatcount(cmd_event: ChatCommand):
    if twitch_global is None:
        return await cmd_event.chat.send_message(cmd_event.room, "Twitch API not ready scrajj")

    try:
        room_login = cmd_event.room.name.lower()

        broadcaster_user = None
        async for user in twitch_global.get_users(logins=[room_login]):
            broadcaster_user = user
            break
        if broadcaster_user is None:
            return await cmd_event.chat.send_message(cmd_event.room, "Could not resolve channel scrajj")

        bot_user = None
        async for user in twitch_global.get_users(logins=[settings.bot_nick]):
            bot_user = user
            break
        if bot_user is None:
            return await cmd_event.chat.send_message(cmd_event.room, "Could not resolve bot user scrajj")

        result = await twitch_global.get_chatters(
            broadcaster_id=broadcaster_user.id,
            moderator_id=bot_user.id,
        )

        total = getattr(result, "total", None)
        if total is None:
            return await cmd_event.chat.send_message(cmd_event.room, "Could not fetch chatters scrajj")

        await cmd_event.chat.send_message(
            cmd_event.room, f"There are currently {total} people in chat peepoDetective"
        )

    except Exception as e:
        logging.exception("[chatcount] Failed to fetch chatters: %s", str(e))
        await cmd_event.chat.send_message(
            cmd_event.room, f"Failed to fetch chatter count: {str(e)[:100]} scrajj"
        )


# ── Reminders (!remind) ──────────────────────────────────────────────────

REMINDER_BLOCKED_USERS = {"moonmoon"}
MAX_REMINDERS_PER_TARGET = 5


def _normalize_twitch_username(name: str) -> str:
    return (name or "").strip().lstrip("@").lower()


async def ensure_reminders_table_exists() -> None:
    """Reminders are scoped per channel: delivered only where they were created."""
    async with acquire_conn() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_reminders (
                id BIGSERIAL PRIMARY KEY,
                channel TEXT NOT NULL,
                target_username TEXT NOT NULL,
                author_username TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                delivered_at TIMESTAMPTZ,
                delivered_by TEXT
            );
            """
        )
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_chat_reminders_pending
            ON chat_reminders (channel, target_username, created_at)
            WHERE delivered_at IS NULL;
            """
        )


async def add_chat_reminder(channel: str, target_username: str, author_username: str, message: str) -> int:
    channel = _normalize_twitch_username(channel)
    target_username = _normalize_twitch_username(target_username)
    author_username = _normalize_twitch_username(author_username)
    message = (message or "").strip()

    if not channel or not target_username or not author_username or not message:
        raise ValueError("Invalid reminder payload")
    if target_username in REMINDER_BLOCKED_USERS:
        raise ValueError("Blocked reminder target")

    async with acquire_conn() as conn:
        pending = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM chat_reminders
            WHERE channel = $1 AND target_username = $2 AND delivered_at IS NULL
            """,
            channel,
            target_username,
        )
        if pending >= MAX_REMINDERS_PER_TARGET:
            raise OverflowError("Reminder limit reached")

        row = await conn.fetchrow(
            """
            INSERT INTO chat_reminders (channel, target_username, author_username, message)
            VALUES ($1, $2, $3, $4)
            RETURNING id;
            """,
            channel,
            target_username,
            author_username,
            message,
        )
        if not row:
            raise RuntimeError("Failed to create reminder")
        return int(row["id"])


async def deliver_pending_reminders(chat, room, username: str) -> int:
    """Deliver pending reminders for `username` in one message; returns count."""
    channel = _normalize_twitch_username(getattr(room, "name", room))
    username = _normalize_twitch_username(username)

    if not channel or not username:
        return 0

    async with acquire_conn() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """
                SELECT id, author_username, message, created_at
                FROM chat_reminders
                WHERE channel = $1 AND target_username = $2 AND delivered_at IS NULL
                ORDER BY created_at ASC, id ASC
                FOR UPDATE SKIP LOCKED
                LIMIT 5
                """,
                channel,
                username,
            )
            if not rows:
                return 0

            ids = [row["id"] for row in rows]
            await conn.execute(
                """
                UPDATE chat_reminders
                SET delivered_at = NOW(), delivered_by = $2
                WHERE id = ANY($1::bigint[])
                """,
                ids,
                username,
            )

    parts = [f"{row['author_username']}: {row['message']}" for row in rows]
    combined = f"{username} reminders: " + " | ".join(parts)
    if len(combined) > 450:
        combined = combined[:447] + "..."

    await chat.send_message(room, combined)
    return len(rows)


async def cmd_remind(cmd: ChatCommand):
    """!remind <user> <message> — delivered next time the target chats here."""
    room_name = getattr(cmd.room, "name", None)
    room_name = room_name.lower() if isinstance(room_name, str) else str(cmd.room).lower()

    raw = (cmd.parameter or "").strip()
    if not raw:
        await cmd.chat.send_message(cmd.room, "Usage: !remind <user> <message>")
        return

    parts = raw.split(None, 1)
    if len(parts) < 2:
        await cmd.chat.send_message(cmd.room, "Usage: !remind <user> <message>")
        return

    target = _normalize_twitch_username(parts[0])
    message = parts[1].strip()
    author = _normalize_twitch_username(cmd.user.name)

    if not target or not message:
        await cmd.chat.send_message(cmd.room, "Usage: !remind <user> <message>")
        return

    if target == author:
        await cmd.chat.send_message(cmd.room, "You can remind yourself, but that is still weird.")
        return

    try:
        reminder_id = await add_chat_reminder(room_name, target, author, message)
    except ValueError:
        await cmd.chat.send_message(cmd.room, f"{target} cannot receive reminders.")
        return
    except OverflowError:
        await cmd.chat.send_message(
            cmd.room, f"{target} already has {MAX_REMINDERS_PER_TARGET} pending reminders."
        )
        return
    except Exception:
        logging.exception("Failed to store reminder")
        await cmd.chat.send_message(cmd.room, "Couldn't save the reminder right now.")
        return

    await cmd.chat.send_message(
        cmd.room, f"Got it. I'll remind {target} the next time they appear here. [#{reminder_id}]"
    )


async def cmd_nekommands(cmd: ChatCommand):
    """!nekommands — list of general commands."""
    commands_list = [
        "!onliner", "!offliner", "!aussiefy", "!tinyfy", "!adminlist", "!gigauserlist", "!weather",
        "!oceanman", "!kingdom", "!nekoask", "!jeek", "!cumometer", "!hornymeter", "!zoomerfy",
        "!riddle", "!topneko", "!nekokiss", "!handhold", "!handshake", "!dab", "!send", "!cuddle",
        "!slap", "!hug", "!spit", "!bully", "!poop", "!pooproll", "!untuck", "!uwu", "!owo", "!kroom",
        "!pp", "!daguava", "!fish", "!choose", "!moonmeter", "!kroom", "!cagelight", "!erotic",
        "!dles", "!dumblist", "!gamble", "!leaderboards",
    ]
    await cmd.chat.send_message(cmd.room, f"Available commands: {', '.join(commands_list)}")
