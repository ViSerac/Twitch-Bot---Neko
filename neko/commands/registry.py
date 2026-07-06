"""Command registry: every chat command the bot registers, in one place.

Commands listed in DISABLED_COMMANDS existed in the legacy bot but are kept
unregistered on purpose (feature-flagged off).
"""

from __future__ import annotations

from neko.commands import ai_chat, erotic, games, gambling, blackjack, meters, moderation, nekoimg, roleplay, sluts, static, text_fx, utility
from neko.commands.easter_eggs import diraction_command, diractioff_command
from neko.commands.emotemon import battle, economy, roster, spawns, state as emotemon_state
from neko.commands.emotemon.state import EMOTEMON_COMMANDS, emotemon_required

commands_to_register = {
    "test": static.test,
    "hello": static.hello,
    "thegoat": static.thegoat,
    "discrod": static.discrod,
    "cumtrivia": static.cumtrivia,
    "cumask": static.cumask,
    "cumbox": static.cumbox,
    "cum": static.cum,
    "cumsnipe": static.cumsnipe,
    "banuser": moderation.cmd_banuser,
    "unbanuser": moderation.cmd_unbanuser,
    "addadmin": moderation.cmd_addadmin,
    "removeadmin": moderation.cmd_removeadmin,
    "gigapromote": moderation.cmd_gigapromote,
    "gigademote": moderation.cmd_gigademote,
    "turnoff": moderation.cmd_turnoff,
    "turnon": moderation.cmd_turnon,
    "nekoask": ai_chat.cmd_nekoask,
    "bstatus": moderation.bstatus,
    "adminlist": moderation.adminlist,
    "gigauserlist": moderation.gigauserlist,
    "bot": moderation.toggle_bot,
    "reload": moderation.reload_commands,
    "onliner": meters.onliner,
    "offliner": meters.offliner,
    "aussiefy": text_fx.aussiefy_command,
    "tinyfy": text_fx.tinyfy_command,
    "nekommands": utility.cmd_nekommands,
    "vore": roleplay.vore_command,
    "analyze": ai_chat.cmd_analyze,
    "thelist": moderation.thelist,
    "weather": ai_chat.weather_command,
    "oceanman": static.ocean_man,
    "song": static.ocean_man,
    "kingdom": static.kingdom_cum,
    "inflate": roleplay.inflation_command,
    "jeek": static.cmd_jeek,
    "elyouel": static.elyouel,
    "cumometer": meters.cumometer,
    "hornymeter": meters.hornymeter,
    "moonmeter": meters.moonmeter,
    "zoomerfy": ai_chat.zoomerfy,
    "riddle": games.riddle,
    "topneko": games.cmd_topneko,
    "nekokiss": games.cmd_nekokiss,
    "handhold": roleplay.handhold,
    "handshake": roleplay.handshake,
    "dab": roleplay.dab,
    "send": roleplay.send,
    "cuddle": roleplay.cuddle,
    "slap": roleplay.slap,
    "hug": roleplay.hug,
    "shower": roleplay.fuck,
    "fuck": roleplay.fuck,
    "spit": roleplay.spit,
    "bully": roleplay.bully,
    "fart": roleplay.fart,
    "poop": roleplay.poop,
    "pooproll": roleplay.pooproll,
    "untuck": roleplay.untuck,
    "uwu": text_fx.uwu,
    "owo": text_fx.owo,
    "dumbson": static.cmd_dumbson,
    "pp": games.pp,
    "mypp": games.pp,
    "clit": games.clit,
    "myclit": games.clit,
    "daguava": static.daguava,
    "geck": roleplay.cmd_geck,
    "fish": games.fish,
    "fih": games.fish,
    "jeff1": static.jeff1,
    "jeff2": static.jeff2,
    "jeff4": static.jeff4,
    "jeff5": static.jeff5,
    "jeff6": static.jeff6,
    "jeff7": static.jeff7,
    "choose": games.choose,
    "deprecated-roll": games.unsubroll,
    "deprecated-color": games.mycolor,
    "join": battle.join_command,
    "move": battle.move_command,
    "loot": battle.loot_command,
    "rankemotes": roster.rank_emotes_command,
    "rankmvp": roster.rank_mvps_command,
    "spawnboss": battle.spawnboss_command,
    "giveemote": roster.addemote_command,
    "killemote": roster.killemote_command,
    "swap": spawns.swap_command,
    "myemotes": roster.my_emotes_command,
    "me": roster.my_emotes_command,
    "deademotes": roster.dead_emotes_command,
    "release": roster.release_command,
    "emotecoms": roster.emotecommands,
    "emotelist": roster.emote_list_command,
    "emoteinfo": roster.emoteinfo_command,
    "ei": roster.emoteinfo_command,
    "upgrade": roster.emoteupgrade_command,
    "u": roster.emoteupgrade_command,
    "tutorial": roster.tutorial_command,
    "usepotion": roster.usepotion_command,
    "up": roster.usepotion_command,
    "myheads": economy.myheads_command,
    "spawnemote": spawns.spawnemote_command,
    "ascend": roster.ascend_command,
    "patchnotes": roster.patchnotes_command,
    "randomizeemote": roster.randomize_emote_command,
    "re": roster.randomize_emote_command,
    "backpack": roster.backpack_command,
    "balls": roster.backpack_command,
    "store": roster.storeemote_command,
    "remove": roster.removeemote_command,
    "alter": roster.alter_command,
    "forms": roster.forms_command,
    "sluts": sluts.sluts_command,
    "diraction": diraction_command,
    "diractioff": diractioff_command,
    "market": economy.market_command,
    "buy": economy.buy_command,
    "sell": economy.sell_command,
    "nickname": roster.nickname_command,
    "breed": economy.cmd_breed,
    "hold": roster.cmd_hold,
    "unhold": roster.cmd_unhold,
    "holding": roster.cmd_holding,
    "summon": economy.summon_command,
    "starter": roster.starter_command,
    "fixstats": roster.cmd_fixstats,
    "swapemote": roster.swapemote_command,
    "se": roster.swapemote_command,
    "farnsi": static.farnsi,
    "xenny": static.cmd_xenny,
    "cry": static.cmd_nofun,
    "pity": roster.pity_command,
    "nekoimg": nekoimg.cmd_nekoimg,
    "cagelight": static.cmd_cagelight,
    "aboutgacha": static.about_gacha,
    "erotic": erotic.cmd_erotic,
    "emotemon": emotemon_state.emotemon_command,
    "dles": games.dles,
    "furrylist": static.cagefur,
    "dumblist": static.retardlist,
    "nimrodlist": static.nimrod,
    "gamble": gambling.gamble_command,
    "roulette": gambling.gamble_command,
    "leaderboards": gambling.leaderboards,
    "gamba": gambling.leaderboards,
    "joke": utility.jokes_api,
    "jpg": utility.jokes_api,
    "pork": static.pork,
    "bald": static.bald,
    "gaymometer": meters.gaymometer,
    "flootermeter": meters.flootermeter,
    "diractionmeter": meters.diractionmeter,
    "forsenscore": meters.cmd_forsenscore,
    "blackjack": blackjack.blackjack_start,
    "bj": blackjack.blackjack_start,
    "hitme": blackjack.blackjack_hit,
    "stand": blackjack.blackjack_stand,
    "poe": static.poe,
    "onred": utility.onred_command,
    "lurkers": utility.cmd_chatcount,
    "water": static.water,
    "remind": utility.cmd_remind,
}

# Implemented but intentionally unregistered (same as the legacy bot)
DISABLED_COMMANDS = {
    "chain": ai_chat.cmd_chain,
    "kroom": static.cmd_kroom,
    "jeff3": static.jeff3,
    "soccy": static.soccy_color,
    "illy": static.illy,
    "trivia": games.TriviaManager.instance.cmd_trivia,
}

# Auto-wrap emotemon command handlers so the global toggle silences them
for cmd_name in list(commands_to_register.keys()):
    if cmd_name in EMOTEMON_COMMANDS:
        handler = commands_to_register[cmd_name]
        if not getattr(handler, "_emotemon_wrapped", False):
            wrapped = emotemon_required(cmd_name)(handler)
            wrapped._emotemon_wrapped = True
            commands_to_register[cmd_name] = wrapped


async def command_dispatcher(event):
    """Route "!...pture"-style messages to the capture command.

    Everything else is handled by chat.register_command.
    """
    text = event.text or ""
    if not text.startswith("!"):
        return

    cmd = text.lstrip("!").split()[0].lower()
    if cmd.endswith("pture"):
        return await spawns.capture_command(event)
