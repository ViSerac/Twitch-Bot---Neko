"""Emotemon balance data: spawn pools per generation and breed-only emotes.

Note: the legacy data had trailing spaces in some tier strings ('D ');
they are normalized here — all tier logic strips/uppercases anyway.
"""

EMOTE_SPAWN_POOL_GEN1 = [
    {"emote_id": "AMUMMUS", "tier": "SS"}, {"emote_id": "JOHNSOULS", "tier": "S"},
    {"emote_id": "eddieSpin", "tier": "S"}, {"emote_id": "Borse", "tier": "S"},
    {"emote_id": "PEPNT", "tier": "S"}, {"emote_id": ")))))", "tier": "S"},
    {"emote_id": "SEXO", "tier": "A"}, {"emote_id": ":b", "tier": "A"},
    {"emote_id": "MONCH", "tier": "A"}, {"emote_id": "catKISS", "tier": "A"},
    {"emote_id": "MEOW", "tier": "A"}, {"emote_id": "howisthisskeletonDancing", "tier": "A"},
    {"emote_id": "Baldge", "tier": "A"}, {"emote_id": "AAUGH", "tier": "A"},
    {"emote_id": "OIIAOIIA", "tier": "A"}, {"emote_id": "pepeP", "tier": "A"},
    {"emote_id": "ROFLMAO", "tier": "D"},
]

EMOTE_SPAWN_POOL_GEN2 = [
    {"emote_id": "KACHORPA", "tier": "SS"},
    {"emote_id": "JesusBeHomerunnin", "tier": "S"}, {"emote_id": "GECKPOG", "tier": "S"},
    {"emote_id": "aaAAAAA", "tier": "S"}, {"emote_id": "GRUG", "tier": "S"},
    {"emote_id": "SCAReD", "tier": "S"}, {"emote_id": "ppL", "tier": "S"},
    {"emote_id": "PEPSPEAR", "tier": "A"}, {"emote_id": "OOOO", "tier": "A"},
    {"emote_id": "chickenWalk", "tier": "A"}, {"emote_id": "awoo", "tier": "A"},
    {"emote_id": "VIBE", "tier": "A"}, {"emote_id": "NESSIE", "tier": "A"},
    {"emote_id": "StartedBlasting", "tier": "A"}, {"emote_id": "JEKW", "tier": "F"},
]

EMOTE_SPAWN_POOL_GEN3 = [
    {"emote_id": "Bro", "tier": "SS"}, {"emote_id": "FLAIL", "tier": "SS"},
    {"emote_id": "monkaFUCK", "tier": "S"}, {"emote_id": "BigDog", "tier": "S"},
    {"emote_id": "Windge", "tier": "S"}, {"emote_id": "MUGA", "tier": "S"},
    {"emote_id": "borpaScopingAtYou", "tier": "S"}, {"emote_id": "MYAAA", "tier": "S"},
    {"emote_id": "sonicW", "tier": "A"}, {"emote_id": "knucklesW", "tier": "A"},
    {"emote_id": "marioRun", "tier": "A"}, {"emote_id": "cacoPog", "tier": "A"},
    {"emote_id": "peepoPls", "tier": "A"}, {"emote_id": "Sneak", "tier": "A"},
    {"emote_id": "HesRightBehindMeIsntHe", "tier": "A"}, {"emote_id": "DIEEE", "tier": "A"},
    {"emote_id": "Pussy", "tier": "P"},
]

BREED_ONLY = [
    {"emote_id": "moon2E", "tier": "SSS"}, {"emote_id": "PawgChamp", "tier": "SSS"},
    {"emote_id": "NESSIES", "tier": "SSS"}, {"emote_id": "MarioS", "tier": "SSS"},
    {"emote_id": "ELPERMASSACRE", "tier": "SSS"},
]

ALL_SPAWNABLE = EMOTE_SPAWN_POOL_GEN1 + EMOTE_SPAWN_POOL_GEN2 + EMOTE_SPAWN_POOL_GEN3
