"""Shared in-memory runtime state.

Kept in one place so commands, events and background tasks mutate the same
objects instead of scattering module-level globals.
"""

from __future__ import annotations

from datetime import datetime

START_TIME = datetime.now()

# Rolling window of recent chat messages (capped at 20 in on_message)
message_history: list[dict] = []
MESSAGE_HISTORY_LIMIT = 20

# Per-room counters for !bstatus
message_count: dict[str, int] = {}
last_bot_activation: dict[str, datetime] = {}

# Commands disabled at runtime (mirrors the disabled_commands table + !bot off)
disabled_commands: set[str] = set()
