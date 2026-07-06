"""Global Emotemon on/off toggle, persisted across restarts."""

from __future__ import annotations

import functools
import json
import logging
import os

from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.core import runtime
from neko.db.pool import acquire_conn
from neko.db.users import is_user_role

STATE_FILE = settings.game_path / "emotemon_state.json"

# Runtime flag; loaded from disk at startup
ENABLED = True

# Every chat command belonging to the mini-game (used by the on/off toggle)
EMOTEMON_COMMANDS = [
    "capture", "join", "move", "loot", "rankemotes", "rankmvp", "swap", "myemotes", "deademotes",
    "release", "emotelist", "emoteinfo", "upgrade", "tutorial", "usepotion", "myheads", "ascend",
    "patchnotes", "backpack", "randomizeemote", "store", "remove", "nickname", "market", "buy",
    "sell", "hold", "unhold", "holding", "summon", "starter", "fixstats", "swapemote", "pity",
    "breed", "me", "ei", "u", "up", "re", "se", "balls",
]


def is_enabled() -> bool:
    return ENABLED


def load_state() -> None:
    global ENABLED
    try:
        if STATE_FILE.exists():
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            ENABLED = bool(data.get("enabled", True))
            logging.info(f"[Emotemon] loaded state: enabled={ENABLED}")
    except Exception:
        logging.exception("[Emotemon] failed to load state; defaulting to enabled")


def save_state() -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps({"enabled": bool(ENABLED)}), encoding="utf-8")
        logging.info(f"[Emotemon] saved state: enabled={ENABLED}")
    except Exception:
        logging.exception("[Emotemon] failed to save state")


async def emotemon_permitted(command_name: str, channel: str) -> bool:
    """True if this emotemon command is allowed in this channel.

    Checks the global toggle and the disabled_commands table. On DB failure,
    fails closed.
    """
    if not ENABLED:
        return False

    channel = (channel or "").lower()
    try:
        async with acquire_conn() as conn:
            row = await conn.fetchrow(
                "SELECT 1 FROM disabled_commands WHERE command = $1 AND channel = $2 LIMIT 1",
                command_name,
                channel,
            )
            return row is None
    except Exception:
        logging.exception("emotemon_permitted: DB check failed; defaulting to False")
        return False


def emotemon_required(command_name: str):
    """Decorator: silently block the command when emotemon is disabled."""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(cmd, *args, **kwargs):
            room = (cmd.room.name if getattr(cmd, "room", None) else "").lower()
            if not await emotemon_permitted(command_name, room):
                return
            return await func(cmd, *args, **kwargs)

        return wrapper

    return decorator


async def emotemon_command(cmd: ChatCommand):
    """!emotemon on|off|status — toggles the whole mini-game (admin/god)."""
    global ENABLED

    room = cmd.room.name.lower()
    user = cmd.user.name.lower()

    if not (await is_user_role(user, "is_admin") or await is_user_role(user, "is_god")):
        await cmd.chat.send_message(room, f"Fuck you {cmd.user.name}")
        return

    param = (cmd.parameter or "").strip().lower()
    if not param:
        await cmd.chat.send_message(room, "Usage: !emotemon on|off|status")
        return

    if param == "status":
        await cmd.chat.send_message(room, f"Emotemon enabled: {ENABLED}")
        return

    if param not in ("on", "off"):
        await cmd.chat.send_message(room, "Usage: !emotemon on|off|status")
        return

    ENABLED = param == "on"
    save_state()

    # Mirror the toggle into the per-channel disabled_commands table
    async with acquire_conn() as conn:
        if not ENABLED:
            for c in EMOTEMON_COMMANDS:
                try:
                    await conn.execute(
                        """INSERT INTO disabled_commands (command, channel)
                           VALUES ($1, $2) ON CONFLICT (command, channel) DO NOTHING""",
                        c,
                        room,
                    )
                except Exception:
                    logging.exception("Failed to insert disabled command %s for %s", c, room)
            runtime.disabled_commands.update(EMOTEMON_COMMANDS)
        else:
            for c in EMOTEMON_COMMANDS:
                try:
                    await conn.execute(
                        "DELETE FROM disabled_commands WHERE command = $1 AND channel = $2", c, room
                    )
                except Exception:
                    logging.exception("Failed to delete disabled command %s for %s", c, room)
            for c in EMOTEMON_COMMANDS:
                runtime.disabled_commands.discard(c)

    await cmd.chat.send_message(room, f"Emotemon is now {'ENABLED' if ENABLED else 'DISABLED'} in {room}.")
    logging.info(f"[Emotemon] toggled by {user} in {room}: enabled={ENABLED}")
