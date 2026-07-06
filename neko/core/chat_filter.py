"""Outgoing-message content filter.

Blocks or rewrites bot responses containing banned words, spam patterns or
troll bait before they reach chat. Word lists live in neko.config.moderation.
"""

from __future__ import annotations

import logging
import re
from functools import wraps

from neko.config.moderation import (
    BANNABLE_REGEX_PATTERNS,
    BANNED_WORDS,
    DANGEROUS_PARAMETERS,
    EMOJI_TO_EMOTE,
)

_COMPILED_WORDS = [
    re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE) for word in BANNED_WORDS
]
_COMPILED_PATTERNS = [
    re.compile(pattern, re.IGNORECASE | re.MULTILINE) for pattern in BANNABLE_REGEX_PATTERNS
]

REPLACEMENT_TEXT = "nаm"  # note: cyrillic 'а' so it never matches the NaM filter itself


def _is_spam_pattern(message: str) -> bool:
    """Heuristic spam checks: punctuation floods and alternating token patterns."""
    no_space = re.sub(r"\s+", "", message)

    if len(no_space) > 10:
        punct_ratio = len(re.findall(r"[^\w\s]", no_space)) / len(no_space)
        if punct_ratio > 0.7:
            return True

    if len(message) > 15:
        tokens = message.split()
        if len(tokens) >= 6:
            for pattern_length in range(1, min(3, len(tokens) // 2) + 1):
                if _has_alternating_pattern(tokens, pattern_length):
                    return True

    return False


def _has_alternating_pattern(tokens: list[str], pattern_length: int) -> bool:
    if len(tokens) < pattern_length * 3:
        return False
    pattern = tokens[:pattern_length]
    for i in range(pattern_length, len(tokens), pattern_length):
        if tokens[i : i + pattern_length] != pattern:
            return False
    return True


def filter_message(message: str) -> str:
    """Replace banned words/patterns with the replacement text."""
    if not message or not message.strip():
        return message

    if _is_spam_pattern(message):
        return REPLACEMENT_TEXT

    filtered = message
    lower_msg = message.lower()
    for pattern in _COMPILED_WORDS:
        if pattern.search(lower_msg):
            filtered = pattern.sub(REPLACEMENT_TEXT, filtered)
    for pattern in _COMPILED_PATTERNS:
        if pattern.search(filtered):
            filtered = pattern.sub(REPLACEMENT_TEXT, filtered)
    return filtered


def is_message_banned(message: str) -> bool:
    """True if the message contains banned content (no rewriting)."""
    if not message or not message.strip():
        return False
    if _is_spam_pattern(message):
        return True
    lower_msg = message.lower()
    if any(p.search(lower_msg) for p in _COMPILED_WORDS):
        return True
    return any(p.search(message) for p in _COMPILED_PATTERNS)


def ban_wrapper(fn):
    """Command decorator: intercepts every send_message inside the command and
    blocks banned content, answering "Fuck you <user>" instead.

    Captures cmd.user.name at call time so concurrent commands don't leak
    each other's usernames.
    """

    @wraps(fn)
    async def wrapper(cmd, *args, **kwargs):
        orig_send = cmd.chat.send_message
        user_name = cmd.user.name

        async def filtered_send(room, message, *a, **k):
            text = " ".join(str(x) for x in message) if isinstance(message, list) else str(message)

            param = getattr(cmd, "parameter", None)
            if param and param.lower().strip() in DANGEROUS_PARAMETERS:
                await orig_send(room, f"Fuck you {user_name}")
                return

            if is_message_banned(text):
                logging.warning(f"Blocked message from {user_name}: {text[:100]}...")
                await orig_send(room, f"Fuck you {user_name}")
                return

            return await orig_send(room, message, *a, **k)

        cmd.chat.send_message = filtered_send
        try:
            return await fn(cmd, *args, **kwargs)
        finally:
            cmd.chat.send_message = orig_send

    return wrapper


def replace_emojis_with_emotes(response: str) -> str:
    """Replace emojis with Twitch emotes, ensuring proper spacing."""
    for emoji, emote in EMOJI_TO_EMOTE.items():
        response = re.sub(rf"\s*{re.escape(emoji)}\s*", f" {emote} ", response)
    return response
