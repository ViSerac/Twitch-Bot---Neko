"""Sliding-window per-user rate limiting for messages, commands and captures."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque

# kind -> (limit, window_seconds)
RATE_LIMITS = {
    "message": (5, 10),   # 5 messages per 10s
    "command": (3, 10),   # 3 non-capture commands per 10s
    "capture": (30, 60),  # generous so spawn events aren't blocked
}

_user_buckets = defaultdict(lambda: defaultdict(deque))


def _prune_deque(dq: deque, window: float) -> None:
    cutoff = time.monotonic() - window
    while dq and dq[0] < cutoff:
        dq.popleft()


def allow_rate(user: str, kind: str) -> bool:
    """True if the action is allowed (limit not exceeded)."""
    user = (user or "").lower()
    if kind not in RATE_LIMITS:
        kind = "message"
    limit, window = RATE_LIMITS[kind]
    dq = _user_buckets[user][kind]
    _prune_deque(dq, window)
    if len(dq) < limit:
        dq.append(time.monotonic())
        return True
    return False


async def enforce_user_cooldown(username: str, event=None, kind: str = "message") -> bool:
    """Returns True when the action should be BLOCKED.

    For commands/captures, tries to send a short warning to chat.
    """
    try:
        allowed = allow_rate(username, kind)
    except Exception:
        # On unexpected errors be permissive to avoid breaking UX
        return False

    if allowed:
        return False

    try:
        if event is not None and kind in ("command", "capture"):
            chat_inst = getattr(event, "chat", None)
            if chat_inst is not None and hasattr(chat_inst, "send_message"):
                try:
                    await chat_inst.send_message(
                        f"{(username or '')}, you're sending commands too quickly. Please wait a moment."
                    )
                except Exception:
                    pass
    except Exception:
        pass

    return True
