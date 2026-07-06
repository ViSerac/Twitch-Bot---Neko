"""Roleplay / interaction commands (!hug, !slap, !poop, ...)."""

from __future__ import annotations

import json
import random

import aiofiles
from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.db.users import is_user_role

POOP_FILE = settings.base_path / "poop.json"
POOP_TARGETS_KEPT = 20

GECKS = [
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT'S A GECK SUCKING PENIS MOMENT",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap GECKW YEP, THAT'S A GECK SUCKING GECK COCK MOMENT",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT'S A GECK CONSENSUALLY SUCKING PENIS MOMENT",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT'S A GECK SUCKING PENIS OF ITS OWN VOLITION MOMENT",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT'S A GECK PERFORMING FELLATIO MOMENT",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT'S A GECK INGESTING CUM MOMENT",
    "GECKPOG Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT IS THE PRECISE MOMENT WHEN THE GECK PLACES THE PENIS INTO ITS MOUTH",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT GECK SURE LOVES COCK",
    "GECKPOG FBBlock ENOUGH, I AM FULL AND WILL HAVE MORE LATER",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap moon2SMUG OUAIS, C'EST UN MOMENT OÙ UN GECK SUCE UN PÉNIS",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ Brazil ﻝﮞ͞ Slap SIM, ESSE É UM MOMENTO DA LAGARTIXA CHUPAR PAU",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap INDEED, 'TWAS AN INSTANCE OF A REPTILLIAN FELLATING A PHALLUS",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap YEP, THAT'S A GECK CUM INFLATION MOMENT",
    "GECKPOG🤌 ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap EH SI, E' PROPRIO IL MOMENTO DI SUCCHIARE UN PENE",
    "GECKPOG🤌 ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap A QUEL GECO PIACE PROPRIO CIUCCIARE PISELLI",
    "GECKPOG🤌 ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap PORCODDIO! QUEL GECO AMA PROPRIO LO SPERMA!",
    "GECKPOG🤌 ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap SI, E' UN GECO CHE STA SUCCHIANDO UN CAZZO DI SUA SPONTANEA VOLONTA'",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap ええ、それはヤモリがチンコをしゃぶってる瞬間です",
    "GECKPOG ~~ Ɑ ̶͞ ̶͞ ✊ ﻝﮞ͞ Slap heẽ, upéva ha'e peteĩ teju ho'úva pene 🇵🇾",
]

SLAP_PARTS = ["pussy", "ass", "balls", "cock", "tits", "micropenis", "tail"]


async def handhold(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} is holding their own hand ForeverAlone")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} gently holds hands with {target}! Shyfingers00")


async def handshake(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} firmly shakes the...air? Is he masturbating a ghost? Looking")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} firmly shakes hands with {target}! Sitti 🤝")


async def dab(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} dabs on chat's face peepoD")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} dabs on {target}'s face peepoD")


async def send(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !send <message>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} sends {target} on their way")


async def cuddle(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} cuddle with its right hand Starege SALAMIhand00")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} snuggles up to {target} HuggingInEarthquake")


async def slap(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} slaps on Slaprock 🪨 Slap")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} slaps {target} 's {random.choice(SLAP_PARTS)}! Sussy Slap ")


async def hug(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !hug <target>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} bear hugs {target}! HuggingInEarthquake")


async def fuck(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !fuck <target>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"BLANK BLANK BLANK BLANK {cmd_event.user.name} -> jorkin ffzX aaAAAAA ffzX GlueTime00 <- {target}")


async def spit(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !spit <target>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} spits in {target}'s mouth ☄️ moon2DEV")


async def bully(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !bully <target>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} bullies {target} Keepbeingmean ")


async def fart(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !fart <target>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"BLANK BLANK BLANK BLANK {target} -> SPEEDERS POOTERS <- {cmd_event.user.name}")


async def _load_poop_targets() -> list[str]:
    try:
        async with aiofiles.open(POOP_FILE, "r") as f:
            return json.loads(await f.read())
    except (FileNotFoundError, json.JSONDecodeError):
        return []


async def poop(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !poop <target>")
        return
    target = cmd_event.parameter.strip()

    targets = await _load_poop_targets()
    targets.append(target)
    targets = targets[-POOP_TARGETS_KEPT:]

    POOP_FILE.parent.mkdir(parents=True, exist_ok=True)
    async with aiofiles.open(POOP_FILE, "w") as f:
        await f.write(json.dumps(targets))

    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} poops on {target}'s bed LETSFUCKINGSHIT")


async def pooproll(cmd_event: ChatCommand):
    targets = await _load_poop_targets()
    if not targets:
        await cmd_event.chat.send_message(cmd_event.room, "You gotta shit on someone first MAAAAN")
    else:
        selected = random.choice(targets)
        await cmd_event.chat.send_message(cmd_event.room, f"Da Poop God chose {selected} to get pooped on PEWP ChocolateTime00")


async def untuck(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !untuck <target>")
        return
    target = cmd_event.parameter.strip()
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} untucks {target} and dabs on their face peepoD")


async def vore_command(cmd_event: ChatCommand):
    if not await is_user_role(cmd_event.user.name.lower(), "is_admin"):
        await cmd_event.chat.send_message(cmd_event.room, "You don't have permission to use this command. MAAAAN")
        return

    name = cmd_event.parameter.strip()
    if not name:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !vore <name> MAAAAN")
        return
    if len(name) > 10:
        await cmd_event.chat.send_message(cmd_event.room, "Thats too big and you know that Classic")
        return

    while len(name) > 0:
        await cmd_event.chat.send_message(cmd_event.room, f"KomodoChomp {name}")
        name = name[1:]
    await cmd_event.chat.send_message(cmd_event.room, "KomodoChomp 💨")
    await cmd_event.chat.send_message(cmd_event.room, "peepoFAT")


async def inflation_command(cmd_event: ChatCommand):
    if not await is_user_role(cmd_event.user.name.lower(), "is_god"):
        await cmd_event.chat.send_message(cmd_event.room, "You don't have permission to use this command. MAAAAN")
        return

    name = cmd_event.parameter.strip()
    if not name:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !inflation <name>")
        return
    if len(name) > 15:
        await cmd_event.chat.send_message(cmd_event.room, "Thats too big and you know that Classic")
        return

    prefix = "moon2SECRETEMOTE 💉"
    for i in range(0, len(name) + 1):
        new_name = name[:i].upper() + name[i:]
        await cmd_event.chat.send_message(cmd_event.room, f"{prefix} {new_name}")
    await cmd_event.chat.send_message(cmd_event.room, "moon2CL BLANK Explosion00")


async def cmd_geck(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, random.choice(GECKS))
