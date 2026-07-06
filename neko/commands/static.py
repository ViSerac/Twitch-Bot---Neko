"""One-liner / static joke commands."""

from __future__ import annotations

import random

from twitchAPI.chat import ChatCommand

from neko.core.chat_filter import ban_wrapper
from neko.core.runtime import message_history
from neko.db.users import is_user_role
from neko.integrations.moonmoon_api import IGNORED_BOTS


async def hello(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "Im not broken, good job Mistycklol! but you failed that thing...")


async def test(cmd_event: ChatCommand):
    if not await is_user_role(cmd_event.user.name.lower(), "is_god"):
        return
    await cmd_event.chat.send_message(cmd_event.room, "icles Okay")


async def thegoat(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "daguava")


@ban_wrapper
async def about_gacha(cmd_event: ChatCommand):
    if cmd_event.parameter:
        await cmd_event.chat.send_message(cmd_event.room, f"Uhm... they don't have ages they are pictures {cmd_event.parameter} Nerdge")
    else:
        await cmd_event.chat.send_message(cmd_event.room, "Uhm... they don't have ages they are pictures Nerdge")


async def discrod(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "Stagg3r DUUR")


async def _coma_reply(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, f"For how long have you been in coma {cmd_event.user.name}? Hmmge")


# !cum, !cumtrivia, !cumask, !cumbox and !cumsnipe all share the same reply
cum = cumtrivia = cumask = cumbox = cumsnipe = _coma_reply


async def cageret(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "Retarded list: NimrodTheNasty")


async def cagefur(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "Furry list: xegradsdiscordpfp, Xegrad, Rooskae furryRun")


async def nimrod(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "Nimrod list: NimrodTheNasty")


async def retardlist(cmd_event: ChatCommand):
    """Random selection of recent chatters, presented uncharitably."""
    seen: set[str] = set()
    last_users_full: list[str] = []

    for msg in reversed(message_history):
        uname = (msg.get("user") or "").strip()
        if not uname or uname in IGNORED_BOTS or uname in seen:
            continue
        if uname in ("mistycklol", "nimrodthenasty"):
            continue
        seen.add(uname)
        last_users_full.append(uname)
        if len(last_users_full) >= 99:
            break

    pick_count = min(9, len(last_users_full))
    last_users = random.sample(last_users_full, pick_count)

    response = "Dumb chatters list: NimrodTheNasty, " + ", ".join(last_users)
    await cmd_event.chat.send_message(cmd_event.room, response)


async def elyouel(cmd_event: ChatCommand):
    if cmd_event.parameter.lower() == "diraction":
        await cmd_event.chat.send_message(cmd_event.room, f"That's a certified {cmd_event.parameter} moment right there ROFLMAO")
    else:
        await cmd_event.chat.send_message(cmd_event.room, f"That's a certified {cmd_event.parameter} moment right there ELYOUEL")


async def spin(cmd: ChatCommand):
    if cmd.user.name != "Evacuationz":
        return
    await cmd.chat.send_message(cmd.room, "My name is Evacuationz and I love cock YEP")


async def farnsi(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "/me DUUR Farnsi's seal of apporval DUUR (typo intended)")


async def daguava(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(
        cmd_event.room,
        "PEEPERS @daguava hey man you're normally a good chatter and this rapid increase of negative comments is really pissing me off. "
        "I'm gonna have to blacklist you. Email me to get unblocked! \n"
        "https://suno.com/song/aa38f382-4761-4dc3-a4ec-ac78e6c1fcab?sh=FKRFyU6RJKmzg48y",
    )


async def jeff1(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP moon2WALK IM moon2WALK HO moon2WALK TEP")


async def jeff2(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "Bilbo Baggins BaldiPls Frodo Baggins BaldiPls Elessar BaldiPls Shadowfax BaldiPls Aragorn II BaldiPls Strider BaldiPls Dunedain BaldiPls Stormcrow BaldiPls Tom Bombadil BaldiPls The One Ring BaldiPls Shelob BaldiPls Sting BaldiPls anduril BaldiPls annatar BaldiPls mairon BaldiPls the shire BaldiPls bag end BaldiPls orthanc BaldiPls Barad-dur BaldiPls moria BaldiPls morgoth BaldiPls manwe BaldiPls balrog BaldiPls smeagol BaldiPls deagol BaldiPls treebeard BaldiPls Minas Tirith BaldiPls sauron")


async def jeff3(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG KROOM SOYPOG")


async def jeff4(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "farnsi DinkDonk poppajuice DinkDonk xDanyPlay DinkDonk eufie2 DinkDonk hawqe DinkDonk thegoldscythe DinkDonk MUGA GACHA VENGERS ASSEMBLE")


async def jeff5(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut ButtonMash nut")


async def jeff6(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "moonmoon I have an affinity for pregnant women")


async def jeff7(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION MinioN GO MINION")


async def cmd_jeek(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "https://imgur.com/a/syGV1Ez Looking SALAMIhand00")


async def cmd_xenny(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "https://imgur.com/a/4Q7CtLE catAsk")


async def cmd_nofun(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "https://imgur.com/a/H0owVwm TANTIES")


async def ocean_man(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "OCEAN MAN 🌊 😍 Take me by the hand ✋ lead me to the land that you understand 🙌 🌊 OCEAN MAN 🌊 😍 The voyage 🚲 to the corner of the 🌎 globe is a real trip 👌 🌊 OCEAN MAN 🌊 😍 The crust of a tan man 👳 imbibed by the sand 👍 Soaking up the 💦 thirst of the land 💯")


KROOM_DITADOS = [
    "Hommikueine sööd ise, lõunaeine jagad sõbraga, õhtueine annad vaenlasele.",
    "Kes ei tööta, see ei söö.",
    "Tarkus tuleb vanadusega, aga mõnikord vanadus tuleb üksi.",
    "Parem hilja kui mitte kunagi.",
    "Kui sa ei oska, siis ära tee. Kui sa teed, siis tee õigesti.",
    "Üks puu ei tee metsa.",
    "Kes kuratit kutsub, see teda ka saab.",
    "Ega jõgi oma allikast mustem ole.",
    "Kes küsib, see ei eksita.",
    "Parem vaeselt sündida kui vaest surra.",
]


async def cmd_kroom(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, random.choice(KROOM_DITADOS))


async def cmd_cagelight(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "FeelsWeakMan RapThis https://suno.com/s/FqEPSNTm5i3jaqfN o7")


async def cmd_dumbson(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "https://imgur.com/a/s46V0uc Stare ffzY")


async def kingdom_cum(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "No matter what we breed, we still are made of seed VIBE This is my Kingdom Cum, this is my Kingdom Cum VIBE When you feel my D, look into my ass VIBE It's where my semen hide, It's where my penis hard VIBE Don't get too close, It's cock inside VIBE It's where my semen hide, It's where my penis hard VIBE ")


async def soccy_color(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, "Soccy week color: #D285D4 @dumbson, my hope is that for soccy week that everyone takes the time to learn one fact about marine biology Sitti and also takes a few moments for themselves to appreciate who they are Sitti can we put this in the soccy week message")


async def illy(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, "󠀀")


async def pork(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, ' "I am unaware of bots in this chat" ')


async def bald(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, "Slaprock is the baldest chatter Baldge")


async def poe(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, "path of exile is a free game with mtx, all system in it exist to retain players and keep them engaged.. it's a video game, that's the core of the point of them, they exist to engage you and make you want to play them, kingsmarch is 1 mechanic in many that are designed to keep the player engaged and playing the game so that in the longrun said player will enjoy the game enough to spend money on the game and let the devs develop the game...")


async def water(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, "Water? Who drinks water? Only losers Classic Drink cactus cooler instead Okayge This message brought to you by Thanzol")
