"""Shared Emotemon helpers: emote lookup, display names, message truncation."""

from __future__ import annotations

import re
from typing import Dict, Optional

from neko.commands.emotemon.data import (
    BREED_ONLY,
    EMOTE_SPAWN_POOL_GEN1,
    EMOTE_SPAWN_POOL_GEN2,
    EMOTE_SPAWN_POOL_GEN3,
)
from neko.commands.emotemon.models import EmoteStat, Player

EMOTE_ALIASES: Dict[str, str] = {
    "diraction": "ROFLMAO",
}

MESSAGE_LIMIT = 450


def normalize_emote(alias: str) -> str:
    """Canonical emote ID for an alias (case-insensitive)."""
    return EMOTE_ALIASES.get(alias.lower(), alias)


def truncate_message(message: str, limit: int = MESSAGE_LIMIT) -> str:
    if len(message) <= limit:
        return message
    return message[: limit - 27] + "...Message too big peepoBOOM"


def is_protected_interaction(player_name: str, emote_obj) -> bool:
    """Blocks BigWunkus from interacting with ELPERMASSACRE."""
    if not emote_obj:
        return False
    return player_name.lower() == "bigwunkus" and emote_obj.emote_id.upper() == "ELPERMASSACRE"


def find_active_emote_by_id_or_nick(player: Optional[Player], emote_id: str) -> Optional[EmoteStat]:
    """Find emote in the active roster only (not backpack)."""
    if not player:
        return None
    for em in player.emotes:
        if em.emote_id.lower() == emote_id.lower() or em.nickname.lower() == emote_id.lower():
            return em
    return None


def find_emote_by_id_or_nick(player: Optional[Player], emote_input: str) -> Optional[EmoteStat]:
    """Find emote by ID or nickname across active roster and backpack."""
    if not player:
        return None

    emote_input_lower = emote_input.lower()
    for em in player.emotes:
        if em.emote_id.lower() == emote_input_lower or em.nickname.lower() == emote_input_lower:
            return em
    for em in player.backpack_emotes:
        if em.emote_id.lower() == emote_input_lower or em.nickname.lower() == emote_input_lower:
            return em
    return None


def emote_display_name(em: EmoteStat) -> str:
    return f"{em.emote_id} {em.nickname}" if em.nickname else em.emote_id


def display_name_with_suffix(em: EmoteStat) -> str:
    """Display name plus markers for active potion effects."""
    parts = [em.emote_id]
    if em.berserk:
        parts.append("ssj00")
    if em.wisdom:
        parts.append("MathTime00")
    if em.nickname:
        parts.append(em.nickname)
    return " ".join(parts)


def get_all_emote_ids() -> set[str]:
    """All emote IDs across every pool (lowercase)."""
    all_emotes = set()
    for pool in (EMOTE_SPAWN_POOL_GEN1, EMOTE_SPAWN_POOL_GEN2, EMOTE_SPAWN_POOL_GEN3, BREED_ONLY):
        for emote in pool:
            all_emotes.add(emote["emote_id"].lower())
    return all_emotes


def is_valid_nickname(nickname: str) -> tuple[bool, str]:
    """Validate a nickname. Returns (is_valid, error_message)."""
    if not nickname or nickname.strip() == "":
        return False, "Nickname cannot be empty."

    if len(nickname) > 15:
        return False, "Nickname too long (max 15 characters)."

    all_emote_ids = get_all_emote_ids()
    if any(emote_id in nickname.lower() for emote_id in all_emote_ids):
        return False, "Nicknames cannot contain emote names."

    if re.search(r"([^\w\s])\1{3,}", nickname):
        return False, "Nickname cannot contain spammy symbols, don't be a je_ek NOPERS"

    return True, ""


def nickname_is_already_used(nickname: str, players_dict: Dict[str, Player]) -> bool:
    for player in players_dict.values():
        for emote in player.emotes + player.backpack_emotes:
            if emote.nickname.lower() == nickname.lower():
                return True
    return False
