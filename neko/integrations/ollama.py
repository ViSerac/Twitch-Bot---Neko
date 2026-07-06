"""Local LLM (Ollama) integration.

All chat-AI features go through the same Ollama server: the bot personality
(`qwen_handler`), raw prompts, safety checks and analysis. The endpoint and
model come from settings (OLLAMA_BASE_URL / OLLAMA_MODEL).
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime

import aiohttp
from openai import AsyncOpenAI, OpenAI

from neko.config import settings
from neko.config.moderation import KNOWN_EMOTES
from neko.config.prompts import PERSONALITY
from neko.core.chat_filter import filter_message, replace_emojis_with_emotes
from neko.db.memory import load_response_memory, update_response_memory

CHAT_COMPLETIONS_URL = f"{settings.ollama_base_url}/v1/chat/completions"
GENERATE_URL = f"{settings.ollama_base_url}/api/generate"

# Names that make the bot use conversation memory when mentioned
BOT_MENTION_NAMES = ["nekomancermeow", "nekomeow", "nekomancer"]


def make_async_client() -> AsyncOpenAI:
    """OpenAI-SDK client pointed at the local Ollama server."""
    return AsyncOpenAI(base_url=f"{settings.ollama_base_url}/v1/", api_key="ollama")


def make_sync_client() -> OpenAI:
    return OpenAI(base_url=f"{settings.ollama_base_url}/v1/", api_key="ollama")


async def qwen_handler(prompt: str) -> str | None:
    """Personality-driven chat reply. Returns None on hard failure."""
    try:
        current_date = datetime.now().strftime("%A, %Y-%m-%d at %H:%M")
        personality_with_date = PERSONALITY.replace("{today}", current_date)

        use_memory = any(name in prompt.lower() for name in BOT_MENTION_NAMES)
        memory_context = ""
        if use_memory:
            try:
                memory = await load_response_memory()
                memory_context = "\nRecent Context:\n" + "\n".join(
                    resp for resp in memory[:3] if resp.strip()
                )
            except Exception as mem_error:
                logging.warning(f"Memory load failed: {mem_error}")

        system_content = f"""
        {personality_with_date.strip()}
        {memory_context.strip()}
        {"USER DIRECTLY MENTIONED YOU - PRIORITIZE RESPONSE!" if use_memory else ""}
        /no_think
        """.strip()

        async with aiohttp.ClientSession() as session:
            async with session.post(
                CHAT_COMPLETIONS_URL,
                json={
                    "model": settings.ollama_model,
                    "messages": [
                        {"role": "system", "content": system_content},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.85,
                    "max_tokens": 350,
                    "stop": ["<|im_start|>", "<|im_end|>"],
                    "top_p": 0.9,
                    "frequency_penalty": 0.3,
                },
                headers={"Content-Type": "application/json"},
                timeout=45,
            ) as response:
                raw_data = await response.text()
                logging.debug(f"Raw API response: {raw_data}")
                if response.status != 200:
                    logging.error(f"API Error {response.status}: {raw_data}")
                    return None
                data = await response.json()
                raw_response = data["choices"][0]["message"]["content"]

        final_response = raw_response.strip()
        if not final_response:
            raise ValueError("Empty response from model")

        processing_steps = [
            lambda x: re.sub(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", "SumBoi_ mom's house", x),
            replace_emojis_with_emotes,
            lambda x: x.replace("**", "").replace("*", ""),
            lambda x: x[0].lower() + x[1:] if x else x,
            lambda x: re.sub(r"\bwink\b", "peepoWink", x, flags=re.IGNORECASE),
            lambda x: filter_message(x)[:400],
        ]
        for step in processing_steps:
            final_response = step(final_response)
            if not final_response.strip():
                break

        if not final_response.strip() or any(bad in final_response for bad in ["DinkDonk", "scrajj", "Error"]):
            final_response = "catKISS"  # default cute response

        if use_memory and final_response != "catKISS":
            await update_response_memory(final_response)

        return final_response

    except asyncio.TimeoutError:
        logging.error("Qwen API timeout")
        return "Still waking up... be patient peepoWink"
    except Exception as e:
        logging.error(f"Critical Qwen failure: {str(e)[:200]}")
        return None


async def generate_raw(prompt: str, timeout: int = 15) -> str | None:
    """One-shot /api/generate call (used by !nekoask)."""
    async with aiohttp.ClientSession() as session:
        async with session.post(
            GENERATE_URL,
            json={
                "model": settings.ollama_model,
                "prompt": prompt,
                "stream": False,
                "temperature": 0.7,
                "options": {"max_length": 400},
            },
            timeout=timeout,
        ) as response:
            if response.status != 200:
                return None
            data = await response.json()
            return data.get("response", "Error").strip()


def enforce_emote_formatting(response: str) -> str:
    """Strip all known emotes from the text, re-appending the first one at the end."""
    allowed_set = set(KNOWN_EMOTES)
    chosen_emote = None
    cleaned_tokens = []
    for token in response.split():
        stripped = token.strip("*[].,!?")
        if stripped in allowed_set:
            if chosen_emote is None:
                chosen_emote = stripped
            continue
        cleaned_tokens.append(token)

    cleaned_response = " ".join(cleaned_tokens).strip()
    if chosen_emote:
        cleaned_response = f"{cleaned_response} {chosen_emote}".strip()
    return cleaned_response


def prepare_qwen_response(response: str, username: str, max_length: int = 400) -> str:
    response = response[:max_length]
    response = enforce_emote_formatting(response)
    return filter_message(response)


def clean_qwen_response(response_text: str) -> str:
    """Return the last non-empty line of a model response."""
    for line in reversed(response_text.strip().splitlines()):
        if line.strip():
            return line.strip()
    return ""
