"""Keyword-frequency "meter" commands over a user's chat history.

All meters share one implementation; each command is a configured instance
of `_make_meter`. !onliner/!offliner use the same cached history but measure
online/offline message ratios instead of keywords.
"""

from __future__ import annotations

import logging
from typing import Awaitable, Callable

from twitchAPI.chat import ChatCommand

from neko.db.pool import get_db_pool
from neko.integrations.moonmoon_api import fetch_user_messages

CUM_KEYWORDS = [
    "cum", "cumming", "came", "coom", "coomer", "nut", "nutted", "nutting", "bust", "busted", "busting",
    "splooge", "skeet", "skeeted", "skeeting", "jizz", "jizzed", "jizzing", "load", "blew", "ejaculate",
    "ejaculation", "spunk", "discharge", "goo", "squirt", "drip", "seed", "milky", "white stuff",
    "baby batter", "swimmers", "ropes", "sticky stuff", "glaze", "protein shake", "slop", "goop",
]

HORNY_KEYWORDS = [
    "horny", "aroused", "turned on", "hot", "bothered", "frisky", "lewd", "lust", "lustful",
    "seductive", "seduction", "desire", "crave", "craving", "thirst", "thirsty", "erotic", "steamy",
    "suggestive", "moan", "moaning", "groan", "gasm", "climax", "sex", "sexual", "sensual",
    "naughty", "spicy", "freaky", "playtime", "submissive", "dominant", "dom", "sub", "brat",
    "bratty", "tease", "teasing", "pleasure", "pleasure yourself", "touch", "stroke", "grind",
    "grinding", "hump", "humping", "daddy", "mommy", "breeding", "breedable", "mating press",
    "whimper", "yearning",
]


def _make_meter(
    name: str, keywords: list[str], result_template: str
) -> Callable[[ChatCommand], Awaitable[None]]:
    """Build a meter command: % of the user's messages containing any keyword.

    `result_template` receives {username} and {score}.
    """

    async def meter(cmd_event: ChatCommand):
        try:
            username = (cmd_event.parameter or cmd_event.user.name).lower().strip()
            logging.info(f"Running {name} for {username}")
            pool = await get_db_pool()
            data = await fetch_user_messages(username, pool)
            messages = data.get("messages", [])
            if not messages:
                await cmd_event.chat.send_message(cmd_event.room.name, f"No messages found for {username} scrajj")
                return
            match_count = sum(
                1 for msg in messages if any(kw in msg.get("message", "").lower() for kw in keywords)
            )
            score = match_count / len(messages) * 100
            await cmd_event.chat.send_message(
                cmd_event.room.name, result_template.format(username=username, score=f"{score:.2f}")
            )
        except Exception as e:
            logging.error(f"{name} error: {e}")
            await cmd_event.chat.send_message(cmd_event.room.name, f"Error running {name} scrajj")

    meter.__name__ = name
    return meter


cumometer = _make_meter("cumometer", CUM_KEYWORDS, "{username} has a cumometer score of {score} SIPPERS")
hornymeter = _make_meter("hornymeter", HORNY_KEYWORDS, "{username} has a hornymeter score of {score} GOONGOON")
moonmeter = _make_meter("moonmeter", ["moonmoon", "@moonmoon"], "{username} has an annoying score of {score} catAsk")
gaymometer = _make_meter("gaymometer", ["gay"], "{username} has a gaymometer score of {score} Gayge")
flootermeter = _make_meter("flootermeter", ["huh"], "{username} has a flootermeter score of {score} Huh")
diractionmeter = _make_meter("diractionmeter", ["roflmao"], "{username} has a diractionmeter score of {score} ROFLMAO")
# forsenscore counts "roflmao" too — same as the original implementation
cmd_forsenscore = _make_meter("forsenscore", ["roflmao"], "{username} has a forsenscore score of {score} 🐴")


async def onliner(cmd_event: ChatCommand):
    try:
        username = (cmd_event.parameter or cmd_event.user.name).lower().strip()
        logging.info(f"Running onliner for {username}")
        pool = await get_db_pool()
        data = await fetch_user_messages(username, pool)
        total = data.get("total_messages", 0)
        if total == 0:
            await cmd_event.chat.send_message(cmd_event.room.name, f"No messages found for {username} scrajj")
            return
        pct = data.get("total_onliner", 0) / total * 100
        await cmd_event.chat.send_message(cmd_event.room.name, f"{username} is {pct:.2f}% onliner baldYIKES")
    except Exception as e:
        logging.error(f"Onliner error: {e}")
        await cmd_event.chat.send_message(cmd_event.room.name, "Error calculating onliner scrajj")


async def offliner(cmd_event: ChatCommand):
    try:
        username = (cmd_event.parameter or cmd_event.user.name).lower().strip()
        logging.info(f"Running offliner for {username}")
        pool = await get_db_pool()
        data = await fetch_user_messages(username, pool)
        total = data.get("total_messages", 0)
        if total == 0:
            await cmd_event.chat.send_message(cmd_event.room.name, f"No messages found for {username} scrajj")
            return
        pct = data.get("total_offliner", 0) / total * 100
        await cmd_event.chat.send_message(cmd_event.room.name, f"{username} is {pct:.2f}% offliner BASED")
    except Exception as e:
        logging.error(f"Offliner error: {e}")
        await cmd_event.chat.send_message(cmd_event.room.name, "Error calculating offliner scrajj")
