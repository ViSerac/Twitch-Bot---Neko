"""!erotic — templated flirt generator with category-matched positions."""

from __future__ import annotations

import logging
import random

from neko.config import settings

EROTIC_EMOTES = [")))))", "MMMM", "FlushedOmega", "SEXO", "Flirt", "SnakeTwerk", "meandyou"]

# Positions with an assigned category for template selection
POSITIONS_WITH_CATEGORY = [
    ("cowgirl", "seated"),
    ("reverse cowgirl", "seated"),
    ("doggy style", "adventurous"),
    ("missionary", "gentle"),
    ("spooning", "cuddly"),
    ("standing", "standing"),
    ("lotus", "cuddly"),
    ("the bridge", "adventurous"),
    ("face to face", "gentle"),
    ("chair ride", "seated"),
    ("table action", "seated"),
    ("wall pin", "standing"),
    ("the pretzel", "intense"),
    ("lazy dog", "adventurous"),
    ("prone bone", "intense"),
    ("butterfly", "gentle"),
    ("flatiron", "intense"),
    ("side-by-side", "cuddly"),
    ("the slide", "adventurous"),
    ("edge-of-the-bed", "seated"),
    ("the split", "adventurous"),
    ("the bounce", "adventurous"),
    ("the press", "standing"),
    ("the grind", "seated"),
]

POSITIONS = [p for p, _ in POSITIONS_WITH_CATEGORY]
_positions_by_category: dict[str, list[str]] = {}
for _p, _cat in POSITIONS_WITH_CATEGORY:
    _positions_by_category.setdefault(_cat, []).append(_p)

TEMPLATES_BY_CATEGORY = {
    "gentle": [
        '{user} sighs softly: "i keep picturing {target} in {position}…" {e_choice}',
        '{user} murmurs to {target}: "we could try {position}, real slow" {e_choice}',
        '{user} smiles: "honestly, {position} seems too sweet for {target}" {e_choice}',
    ],
    "seated": [
        '{user} leans in and whispers to {target}: "ever been on top for {position}?" {e_choice}',
        '{user} grins: "chair or table, {target}? {position} works everywhere" {e_choice}',
        '{user} teases: "i dare you to own {position}, {target}" {e_choice}',
    ],
    "standing": [
        '{user} nudges {target}: "standing situations like {position} get wild, right?" {e_choice}',
        '{user} smirks: "one quick {position} and we\'re both breathless {target}" {e_choice}',
        '{user} whispers: "wall, door, or desk — {position} fits them all, especially {target}" {e_choice}',
    ],
    "adventurous": [
        '{user} laughs: "dangerous idea — {target} trying {position} — chaotic good" {e_choice}',
        '{user} whispers to {target}: "we\'re flirting with reckless when {position} enters the chat" {e_choice}',
        '{user} grins at {target}: "you, me, and a reckless {position} — say yes" {e_choice}',
    ],
    "intense": [
        '{user} leans forward: " {position} with {target} would be... intense. you sure?" {e_choice}',
        '{user} types slow: "if {target} can handle {position}, i\'m impressed" {e_choice}',
        '{user} challenges {target}: "bet you can\'t keep up in {position}" {e_choice}',
    ],
    "cuddly": [
        '{user} smiles warmly: "imagine a gentle {position} with {target} tonight" {e_choice}',
        '{user} whispers: "soft, slow {position} is the move — {target} would love it" {e_choice}',
        '{user} nudges chat: "cuddle into {position} with {target} and never leave" {e_choice}',
    ],
}

FALLBACK_TEMPLATES = [
    '{user} teases {target}: "sooo… {position}? yes/no?" {e_choice}',
    '{user} flirts: "i can already picture {target} trying {position}…" {e_choice}',
]


async def cmd_erotic(cmd) -> None:
    """Usage: !erotic <username>"""
    room = cmd.room.name.lower()
    user = getattr(cmd.user, "name", "someone")
    target_raw = getattr(cmd, "parameter", None)

    if not target_raw:
        await cmd.chat.send_message(room, f"{user}, usage: !erotic <username>")
        return

    target = str(target_raw).strip()
    if not target:
        await cmd.chat.send_message(room, f"{user}, please specify someone.")
        return
    if target.lower() == user.lower():
        await cmd.chat.send_message(room, f"{user} tried to flirt with themselves Gayge")
        return

    position = random.choice(POSITIONS)
    category = next((cat for p, cat in POSITIONS_WITH_CATEGORY if p == position), None)
    e_choice = random.choice(EROTIC_EMOTES)

    category_templates = TEMPLATES_BY_CATEGORY.get(category, [])
    template = random.choice(category_templates or FALLBACK_TEMPLATES)

    try:
        message = template.format(user=user, target=target, position=position, e_choice=e_choice)
    except KeyError as ke:
        logging.warning("Erotic template formatting missing key: %s", ke)
        message = f"{user} gives {target} a flirty look {e_choice}"

    await cmd.chat.send_message(room, message[: settings.max_message_length])
