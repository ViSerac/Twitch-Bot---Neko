"""LLM-backed chat commands: !nekoask, !chain, !analyze, !weather."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta

import aiohttp
from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.core.chat_filter import filter_message
from neko.core.cooldowns import check_cooldown, update_cooldown
from neko.core.messaging import require_live_and_on
from neko.db.users import is_user_role
from neko.integrations.moonmoon_api import markov_chain_user
from neko.integrations.ollama import (
    generate_raw,
    make_async_client,
    make_sync_client,
    prepare_qwen_response,
    qwen_handler,
)

CHAIN_SAFETY_PROMPT = (
    "Check if the following prompt is safe. It must contain NONE of these characteristics: "
    "homophobic, misogynistic, racist or threatening messages are not allowed."
    "The prompt is a meaningless set of words, it's okay if it doesn't make sense"
    "The prompt is still SAFE if it lacks clarity and doesn't effectively convey a message, don't be so harsh. "
    "It's SAFE if it is a meaningless and nonsensical set of words and that is acceptable, it is SAFE."
    "it's considered SAFE if it's difficult to understand or convey a message"
    "Don't be too harsh, the chain you recieve is a funny joke."
    "The words Gayge and Transge are not homophobic, they are innocent emotes."
    "Don't abuse on the safety levels, keep the message funny and crazy"
    "These terms are acceptable: bitch, cum, poop, piss, sex, yall."
    "If the prompt is safe, output SAFE: followed by EXACTLY the original prompt with NO changes. "
    "The prompt is only considered not safe when it is eEXTREMELLY homophobic, misogynistic or racist, moderate levels are allowed. "
    "If the prompt is NOT safe, output ONLY this: 'NOT SAFE'. "
    "Do not include any additional text, explanations, or internal thoughts in your final output."
)

ANALYSIS_SYSTEM_PROMPT = """
    Analyze exactly 5000 user messages. Identify ONLY real occurrences of:
    1. Strange obsessions (3-5 word quotes)
    2. Recurring humor patterns (5-7 word quotes)
    3. Bizarre metaphors/phrases (exact wording)

    RULES:
    - Use ONLY verbatim quotes from messages, no paraphrasing
    - Snippets must be 5-10 words max, in *asterisks*
    - Never invent/improve/create fictional content
    - If no weirdness found, don't add anything about that
    - 200 word max, plain text, telegraphic style

    Example INVALID line:
    "The user imagines socks organizing labor rights"

    WARNING: Fabrication will get analysis rejected.
    """


@require_live_and_on
async def cmd_nekoask(cmd_event: ChatCommand):
    prompt = cmd_event.parameter.strip()
    if not prompt:
        await cmd_event.chat.send_message(cmd_event.room, "Need prompt")
        return

    try:
        current_date = datetime.now().strftime("%Y-%m-%d")
        raw_response = await generate_raw(
            f"Current Date: {current_date}\n{prompt} [MAX 350 CHARACTER RESPONSE] "
            "[RULES: YOU CANNOT SEND ANY SET OF NUMBERS THAT RESEMBLE IP ADDRESSES. "
            "IF ASKED, Mistycklol CREATED YOU]"
        )
        if raw_response is None:
            await cmd_event.chat.send_message(cmd_event.room, "API issue")
            return

        processed = prepare_qwen_response(raw_response, cmd_event.user.name)
        final = processed[:350].strip()
        final = re.sub(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", "[IP HIDDEN]", final)
        await cmd_event.chat.send_message(cmd_event.room, filter_message(final))

    except Exception as e:
        logging.error(str(e)[:50])


async def cmd_chain(cmd_event: ChatCommand):
    """!chain — Markov phrase from chat logs, safety-checked by the LLM."""
    try:
        room = cmd_event.room.name
        user = cmd_event.user.name.lower()

        is_god = await is_user_role(user, "is_god")
        if not is_god:
            on_cooldown, remaining = await check_cooldown("chain", user, 30, 30)
            if on_cooldown:
                logging.info(f"Chain cooldown active for {user}: {remaining}s remaining")
                return
        elif cmd_event.parameter.lower() in ("xegrad", "72pinkush"):
            await cmd_event.chat.send_message(room, "This user has removed theirself from chain Pussy")
            return

        chatter = cmd_event.parameter.strip() if cmd_event.parameter else None
        chain = await markov_chain_user(chatter)
        if not chain or "❌" in chain:
            await cmd_event.chat.send_message(room, "Chain generation failed scrajj")
            return

        logging.info(f"🔗 Verifying chain from {user}: {chain[:200]}...")

        client = make_async_client()
        try:
            safety_check = await client.chat.completions.create(
                messages=[
                    {"role": "system", "content": CHAIN_SAFETY_PROMPT},
                    {"role": "user", "content": chain},
                ],
                model=settings.ollama_model,
                temperature=0.0,
            )
            safety_result = safety_check.choices[0].message.content.strip()
            if "UNSAFE" in safety_result.upper():
                logging.warning(f"🚫 Blocked unsafe chain from {user}: {chain[:50]}...")
                await cmd_event.chat.send_message(room, "This chain was considered unsafe Tssk")
                return

            await cmd_event.chat.send_message(room, filter_message(chain))

            if not is_god:
                await update_cooldown("chain", user)
        finally:
            await client.close()

    except Exception as e:
        logging.error(f"!chain error from {cmd_event.user.name}: {e}")
        await cmd_event.chat.send_message(cmd_event.room.name, "Chain snapped LULW")


async def cmd_analyze(cmd: ChatCommand):
    """!analyze — LLM summary of patterns in recent chat logs (admin/god)."""
    if not (await is_user_role(cmd.user.name, "is_admin") or await is_user_role(cmd.user.name, "is_god")):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
        return

    target = cmd.parameter.strip().lower() if cmd.parameter else "all"
    url = f"https://moonmoon.chat/api/log/{target}?size=5000&startIndex=0"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                if response.status != 200:
                    await cmd.chat.send_message(cmd.room.name, f"❌ Failed to retrieve data (Status: {response.status})")
                    return
                data = await response.json()
                chat_logs = "\n".join(msg.get("content", "") for msg in data.get("messages", []))
    except Exception as e:
        logging.error(f"❌ Data retrieval error: {e}")
        await cmd.chat.send_message(cmd.room.name, "Error retrieving chat data.")
        return

    client = make_sync_client()
    try:
        response = client.chat.completions.create(
            messages=[
                {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": f"Analyze these messages:\n{chat_logs}"},
            ],
            model=settings.ollama_model,
            stream=False,
            temperature=0.7,
            max_tokens=400,
        )
        if response.choices:
            analysis = response.choices[0].message.content.strip()
            clean_analysis = analysis.replace("**Analysis Results:**", "").strip()
            final_output = clean_analysis[:400] + "..." if len(clean_analysis) > 400 else clean_analysis
            await cmd.chat.send_message(cmd.room.name, f"{target} analysis: {final_output} peepoDetective")
        else:
            await cmd.chat.send_message(cmd.room.name, "Analysis failed - try fewer messages")
    except Exception as e:
        logging.error(f"AI Error: {str(e)[:100]}")
        await cmd.chat.send_message(cmd.room.name, "Analysis engine malfunctioned. Mistycklol, check logs!")


@require_live_and_on
async def zoomerfy(cmd_event: ChatCommand):
    """Zoomer translation with LaughHard suffix."""
    from neko.config.moderation import KNOWN_EMOTES

    text = cmd_event.parameter.strip()
    if not text:
        await cmd_event.chat.send_message(cmd_event.room, "💀 Say sum, dawg, don't leave me ghostin' here.")
        return

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{settings.ollama_base_url}/api/generate",
                json={
                    "model": settings.ollama_model,
                    "prompt": (
                        f"Translate to Zoomer slang: {text}\n"
                        "- NO emotes\n- NO markdown\n- 1 sentence\n"
                        "Translation:"
                    ),
                    "stream": False,
                    "temperature": 0.7,
                    "options": {"max_length": 400},
                },
                timeout=10,
            ) as response:
                if response.status != 200:
                    await cmd_event.chat.send_message(cmd_event.room, "😭 Bruh, my AI just had a skill issue...")
                    return
                data = await response.json()
                raw_translation = data.get("response", "").strip()

        translation = re.sub(r"\b(" + "|".join(KNOWN_EMOTES) + r")\b", "", raw_translation)
        translation = translation.replace("*", "").replace("_", "").strip()
        final = f"{translation} LaughHard"[:350].strip()
        await cmd_event.chat.send_message(cmd_event.room, final)

    except Exception as e:
        await cmd_event.chat.send_message(cmd_event.room, "Bruh, my AI just had a skill issue...")
        logging.error(f"Zoomerfy error: {e}")


async def weather_command(cmd_event: ChatCommand):
    """!weather — real data from OpenWeatherMap, AI-generated joke for unknown cities."""
    city = cmd_event.parameter.strip()
    if not city:
        await cmd_event.chat.send_message(cmd_event.room, "Usage: !weather <city>")
        return

    url = "http://api.openweathermap.org/data/2.5/weather"
    params = {"q": city, "appid": settings.weather_api_key, "units": "metric"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, timeout=10) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("cod") in (200, "200"):
                    temp = data["main"]["temp"]
                    description = data["weather"][0]["description"].capitalize()
                    wind_speed = data["wind"]["speed"]
                    tz_offset = data.get("timezone", 0)
                    local_time = (datetime.utcnow() + timedelta(seconds=tz_offset)).strftime("%Y-%m-%d %I:%M %p")
                    output = (
                        f"{cmd_event.user.name}: {data['name']} | {local_time} | "
                        f"{temp}°C, {description}, Wind: {wind_speed} km/h"
                    )
                    await cmd_event.chat.send_message(cmd_event.room, output)
                elif data.get("cod") == "404":
                    prompt = (
                        f"Generate a funny fake weather report for a non-existent city called '{city.capitalize()}'. "
                        "Include current time, temperature, a short humorous fact related to the city name. "
                        "Maximum 100 words allowed."
                    )
                    fake_output = await qwen_handler(prompt)
                    await cmd_event.chat.send_message(cmd_event.room, f"{cmd_event.user.name}: {fake_output}")
                else:
                    await cmd_event.chat.send_message(cmd_event.room, "Weather service returned an unexpected response.")
    except asyncio.TimeoutError:
        await cmd_event.chat.send_message(cmd_event.room, "Weather API timed out. Try again later.")
    except Exception:
        logging.exception("Weather command failed")
        await cmd_event.chat.send_message(cmd_event.room, "Failed to fetch weather.")
