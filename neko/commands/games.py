"""Chat games: !riddle, !trivia, !fish, !choose, !pp, !clit, size rolls and scores."""

from __future__ import annotations

import asyncio
import html
import logging
import random
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher

import aiohttp
from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.config.moderation import BANNED_WORDS
from neko.core.chat_filter import ban_wrapper
from neko.core.messaging import require_live_and_on
from neko.core.runtime import message_history
from neko.db.pool import acquire_conn
from neko.db.users import get_neko_kisses, increment_neko_kisses
from neko.integrations.ollama import make_async_client

# ── Riddle ───────────────────────────────────────────────────────────────

RIDDLE_SUBJECTS = [
    "time", "candle", "map", "sponge", "echo", "coin", "book", "river", "mirror", "moon", "cloud",
    "fire", "lightning", "rainbow", "tree", "star", "wave", "mountain", "door", "keyboard", "pencil",
    "clock", "ladder", "reflection", "thought", "secret", "dream", "whisper", "fingerprint",
    "footprint", "feather", "needle", "teardrop", "bubble", "volcano", "compass", "zipper", "drum",
    "bridge", "whistle", "parachute", "telescope", "skeleton key", "chain", "calendar",
    "postage stamp", "spiderweb", "glove", "puppet", "horizon", "telephone", "raindrop", "joke",
    "trophy", "ghost", "melody", "autumn leaves", "sun", "frog", "wind", "flame", "heartbeat",
    "critic", "mask", "silence", "owl", "breeze", "gravity", "nothing", "sunrise", "spark", "canyon",
    "outer space", "black hole", "paradox", "handshake", "clockwork", "lighthouse", "ocean",
    "skyscraper", "universe", "history", "tomorrow", "yesterday", "photograph", "lie", "wish",
    "infinity", "ice", "smoke", "stairs", "egg", "sand", "hourglass", "alphabet", "mailbox",
    "window", "magnet", "envelope", "pillow", "arrow", "thread", "keyhole", "mirrorball",
    "quicksand", "vacuum", "xylophone", "yarn", "zeppelin",
]

RIDDLE_PHASE_SECONDS = 15


def generate_hint(answer: str) -> str:
    """Hint with vowels/spaces revealed plus extra letters based on length."""
    hint_chars = [c.upper() if c in {"a", "e", "i", "o", "u", " "} else "_" for c in answer]

    min_hints = 1
    if len(answer) > 7:
        min_hints = 3
    elif len(answer) > 5:
        min_hints = 2

    revealed = sum(1 for c in hint_chars if c != "_" and c != " ")
    if revealed < min_hints:
        hidden_indices = [i for i, c in enumerate(answer) if hint_chars[i] == "_" and c != " "]
        needed = min(min_hints - revealed, len(hidden_indices))
        if needed > 0:
            for idx in random.sample(hidden_indices, needed):
                hint_chars[idx] = answer[idx].upper()

    return " ".join(hint_chars)


def similarity_score(a: str, b: str) -> float:
    a = re.sub(r"\W+", "", a.lower())
    b = re.sub(r"\W+", "", b.lower())
    return SequenceMatcher(None, a, b).ratio()


def _normalize_guess(text: str) -> str:
    guess = re.sub(r"[^a-z0-9 ]", "", text.lower().strip())
    return re.sub(r"^(a|an|the)\s+", "", guess)


async def _watch_for_answer(room_name: str, answer: str, since: datetime, seconds: float) -> str | None:
    """Poll message_history for a correct guess in this room."""
    while (datetime.now() - since).total_seconds() < seconds:
        await asyncio.sleep(0.5)
        for msg in message_history:
            if (
                msg["channel"].lower() != room_name.lower()
                or datetime.fromisoformat(msg["time"]) < since
            ):
                continue
            if _normalize_guess(msg["text"]) == answer:
                return msg["user"].lower()
    return None


@require_live_and_on
async def riddle(cmd_event: ChatCommand):
    """AI-generated riddle with a hint phase; correct answers earn Neko Kisses."""
    try:
        subject = random.choice(RIDDLE_SUBJECTS)
        logging.info(f"[RIDDLE] Starting session | Subject: {subject}")

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{settings.ollama_base_url}/api/generate",
                json={
                    "model": settings.ollama_model,
                    "prompt": (
                        f"Generate a riddle about {subject}. Format exactly:\n"
                        "RIDDLE: [question]\n"
                        "ANSWER: [answer]\n"
                        "- Answer must be 1-3 words\n"
                        "- No special characters/underscores\n"
                        "Example:\n"
                        "RIDDLE: What has hands but can't clap?\n"
                        "ANSWER: clock"
                    ),
                    "stream": False,
                    "temperature": 0.5,
                    "options": {"max_length": 150},
                },
                timeout=15,
            ) as response:
                if response.status != 200:
                    await cmd_event.chat.send_message(cmd_event.room.name, "Riddle machine broke DinkDonk")
                    return
                data = await response.json()
                full_response = data.get("response", "").strip()

        answer = "unknown"
        if "ANSWER:" in full_response:
            _, answer_part = full_response.split("ANSWER:", 1)
            answer = re.sub(r"[^a-z0-9 ]", "", answer_part.strip().lower())
            answer = re.sub(r"^(a|an|the)\s+", "", answer)

        riddle_text = full_response.split("ANSWER:")[0].replace("RIDDLE:", "").strip()
        logging.info(f"[RIDDLE] Generated | Q: {riddle_text} | A: {answer}")
        await cmd_event.chat.send_message(cmd_event.room.name, f"Riddle: {riddle_text} Nerdge")

        room_name = cmd_event.room.name

        # Phase 1: no hint
        correct_user = await _watch_for_answer(room_name, answer, datetime.now(), RIDDLE_PHASE_SECONDS)
        if correct_user:
            await increment_neko_kisses(correct_user)
            kisses = await get_neko_kisses(correct_user)
            await cmd_event.chat.send_message(
                room_name,
                f"Correct {correct_user}! peepoGolfClap The answer was {answer}. Neko Kisses: {kisses} catKISS",
            )
            return

        # Phase 2: with hint
        hint = generate_hint(answer)
        logging.info(f"[RIDDLE] Hint generated | Hint: {hint}")
        await cmd_event.chat.send_message(room_name, f"Hint: {hint}")

        correct_user = await _watch_for_answer(room_name, answer, datetime.now(), RIDDLE_PHASE_SECONDS)
        if correct_user:
            await increment_neko_kisses(correct_user)
            kisses = await get_neko_kisses(correct_user)
            await cmd_event.chat.send_message(
                room_name,
                f"Correct! {correct_user} peepoGolfClap The answer was {answer}. Neko Kisses: {kisses}",
            )
            return

        logging.info(f"[RIDDLE] Expired | Answer: {answer}")
        await cmd_event.chat.send_message(
            room_name, f"Time's up! The answer was {answer.capitalize()}, that was obvious Nerdge"
        )

    except Exception as e:
        logging.error(f"[RIDDLE] Error: {e}", exc_info=True)
        await cmd_event.chat.send_message(cmd_event.room.name, "Riddle system offline scrajj")


async def cmd_topneko(cmd: ChatCommand):
    """Top 5 Neko Kiss scores."""
    try:
        async with acquire_conn() as conn:
            top_users = await conn.fetch(
                "SELECT username, score FROM neko_kisses ORDER BY score DESC LIMIT 5"
            )
        if not top_users:
            await cmd.chat.send_message(cmd.room.name, "No Neko Kisses yet! Be the first! catKISS")
            return
        leaderboard = [
            f"{idx}. {user['username']} - {user['score']} MEOW" for idx, user in enumerate(top_users, 1)
        ]
        response = "Top Neko Kisses MEOW\n" + "\n".join(leaderboard)
        await cmd.chat.send_message(cmd.room.name, response[:500])
    except Exception as e:
        logging.error(f"Topneko error: {e}")
        await cmd.chat.send_message(cmd.room.name, "Leaderboard unavailable scrajj")


async def cmd_nekokiss(cmd: ChatCommand):
    """Individual Neko Kiss score."""
    target = cmd.parameter.strip().lower() if cmd.parameter else cmd.user.name.lower()
    try:
        async with acquire_conn() as conn:
            score = await conn.fetchval("SELECT score FROM neko_kisses WHERE username = $1", target)
        if not score:
            await cmd.chat.send_message(cmd.room.name, f"{target.capitalize()} has no Neko Kisses yet FeelsBadMan")
            return
        await cmd.chat.send_message(cmd.room.name, f"{target.capitalize()} has {score} Neko Kisses! MEOW")
    except Exception as e:
        logging.error(f"Nekokiss error: {e}")
        await cmd.chat.send_message(cmd.room.name, "Score check failed scrajj")


# ── Trivia ───────────────────────────────────────────────────────────────

CATEGORY_MAP = {
    "general": 9, "books": 10, "film": 11, "music": 12, "musicals": 13,
    "television": 14, "video games": 15, "board games": 16, "science": 17,
    "computers": 18, "mathematics": 19, "mythology": 20, "sports": 21,
    "geography": 22, "history": 23, "politics": 24, "art": 25,
    "celebrities": 26, "animals": 27, "vehicles": 28, "comics": 29,
    "gadgets": 30, "anime": 31, "cartoon": 32,
}

MAX_HINT_LENGTH = 40
MAX_HINT_WORDS = 3
MAX_ANSWER_LENGTH = 60
TRIVIA_COOLDOWN_SECONDS = 30


def normalize_answer(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9 ]", "", s)
    return re.sub(r"^(a |an |the )", "", s)


def truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


async def wait_for_answer(answer: str, channel_name: str, start: datetime, timeout_s: float) -> str | None:
    end = start + timedelta(seconds=timeout_s)
    norm_ans = normalize_answer(answer)
    while datetime.now() < end:
        await asyncio.sleep(0.5)
        for msg in message_history:
            if msg["channel"].lower() != channel_name.lower():
                continue
            if datetime.fromisoformat(msg["time"]) < start:
                continue
            if normalize_answer(msg["text"]) == norm_ans:
                return msg["user"].lower()
    return None


class TriviaManager:
    """Two-phase trivia rounds: OpenTDB categories or LLM-generated topics."""

    instance: "TriviaManager | None" = None

    def __init__(self):
        self.lock = asyncio.Lock()
        self.active = False
        self.last_end: datetime = datetime.min

    async def fetch_opentdb(self, category_id: int) -> tuple[str, str]:
        url = f"https://opentdb.com/api.php?amount=1&type=multiple&category={category_id}"
        async with aiohttp.ClientSession() as sess:
            async with sess.get(url, timeout=10) as resp:
                resp.raise_for_status()
                data = await resp.json()
        r = data["results"][0]
        return html.unescape(r["question"]), html.unescape(r["correct_answer"])

    async def fetch_openai(self, topic: str) -> tuple[str, str]:
        import json as _json

        client = make_async_client()
        try:
            resp = await client.chat.completions.create(
                model=settings.ollama_model,
                messages=[
                    {
                        "role": "system",
                        "content": 'You are a trivia generator. Output exactly JSON {"question":"...","answer":"..."}.',
                    },
                    {"role": "user", "content": topic},
                ],
                temperature=0.8,
                timeout=15,
            )
        finally:
            await client.close()
        text = resp.choices[0].message.content.strip()
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            try:
                obj = _json.loads(m.group(0))
                return obj["question"], obj["answer"]
            except Exception:
                pass
        return f"{topic} trivia?", topic

    @staticmethod
    def _make_hint_static(ans: str) -> str:
        def hint_word(w: str) -> str:
            parts = re.split(r"(-)", w)
            out = []
            for t in parts:
                if t == "-":
                    out.append("-")
                elif len(t) <= 2:
                    out.append(t[0] + "_" * (len(t) - 1))
                else:
                    out.append(t[0] + "_" * (len(t) - 2) + t[-1])
            return "".join(out)

        full_hint = " ".join(hint_word(w) for w in ans.split(" "))
        truncated = truncate(full_hint, MAX_HINT_LENGTH)
        words = truncated.split()
        if len(words) > MAX_HINT_WORDS:
            return " ".join(words[:MAX_HINT_WORDS]) + "..."
        return truncated

    async def cmd_trivia(self, cmd_event: ChatCommand):
        topic = (cmd_event.parameter or "").strip()
        room_name = cmd_event.room.name

        for word in topic.split():
            if word in BANNED_WORDS:
                return await cmd_event.chat.send_message(room_name, f"Fuck you {cmd_event.user.name}")

        async with self.lock:
            now = datetime.now()
            if self.active or (now - self.last_end).total_seconds() < TRIVIA_COOLDOWN_SECONDS:
                return
            self.active = True

        if topic.lower() in CATEGORY_MAP:
            try:
                question, answer = await self.fetch_opentdb(CATEGORY_MAP[topic.lower()])
            except Exception:
                await cmd_event.chat.send_message(room_name, "Trivia unavailable, try again later.")
                self.active = False
                self.last_end = datetime.now()
                return
        else:
            question, answer = await self.fetch_openai(topic or "general knowledge")

        # Phase 1: no hint
        start1 = datetime.now()
        await cmd_event.chat.send_message(room_name, f"Trivia: {truncate(question, MAX_ANSWER_LENGTH)}")
        user = await wait_for_answer(answer, room_name, start1, 15.0)
        if user:
            await cmd_event.chat.send_message(
                room_name,
                f"{user} got it right! The answer was {truncate(answer, MAX_ANSWER_LENGTH)}. +10 points peepoGolfClap ",
            )
            self.active = False
            self.last_end = datetime.now()
            return

        # Phase 2: with hint
        await cmd_event.chat.send_message(room_name, f"Hint: {self._make_hint_static(answer)}")
        start2 = datetime.now()
        user = await wait_for_answer(answer, room_name, start2, 15.0)
        if user:
            await cmd_event.chat.send_message(
                room_name,
                f"{user} got it right! The answer was {truncate(answer, MAX_ANSWER_LENGTH)}. +5 points peepoGolfClap ",
            )
            self.active = False
            self.last_end = datetime.now()
            return

        await cmd_event.chat.send_message(
            room_name, f"No one answered correctly! The correct answer was: {truncate(answer, MAX_ANSWER_LENGTH)}"
        )
        self.active = False
        self.last_end = datetime.now()


TriviaManager.instance = TriviaManager()


# ── Random rolls & misc ──────────────────────────────────────────────────

FISHES = ["AAUGH", "Joel", "FishMoley", "CrabRave", "EEEL", "NESSIE", "patrickPls", "spongePls", "OOOO", "🦈", "🐠", "🐬", "je_ek"]


async def fish(cmd_event: ChatCommand):
    caught = random.choice(FISHES)
    await cmd_event.chat.send_message(cmd_event.room, f"Fishinge {cmd_event.user.name} caught a {caught}")


@ban_wrapper
async def choose(cmd_event: ChatCommand):
    if not cmd_event.parameter:
        return
    valid_choices = [c.strip() for c in cmd_event.parameter.split() if c.strip() and c.strip().isalnum()]
    if not valid_choices:
        return
    logging.info(f"choices: {valid_choices}")
    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name} I choose {random.choice(valid_choices)}")


async def unsubroll(cmd: ChatCommand):
    """!roll for non-subscribers only."""
    if cmd.user.subscriber:
        logging.info(f"is subscriber? {cmd.user.subscriber}")
        return
    try:
        max_roll = int(cmd.parameter.split()[0])
        result = random.randint(0, max_roll)
        await cmd.chat.send_message(cmd.room, text=f"{cmd.user.name} has rolled {result} / {max_roll}!")
    except (ValueError, IndexError):
        await cmd.chat.send_message(cmd.room, text="Usage: !roll <max-number>")


async def mycolor(cmd: ChatCommand):
    user_color = cmd.user.color or "#FFFFFF"
    await cmd.chat.send_message(cmd.room, text=f"{cmd.user.name}, your current chat color is: {user_color}")


async def dles(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(cmd_event.room, "nytimes.com/games/wordle/index.html | scrandle.com | bandle.app | enclose.horse")


# ── !pp / !clit size rolls ───────────────────────────────────────────────


async def pp(cmd_event: ChatCommand):
    """Random pp size with equal probability categories."""
    target = cmd_event.parameter.strip() if cmd_event.parameter else cmd_event.user.name

    category = random.choice(["tiny", "average", "big", "huge"])

    if category == "tiny":
        size = round(random.uniform(0.1 * 2.54, 2.0 * 2.54), 1)
        reactions = [
            f"LMAO {target}'s pp is only {size} cm 😂 tiny pp energy! How cute FeelsWowMan ",
            f"Damn {target}, {size} cm? That's just sad MAAAAN and cute FeelsWowMan",
            f"{size} cm pp? {target} packing a tic tac peepoDetective a cute lil tic tac FeelsWowMan",
            f"RIP {target}'s {size} cm cute pp... at least you're funny? Classic",
        ]
    elif category == "average":
        size = round(random.uniform(2.0 * 2.54, 5.0 * 2.54), 1)
        reactions = [
            f"{target}'s {size} cm pp is perfectly average Hmmge",
            f"Nothing special here - {target} rocking a standard {size} cm pp SHRUG",
            f"{size} cm? {target} is the definition of 'meh' pp energy muh",
            f"Average {size} cm pp for {target}... moving on PEEPERS",
        ]
    elif category == "big":
        size = round(random.uniform(5.0 * 2.54, 8.0 * 2.54), 1)
        reactions = [
            f"Respectable {size} cm pp on {target}! FeelsOkayMan",
            f"{target} packing a solid {size} cm pp! Not bad FlushedOmega",
            f"Damn {target}, that {size} cm pp looking kinda nice Flirt",
            f"Above average {size} cm pp detected on {target}! peepoCheering",
        ]
    else:  # huge
        size = round(random.uniform(8.0 * 2.54, 15.0 * 2.54), 1)
        reactions = [
            f"HOLY SHIT {target}'s {size} cm PP! GIGACHAD ALERT GIGA",
            f"{size} cm?! {target} packing a whole ass arm! FeelsWowMan",
            f"MODS! BAN {target} FOR THAT {size} cm MONSTER PP! Freak",
            f"Everyone bow down to {target}'s {size} cm god pp COCKA",
        ]

    await cmd_event.chat.send_message(cmd_event.room, random.choice(reactions))


CLIT_EMOTES = ["FeelsWowMan", "Flirt", "FlushedOmega", "peepoDetective", "peepoCheering", "MMMM"]


async def clit(cmd_event: ChatCommand):
    """Random clit size with playful categories (values in millimeters)."""
    target = cmd_event.parameter.strip() if cmd_event.parameter else cmd_event.user.name

    category = random.choice(["micro", "petite", "average", "extra", "legendary"])

    if category == "micro":
        size = round(random.uniform(0.5, 1.9), 1)
        reactions = [
            f"OMG {target}'s clit is {size} mm — blink and you'll miss it FeelsWowMan",
            f"{target} packed a microscopic gem: {size} mm. Cute AF peepoDetective",
            f"Ta-da! {target} is rocking a {size} mm micro-clit. Pocket-sized energy!",
            f"{size} mm? That's the 'I could hide it in a button' tier. Adorable.",
        ]
    elif category == "petite":
        size = round(random.uniform(2.0, 3.9), 1)
        reactions = [
            f"{target}'s clit is {size} mm — small, sassy, and absolutely disruptive Flirt",
            f"{size} mm on {target}. Petite but makes a statement. Cute chaos!",
            f"Petite and proud: {target} at {size} mm is peak snack energy ",
            f"{target} pulling the '2-3 mm flex' — surprisingly charming, {size} mm!",
        ]
    elif category == "average":
        size = round(random.uniform(4.0, 7.0), 1)
        reactions = [
            f"{target} sits nicely in the midpack with {size} mm — reliable and juicy Hmmge",
            f"{size} mm? {target} is that steady 10/10 friend everyone trusts.",
            f"Classic {size} mm on {target}. Solid, dependable, and frankly classy.",
            f"Average? Maybe. Fun? Definitely. {target} at {size} mm is perfectly fine.",
        ]
    elif category == "extra":
        size = round(random.uniform(7.1, 12.0), 1)
        reactions = [
            f"WOAH {target} got a {size} mm surprise — chat, take a knee FlushedOmega",
            f"{target} just upgraded to {size} mm — unexpectedly majestic!",
            f"{size} mm?! Someone's bringing the drama. Respect the package.",
            f"Okay {target}, that {size} mm is not a drill. Hats off, legend.",
        ]
    else:  # legendary
        size = round(random.uniform(12.1, 20.0), 1)
        reactions = [
            f"HOLY MOLY {target} at {size} mm — is that a clit or a monument? GIGACHAD",
            f"{size} mm? {target} broke the scale and our expectations. ICONIC.",
            f"Call historians — {target}'s {size} mm will be taught in lore classes.",
            f"Mods, is size allowed to be this legendary? {target} at {size} mm is illegal levels of wow.",
        ]

    emote = random.choice(CLIT_EMOTES)
    await cmd_event.chat.send_message(cmd_event.room, f"{random.choice(reactions)} {emote}")
