"""Client for the moonmoon.chat chat-log API.

Message histories are cached per user as JSON under
settings.chatters_messages_path and aggregate counts are mirrored into the
user_messages table, so repeat lookups only fetch what's new.
"""

from __future__ import annotations

import json
import logging
import os
import random
from datetime import datetime

import aiofiles
import aiohttp

from neko.config import settings

API_BASE_URL = "https://moonmoon.chat/api/log"
BATCH_SIZE = 100_000  # max allowed by the API

# Bots whose messages are excluded from chains/analysis
IGNORED_BOTS = [
    "nekomancermeow", "bigwunkus", "cutedeerbot", "scripbozo",
    "moonmoon_nam", "nightbot", "sumbot_", "zeropercentdown",
]


def _user_cache_file(username: str) -> str:
    settings.chatters_messages_path.mkdir(parents=True, exist_ok=True)
    return os.path.join(settings.chatters_messages_path, f"{username}.json")


async def get_api_total(username: str) -> int:
    """Total message count for a user, straight from the API."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{API_BASE_URL}/{username}?size=1") as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("totalMessages", 0)
                logging.error(f"API total check failed: {response.status}")
                return 0
    except Exception as e:
        logging.error(f"API total fetch error: {e}", exc_info=True)
        return 0


def count_night_vs_day_messages(messages: list[dict]) -> tuple[int, int]:
    """Split messages into (night, day) buckets by hour/weekday heuristics."""
    night_count = 0
    day_count = 0
    for msg in messages:
        try:
            dt = datetime.strptime(msg["time"], "%Y-%m-%dT%H:%M:%SZ")
            if dt.weekday() in (2, 6):
                day_count += 1
            elif dt.hour >= 23 or dt.hour < 6:
                night_count += 1
            else:
                day_count += 1
        except Exception as e:
            logging.warning(f"Error processing message time: {e}")
    return night_count, day_count


async def fetch_user_messages(username: str, db_pool) -> dict:
    """Fetch a user's messages, incrementally.

    Only hits the API when the remote total differs from the local cache;
    new messages are merged into the JSON cache and aggregate counts are
    upserted into user_messages.
    """
    logging.info(f"fetch_user_messages called for {username}")
    file_path = _user_cache_file(username)

    empty = {"messages": [], "lastId": 0, "total_messages": 0, "total_onliner": 0, "total_offliner": 0}
    if os.path.exists(file_path):
        try:
            async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
                local_data = json.loads(await f.read())
        except json.JSONDecodeError as e:
            logging.error(f"JSON decode error for {username}: {e}")
            local_data = dict(empty)
    else:
        local_data = dict(empty)

    local_total = local_data.get("total_messages", len(local_data.get("messages", [])))
    last_id = local_data.get("lastId", 0)

    base_url = f"{API_BASE_URL}/{username}"
    async with aiohttp.ClientSession() as sess:
        async with sess.get(f"{base_url}?size=1&startIndex=0") as resp:
            if resp.status == 200:
                info = await resp.json()
                remote_total = info.get("totalMessages", 0)
                logging.info(f"Remote totalMessages={remote_total}, local total_messages={local_total}")
            else:
                logging.error(f"Failed to fetch remote total: HTTP {resp.status}")
                remote_total = local_total

    if remote_total == local_total:
        logging.info("Local data up-to-date; no fetch needed")
        return local_data

    all_messages = local_data.get("messages", [])
    new_messages: list[dict] = []
    start = last_id
    async with aiohttp.ClientSession() as sess:
        while True:
            async with sess.get(f"{base_url}?size={BATCH_SIZE}&startIndex={start}") as resp:
                if resp.status != 200:
                    logging.error(f"API error HTTP {resp.status}")
                    break
                data = await resp.json()
                msgs = data.get("messages", [])
                if not msgs:
                    break
                logging.info(f"Batch fetched: {start} - {start + len(msgs)} ({len(msgs)} msgs)")
                new_messages.extend(m for m in msgs if m.get("id", 0) > last_id)
                if data.get("finalPage", True):
                    break
                start = msgs[-1].get("id", start)

    if new_messages:
        new_messages.sort(key=lambda x: x["id"], reverse=True)
        all_messages = new_messages + all_messages

    on, off = count_night_vs_day_messages(all_messages)
    result = {
        "messages": all_messages,
        "lastId": all_messages[0]["id"] if all_messages else last_id,
        "total_onliner": on,
        "total_offliner": off,
        "total_messages": len(all_messages),
    }

    async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(result, ensure_ascii=False, indent=4))

    logging.info(f"Saving JSON and updating DB for {username}")
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO user_messages(username, total_onliner, total_offliner, total_messages, last_processed_id)
            VALUES($1,$2,$3,$4,$5)
            ON CONFLICT(username) DO UPDATE SET
              total_onliner = EXCLUDED.total_onliner,
              total_offliner = EXCLUDED.total_offliner,
              total_messages = EXCLUDED.total_messages,
              last_processed_id = EXCLUDED.last_processed_id
            """,
            username,
            on,
            off,
            result["total_messages"],
            result["lastId"],
        )
    return result


def load_user_messages_from_json(username: str) -> list[dict]:
    file_path = _user_cache_file(username)
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f).get("messages", [])
    return []


async def markov_chain_user(chatter: str | None = None) -> str:
    """Build a pseudo-Markov phrase from random snippets of recent chat."""
    target = "all" if chatter is None else chatter.lower()
    url = f"{API_BASE_URL}/{target}?size=1000&startIndex=0"
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status != 200:
                return f"Failed to retrieve data (Status: {response.status})"
            try:
                data = await response.json()
                msgs = [
                    msg.get("message")
                    for msg in data.get("messages", [])
                    if msg.get("username", "").lower() not in IGNORED_BOTS and "message" in msg
                ]
                if not msgs:
                    return "No valid messages found."

                maxlen = 100
                final_phrase = ""
                while len(final_phrase) < maxlen and msgs:
                    words = random.choice(msgs).split()
                    num_words = min(3, len(words))
                    if num_words == 0:
                        continue
                    start_index = random.randint(0, len(words) - num_words)
                    selected_phrase = " ".join(words[start_index : start_index + num_words])
                    if len(final_phrase) + len(selected_phrase) + 1 <= maxlen:
                        final_phrase += selected_phrase + " "
                    else:
                        break
                return f"{target.capitalize()}: {final_phrase.strip()}" if chatter else final_phrase.strip()
            except Exception as e:
                logging.error(f"❌ Error processing markov_chain_user: {e}")
                return "❌ Error retrieving chat data."
