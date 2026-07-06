"""Command cooldowns.

Two mechanisms, kept separate on purpose:

- DB-backed cooldowns (`check_cooldown`): global + per-user, used by regular
  commands. Gods bypass them entirely.
- JSON file trigger times (`load_last_time`/`save_last_time`): lightweight
  per-key timestamps used by the per-user chat easter eggs.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from neko.config import settings
from neko.db.pool import acquire_conn
from neko.db.users import is_user_role

# ── Easter-egg trigger-time file ─────────────────────────────────────────

COOLDOWN_FILE: Path = settings.base_path / "cooldowns.json"

# Cooldown durations (seconds) for the per-user easter eggs
COOLDOWN = 24 * 60 * 60
DIRACTION_COOLDOWN = 60
FLOOTER_COOLDOWN = 60 * 30
RPERLISH2_COOLDOWN = 60 * 60
FARNSI_COOLDOWN = 60 * 60 * 6
JAVA_COOLDOWN = 60


def load_last_time(user: str) -> float:
    """Last trigger time for `user` from the cooldowns file (0 if unknown)."""
    if COOLDOWN_FILE.exists():
        try:
            data = json.loads(COOLDOWN_FILE.read_text(encoding="utf-8"))
            return data.get(user, 0)
        except (json.JSONDecodeError, KeyError):
            return 0
    return 0


def save_last_time(user: str, last_time: float) -> None:
    data = {}
    if COOLDOWN_FILE.exists():
        try:
            data = json.loads(COOLDOWN_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    data[user] = last_time
    COOLDOWN_FILE.parent.mkdir(parents=True, exist_ok=True)
    COOLDOWN_FILE.write_text(json.dumps(data), encoding="utf-8")


# ── DB-backed command cooldowns ──────────────────────────────────────────


async def check_cooldown(
    command: str, user: str, global_cd: float, user_cd: float
) -> tuple[bool, float]:
    """Check-and-arm the cooldown for `command`.

    Returns (on_cooldown, seconds_remaining). When not on cooldown, both the
    global and the per-user timestamps are updated in the same call.
    Gods always bypass.
    """
    if await is_user_role(user, "is_god"):
        return False, 0

    now = datetime.now()
    now_ts = now.timestamp()
    user = user.lower()

    async with acquire_conn() as conn:
        last_global = await conn.fetchval(
            "SELECT last_used FROM cooldowns WHERE command = $1 AND username = 'global'",
            command,
        )
    if last_global:
        elapsed = now_ts - last_global.timestamp()
        if elapsed < global_cd:
            return True, global_cd - elapsed

    async with acquire_conn() as conn:
        last_user = await conn.fetchval(
            "SELECT last_used FROM cooldowns WHERE command = $1 AND username = $2",
            command,
            user,
        )
    if last_user:
        elapsed = now_ts - last_user.timestamp()
        if elapsed < user_cd:
            return True, user_cd - elapsed

    async with acquire_conn() as conn:
        await conn.execute(
            """
            INSERT INTO cooldowns (username, command, last_used) VALUES
            ('global', $1, $2),
            ($3, $1, $2)
            ON CONFLICT (username, command) DO UPDATE
            SET last_used = EXCLUDED.last_used
            """,
            command,
            now,
            user,
        )

    return False, 0


async def update_cooldown(command: str, user: str) -> None:
    """Arm the cooldown for a single user (upsert last_used = now)."""
    now = datetime.now()
    async with acquire_conn() as conn:
        await conn.execute(
            """
            INSERT INTO cooldowns (command, username, last_used)
            VALUES ($1, $2, $3)
            ON CONFLICT (command, username)
            DO UPDATE SET last_used = EXCLUDED.last_used
            """,
            command,
            user,
            now,
        )
