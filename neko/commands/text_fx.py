"""Text-transform commands: !aussiefy (flip upside down) and !tinyfy (superscript)."""

from __future__ import annotations

import re

from twitchAPI.chat import ChatCommand

FLIP_DICT = {
    # Letters (lowercase)
    'a': 'ɐ', 'b': 'q', 'c': 'ɔ', 'd': 'p', 'e': 'ǝ',
    'f': 'ɟ', 'g': 'ƃ', 'h': 'ɥ', 'i': 'ᴉ', 'j': 'ɾ',
    'k': 'ʞ', 'l': 'l', 'm': 'ɯ', 'n': 'u', 'o': 'o',
    'p': 'd', 'q': 'b', 'r': 'ɹ', 's': 's', 't': 'ʇ',
    'u': 'n', 'v': 'ʌ', 'w': 'ʍ', 'x': 'x', 'y': 'ʎ', 'z': 'z',
    # Capital letters
    'A': '∀', 'B': 'ꓭ', 'C': 'Ɔ', 'D': 'ꓷ', 'E': 'Ǝ',
    'F': 'Ⅎ', 'G': 'ꓨ', 'H': 'H', 'I': 'I', 'J': 'ſ',
    'K': 'ꓘ', 'L': '˥', 'M': 'M', 'N': 'N', 'O': 'O',
    'P': 'Ԁ', 'Q': 'Ό', 'R': 'ꓤ', 'S': 'S', 'T': '⊥',
    'U': '∩', 'V': 'Λ', 'W': 'M', 'X': 'X', 'Y': '⅄', 'Z': 'Z',
    # Numbers
    '0': '0', '1': '⇂', '2': 'ᘔ', '3': 'Ɛ', '4': 'ㄣ',
    '5': 'ϛ', '6': '9', '7': 'ㄥ', '8': '8', '9': '6',
    # Punctuation
    '.': '˙', '?': '¿', '!': '¡', ',': "'", "'": ',',
    '"': '„', ';': '؛', '(': ')', ')': '(', '{': '}',
    '}': '{', '[': ']', ']': '[', '<': '>', '>': '<',
    '_': '‾', '&': '⅋',
}

TINY_DICT = {
    # Lowercase letters
    'a': 'ᵃ', 'b': 'ᵇ', 'c': 'ᶜ', 'd': 'ᵈ', 'e': 'ᵉ',
    'f': 'ᶠ', 'g': 'ᵍ', 'h': 'ʰ', 'i': 'ⁱ', 'j': 'ʲ',
    'k': 'ᵏ', 'l': 'ˡ', 'm': 'ᵐ', 'n': 'ⁿ', 'o': 'ᵒ',
    'p': 'ᵖ', 'q': 'q', 'r': 'ʳ', 's': 'ˢ', 't': 'ᵗ',
    'u': 'ᵘ', 'v': 'ᵛ', 'w': 'ʷ', 'x': 'ˣ', 'y': 'ʸ', 'z': 'ᶻ',
    # Numbers
    '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
    '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
}


def aussiefy(text: str) -> str:
    """Flip text vertically and reverse order using Unicode characters."""
    return "".join(reversed([FLIP_DICT.get(c, c) for c in text]))


def tinyfy(text: str) -> str:
    """Convert text to small superscript using Unicode characters."""
    return "".join(TINY_DICT.get(c, c) for c in text.lower())


async def aussiefy_command(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !aussiefy <message>")
        return
    final_message = f"{aussiefy(cmd_event.parameter)} lookDown ffzY ffzX"
    await cmd_event.chat.send_message(cmd_event.room, final_message[:350])


async def tinyfy_command(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !tinyfy <message>")
        return
    await cmd_event.chat.send_message(cmd_event.room, tinyfy(cmd_event.parameter)[:350] + " ppL")


async def uwu(cmd_event: ChatCommand):
    """Replace every 'u' with 'uwu' (case-aware)."""
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !uwu <text>")
        return
    transformed = re.sub(
        r"[uU]", lambda m: "uwu" if m.group().islower() else "UwU", cmd_event.parameter
    )
    await cmd_event.chat.send_message(cmd_event.room, f"{transformed[:350]} rawr x3")


async def owo(cmd_event: ChatCommand):
    """Replace every 'o' with 'owo' (case-aware)."""
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !owo <text>")
        return
    transformed = re.sub(
        r"[oO]", lambda m: "owo" if m.group().islower() else "OwO", cmd_event.parameter
    )
    await cmd_event.chat.send_message(cmd_event.room, f"{transformed[:350]} ÒwÓ")
