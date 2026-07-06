"""!sluts — emoji slot machine with innuendo combo reactions."""

from __future__ import annotations

import logging
import random

from twitchAPI.chat import ChatCommand

EMOJIS = ["👅", "🕳️", "🍒", "💦", "🔥", "🌮", "🍆", "🍑", "🎂", "🙇", "🫦"]

COMBO_MESSAGES = {
    # Triples
    ("🍑", "🍑", "🍑"): "Triple ass. That thing is getting clapped tonight.",
    ("🍆", "🍆", "🍆"): "Three dicks on the field. Someone is feeling very confident.",
    ("🌮", "🌮", "🌮"): "Three tacos. You are starving and not for food.",
    ("🔥", "🔥", "🔥"): "Pure heat. This is about to turn filthy real fast.",
    ("💦", "💦", "💦"): "So wet it should be illegal. Absolute mess incoming.",
    ("🍒", "🍒", "🍒"): "Sweet, tight, and begging for attention.",
    ("🕳️", "🕳️", "🕳️"): "That hole has seen things. And it wants more.",
    ("👅", "👅", "👅"): "All tongue. No shame. No brakes.",

    # Mixed originals
    ("🍆", "🌮", "💦"): "Dick, taco, and wet. This is already a bad idea.",
    ("👅", "🍑", "🔥"): "Tongue on ass with heat. Someone is about to melt.",
    ("🍒", "💦", "🕳️"): "Wet cherry sliding in. You know exactly what this means.",
    ("🍆", "🔥", "👅"): "Hot dick getting some mouth action. Simple and effective.",
    ("🌮", "🍑", "🍆"): "Ass and dick in a taco. This got out of hand fast.",
    ("💦", "👅", "🕳️"): "Wet mouth headed straight for the hole.",
    ("🔥", "🍒", "💦"): "Hot and dripping. Sticky in all the right ways.",
    ("🍑", "👅", "🍆"): "Ass, tongue, and cock. The holy trinity.",
    ("🕳️", "🌮", "🍑"): "Hole, taco, and ass. No questions, just vibes.",
    ("👅", "🔥", "💦"): "Hot tongue and wet lips. Someone is working overtime.",
    ("🍆", "🕳️", "💦"): "Dick going deep and coming back wet.",
    ("🌮", "👅", "🍒"): "Tongue first, cherry after. Slow and dirty.",
    ("🍆", "🔥", "💦"): "Hot, hard, and leaking. Dangerous combo.",
    ("🍑", "💦", "👅"): "Juicy ass getting licked nice and slow.",
    ("🍒", "🍆", "🌮"): "Small tease, big dick, bad decisions.",
    ("🔥", "🕳️", "👅"): "Hot hole with tongue service included.",
    ("💦", "🍑", "🕳️"): "Wet ass and a waiting hole. Trouble.",
    ("👅", "🌮", "👅"): "Double tongue action. No sharing rules.",
    ("🍆", "🍒", "🔥"): "Big dick, little tease, lots of heat.",
    ("🌮", "💦", "🕳️"): "Leaking taco aimed at the hole.",
    ("🍑", "🔥", "🍆"): "Ass and dick with heat. Classic.",
    ("👅", "🕳️", "🍒"): "Tongue teasing the hole before the prize.",
    ("💦", "🔥", "🍑"): "Hot and wet all over that ass.",
    ("🍆", "👅", "🕳️"): "Mouth warms it up before it goes in.",
    ("🌮", "🔥", "🍒"): "Spicy little tease with attitude.",
    ("🍑", "🍒", "💦"): "Juicy, sweet, and dripping.",
    ("🔥", "👅", "🍆"): "Hot mouth on a hard dick.",
    ("🕳️", "💦", "👅"): "Wet hole getting some serious attention.",
    ("🍒", "👅", "🍑"): "Sweet kiss straight on the ass.",
    ("🌮", "🕳️", "🔥"): "That hole is about to feel the burn.",
    ("💦", "🍆", "👅"): "Wet dick getting worked properly.",
    ("👅", "🍒", "🕳️"): "Tongue plays before things get rough.",
    ("🍑", "🔥", "💦"): "Sweaty, wet, and all ass.",
    ("🍆", "🌮", "👅"): "Dick wrapped up and licked clean.",
    ("🍒", "💦", "🔥"): "Sweet, soaked, and hot.",
    ("🕳️", "👅", "🍆"): "Tongue guides the dick right in.",
    ("🌮", "🍑", "👅"): "Ass first, tongue follows.",
    ("🔥", "💦", "🕳️"): "Hot mess straight into the hole.",
    ("👅", "🍆", "🍒"): "Mouth full and loving it.",
    ("🍑", "🕳️", "🔥"): "Ass meets hole with heat.",
    ("💦", "🌮", "🍆"): "Wet taco stuffed with dick.",
    ("🍒", "🔥", "👅"): "Hot tongue teasing something sweet.",

    # Creative combos
    ("🍆", "🍆", "🍑"): "Two dicks, one ass. Someone is brave.",
    ("🍑", "🍑", "👅"): "Double ass getting licked like it deserves.",
    ("👅", "🍆", "💦"): "Sloppy mouth on a leaking dick.",
    ("🔥", "🍑", "👅"): "Hot ass getting slow tongue work.",
    ("🌮", "🌮", "👅"): "Two tacos, one mouth. Impressive.",
    ("🍒", "🍒", "🕳️"): "Small and tight, aimed perfectly.",
    ("💦", "💦", "👅"): "So wet the tongue is drowning.",
    ("🔥", "🔥", "🍆"): "That dick is taking heat like a champ.",
    ("🕳️", "🕳️", "🍑"): "Two holes and an ass. Choose wisely.",
    ("🌮", "🍒", "🍆"): "Cute tease meets serious dick.",
    ("💦", "🌮", "👅"): "Messy mouthwork happening.",
    ("🔥", "🌮", "🍑"): "Hot, spicy, and all ass.",
    ("👅", "🕳️", "🔥"): "Tongue in a hot hole. Bold.",
    ("🍒", "🍆", "💦"): "Sweet, hard, and dripping.",
    ("🍑", "🔥", "🕳️"): "Ass headed straight for trouble.",

    # New emojis
    ("🫦", "🫦", "🫦"): "All lips. All horny. Zero patience.",
    ("🎂", "🎂", "🎂"): "Pure cake. That ass is the main event.",
    ("🙇", "🙇", "🙇"): "All fours and ready. You know the position.",

    ("🫦", "👅", "💦"): "Thirsty lips and a wet mouth.",
    ("🫦", "🍒", "👅"): "Lips teasing something small and sweet.",
    ("🫦", "🔥", "🍑"): "Horny lips eyeing a hot ass.",
    ("🎂", "🍑", "🔥"): "Cake and ass getting heated.",
    ("🎂", "🕳️", "👅"): "Backdoor cake getting tongue attention.",
    ("🎂", "🙇", "🍆"): "Ass up, dick out. Simple math.",
    ("🙇", "🕳️", "💦"): "Down low, wet, and open.",
    ("🙇", "👅", "🫦"): "On all fours with mouths ready.",
    ("🫦", "🍆", "👅"): "Lips wrapped around a hard dick.",
    ("🎂", "🍒", "💦"): "Sweet cake getting sloppy.",
    ("🙇", "🔥", "🍑"): "Bent over with a hot ass.",
    ("🫦", "🌮", "🍑"): "Horny lips choosing the ass.",
    ("🎂", "🫦", "👅"): "Ass getting kissed properly.",
    ("🙇", "🎂", "🕳️"): "Position set. Target acquired.",
    ("🫦", "💦", "🍑"): "Thirsty lips on a juicy ass.",
    ("🎂", "🔥", "🫦"): "Hot cake making lips bite.",
    ("🙇", "🍆", "💦"): "Down low with a slick dick.",
    ("🫦", "🎂", "🙇"): "Horny for the ass and ready to kneel.",
    ("🍒", "🎂", "🕳️"): "Sweet cake aimed at the hole.",
    ("🫦", "🕳️", "🍆"): "Lips watching a dick disappear.",
    ("🍑", "🎂", "👅"): "Ass and cake getting licked.",
    ("🙇", "🌮", "🫦"): "Low position, horny mouth.",
    ("🎂", "💦", "🔥"): "Wet cake with heat.",
    ("🫦", "🎂", "💦"): "Lips, ass, and a mess.",

    # Extra
    ("🫦", "🕳️", "🍒"): "Horny lips lining up the shot.",
    ("🎂", "🌮", "👅"): "Ass getting eaten properly.",
    ("🙇", "👅", "🔥"): "On all fours with a hot tongue.",
}

DEFAULT_MESSAGE = "No jackpot this time… but hey, you got: {}"


async def sluts_command(cmd_event: ChatCommand):
    result = tuple(random.choices(EMOJIS, k=3))
    combo_str = "".join(result)
    logging.info(f"slots result for {cmd_event.user.name}: {combo_str}")

    # Exact match first, then order-independent match
    message = COMBO_MESSAGES.get(result)
    if not message:
        for combo, msg in COMBO_MESSAGES.items():
            if sorted(combo) == sorted(result):
                message = msg
                break

    if not message:
        await cmd_event.chat.send_message(cmd_event.room, DEFAULT_MESSAGE.format(combo_str))
    else:
        await cmd_event.chat.send_message(cmd_event.room, f"{combo_str} → {message}")
