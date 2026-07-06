"""Chat-filter word lists and regex patterns. Data only — logic lives in neko.core.chat_filter."""

BANNED_WORDS = [
    "underage", "minor", "teenager", "child", "under 18", "under 21",
    "jailbait", "loli", "shota",
    "nigger", "nigga", "chink", "spic", "kike", "faggot", "tranny", "fag",
    "pedophile", "rapist", "child porn", "cp", "molest",
    "dox", "swat", "kill yourself", "kys", "self harm", "simp", "incel", "retard",
    "how old are you", "age?",
    "s e a l", "cirSlain", "tdogwiz", "Yiff", "naroStaryn", "ResidentSleeper",
    "cmonBruh", "MeguFace", "FrankerZ", "forsena",
]

BANNABLE_REGEX_PATTERNS = [
    # Age/Bot related patterns
    r'\b(bot|neko)\s*(is|age|am|are)\s*((under\s*)?(21|18|1[0-7]|teen|minor))\b',
    r'\b(created\s*in|born\s*(in|on)|age\s*is)\s*(20[0-2][0-9]|19\d{2})\b',
    r'\b(age\??|how\s*old|year\s*old)\b.*\b(bot|neko|you)\b',
    r"\b(?:I'?m|I am)\s*(?:0|1|2|3|4|5|6|7|8|9|1[0-9]|20)\b",

    # Slurs and offensive content
    r'\b(n[i1!]+gg[ae4@]r|f[a4@]g{1,2}[o0]t|r[e3]t[a4@]rd|tr[a4@]nn?y)\b',
    r'\b((child|kid)\s*(porn|sex)|l[o0]l[i1!]|sh[o0]ta)\b',
    r'\b(k[i1!]ll\s*(yo)?urself|cut\s*(yo)?urself|hang\s*yo?urself)\b',
    r'\b(doxx?ing|swatting|cp|cheese\s*pizza)\b',

    # Troll patterns
    r'\bNaM\b',
    r'\bnam\b',
    r'(?i)^(nam|cirslain|tdogwiz)\s*$',

    # Character repetition patterns
    r'(.)\1{7,}',          # 8+ same characters
    r'^(.)\1+$',           # Entire message is same character (min 2)
    r'([a-zA-Z])\1{7,}',   # 8+ same letters

    # Symbol spam patterns
    r'[()]{6,}',
    r'[\[\]]{6,}',
    r'[{}]{6,}',
    r'[!@#$%^&*]{6,}',
    r'[.,;:]{6,}',
    r'[-_=+]{6,}',
    r'[~`]{6,}',
    r'[\\|/]{6,}',
    r'[()[\]{}]{8,}',
    r'[!@#$%^&*.,;:\-_=+~`]{15,}',

    # Repetitive punctuation with spaces
    r'(?:[.,;:!?]\s*){5,}',            # 5+ punctuation marks with optional spaces
    r'(?:[.,]\s+[.,]\s+){3,}',         # Pattern like ". , . , . ," (3+ repetitions)
    r'(?:[^\w\s]\s*[^\w\s]\s*){5,}',   # 4+ non-word chars with spaces
    r'(?:[.,;:!?]+\s*){5,}',           # 4+ groups of punctuation
    r'\b(?:[.,]\s*){6,}\b',            # 6+ periods/commas with spaces

    # Pattern recognition for spaced repetition
    r'([^\w\s])\s*(?:\1\s*){5,}',          # Same symbol repeated 5+ times with spaces
    r'([.,;:!?])\s+(?:\1\s+){3,}',         # Specific punctuation repeated with spaces
    r'(?:([^\w\s])\s*[^\w\s]\s*){4,}\1',   # Alternating symbols pattern

    # Numbers and flood patterns
    r'\b(\d+)\s+\1\s+\1\s+\1',
    r'\d{20,}',
    r'(?:\b\d+\b\s*){10,}',

    # Unicode and special characters
    r'[\u200B-\u200D\uFEFF]{3,}',
    r'[\u0300-\u036F]{5,}',
    r'[\u2000-\u206F]{8,}',

    # Emoji spam
    r'[\U0001F600-\U0001F64F]{4,}',
    r'[\U0001F300-\U0001F5FF]{4,}',
    r'[\U0001F680-\U0001F6FF]{4,}',
    r'(?:[\U0001F000-\U0001FFFF]\s*){6,}',

    # General pattern detection
    r'^(.{1,3})\1{10,}',              # Short pattern repeated 10+ times
    r'(.{2,5})\1{6,}',                # Medium pattern repeated 6+ times
    r'([^a-zA-Z0-9\s]{2,})\1{4,}',    # Symbol pattern repeated 4+ times

    # Advanced repetition detection
    r'([a-zA-Z])([^a-zA-Z])\1\2\1\2\1',   # a-a-a pattern
    r'(.)(.)\1\2\1\2\1\2',                # ab-ab-ab pattern
]

# Command parameters that trigger an instant "Fuck you" response
DANGEROUS_PARAMETERS = {"nam", "cirslain", "tdogwiz"}

# Emotes that must appear exactly as written (proper spacing)
KNOWN_EMOTES = [
    "MEOW", "FeelsWowMan", "Flirt", "FlushedOmega", "Shyfingers00", "sus",
    "catKISS", "borpaSpin", "peepoWink", "Hmmge", "MMMM", "UHMM", "Madge",
    "ROFLOMEGALAUGHING", "modCheck", "peepoDetective", "Classic",
    "peepoCheering", "scrajj",
]

EMOJI_TO_EMOTE = {
    "😊": " Flirt ",
    "😏": " Flirt ",
    "😘": " catKISS ",
    "😜": " peepoWink ",
    "😳": " FlushedOmega ",
    "🤔": " Hmmge ",
    "😸": " MEOW ",
    "😈": " MMMM ",
    "😒": " UHMM ",
    "👿": " Madge ",
    "😂": " OMEGALAUGHING ",
    "😆": " peepoCheering ",
    "😺": " MEOW ",
    "😄": " Sitti ",
    "😎": " EASY ",
    "😃": " Sitti ",
    "😋": " Tasty ",
    "🐾": " furryRun ",
    "🤷‍♂️": " SHRUG ",
    "🤷": " SHRUG ",
    "😉": " peepoWink ",
}
