"""Outgoing message pipeline and per-channel gating.

All bot output funnels through `safe_send_message`, which enforces a global
send cooldown and a fail-safe: nothing is sent to a channel that is live or
where the bot was toggled off. `patch_send` installs this pipeline over
chat.send_message once, at startup.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timedelta
from typing import Optional

import functools

from twitchAPI.chat import ChatCommand
from twitchAPI.chat.middleware import BaseCommandMiddleware

from neko.config import settings
from neko.db.users import is_user_banned

MESSAGE_COOLDOWN = timedelta(seconds=settings.message_cooldown_seconds)

# ── Per-channel runtime state ────────────────────────────────────────────

# True == channel is currently live (polled by the live-status task)
live_channels: dict[str, bool] = {ch.lower(): False for ch in settings.channels}

# Manual per-channel on/off switch (!bot on/off)
bot_active: dict[str, bool] = {ch.lower(): True for ch in settings.channels}


def commands_allowed_in(channel: Optional[str]) -> bool:
    """True if commands/sends are allowed in `channel`.

    Requires the channel to be offline AND the bot to be active there.
    """
    if not channel:
        return True
    ch = channel.lower()
    return (not live_channels.get(ch, False)) and bot_active.get(ch, True)


# ── Send queue ───────────────────────────────────────────────────────────

_last_message_time = datetime.min
_message_locks: dict[int, asyncio.Lock] = {}
_message_locks_guard = threading.Lock()


async def _get_message_lock() -> asyncio.Lock:
    """Lazily create an asyncio.Lock bound to the current running loop."""
    loop_id = id(asyncio.get_running_loop())
    lock = _message_locks.get(loop_id)
    if lock is None:
        lock = asyncio.Lock()
        with _message_locks_guard:
            lock = _message_locks.setdefault(loop_id, lock)
    return lock


async def safe_send_message(chat, room, message: str) -> None:
    """Send with global cooldown and the commands_allowed_in fail-safe."""
    global _last_message_time

    try:
        room_name = room.lower() if isinstance(room, str) else getattr(room, "name", str(room)).lower()
    except Exception:
        room_name = str(room).lower()

    if not commands_allowed_in(room_name):
        logging.debug(f"Blocked (fail-safe) send to {room_name}: channel live or bot disabled.")
        return

    lock = await _get_message_lock()
    async with lock:
        wait = (MESSAGE_COOLDOWN - (datetime.utcnow() - _last_message_time)).total_seconds()
        if wait > 0:
            await asyncio.sleep(wait)

        try:
            await chat._raw_send(room, text=message)
        except AttributeError:
            logging.warning("chat._raw_send missing; falling back to chat.send_message.")
            await chat.send_message(room, text=message)

        _last_message_time = datetime.utcnow()


def patch_send(chat) -> None:
    """Route chat.send_message through safe_send_message.

    The original implementation is preserved as chat._raw_send.
    """
    chat._raw_send = chat.send_message

    async def patched_send(room, *args, text=None, **kwargs):
        msg = text if text is not None else (args[0] if args else None)
        if not msg:
            return
        await safe_send_message(chat, room, msg)

    chat.send_message = patched_send


# ── Command gating ───────────────────────────────────────────────────────


def require_live_and_on(func):
    """Block command execution when the channel is live or the bot is off."""

    @functools.wraps(func)
    async def wrapper(cmd_event, *args, **kwargs):
        room = None
        if hasattr(cmd_event, "room"):
            try:
                room = cmd_event.room.name.lower()
            except Exception:
                room = str(cmd_event.room).lower()
        if not commands_allowed_in(room):
            logging.info(f"Command '{func.__name__}' is disabled in room '{room}' (live or bot off).")
            return
        return await func(cmd_event, *args, **kwargs)

    return wrapper


class BannedUserMiddleware(BaseCommandMiddleware):
    """Blocks any ChatCommand from users with is_banned = TRUE."""

    def __init__(self, execute_blocked_handler=None):
        self.execute_blocked_handler = execute_blocked_handler

    async def can_execute(self, command: ChatCommand) -> bool:
        return not await is_user_banned(command.user.name.lower())

    async def was_executed(self, command: ChatCommand) -> None:
        pass


class LiveSilenceMiddleware(BaseCommandMiddleware):
    """Blocks all commands while the channel is live (or the bot is off)."""

    async def can_execute(self, command: ChatCommand) -> bool:
        room = None
        try:
            room = getattr(command.room, "name", None)
            if isinstance(room, str):
                room = room.lower()
        except Exception:
            room = None
        return commands_allowed_in(room)

    async def was_executed(self, command: ChatCommand) -> None:
        pass
