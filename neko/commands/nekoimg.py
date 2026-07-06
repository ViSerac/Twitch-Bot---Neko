"""!nekoimg — Gemini image generation with style presets and reference people.

God-gated at the top (as in the original bot's final state); subscriber gate
and daily quota below apply when that gate is lifted.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import date, datetime, timezone

from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.core.chat_filter import ban_wrapper, is_message_banned
from neko.db.pool import acquire_conn
from neko.db.users import is_user_role
from neko.integrations.gemini import generate_image, load_reference_images, upload_bytes_with_fallback
from neko.integrations.s3 import upload_image_to_s3_async

# ── Prompt configuration ─────────────────────────────────────────────────

PERSISTENT_PROMPT = os.environ.get(
    "NEKO_PERSISTENT_PROMPT",
    "high definition, HD, 4K, realistic, good quality, impressive quality, detailed, very detailed, "
    "8k, ultra detailed, highres, masterpiece, best quality, amazing quality",
)
NEGATIVE_PROMPT = os.environ.get(
    "NEKO_NEGATIVE_PROMPT",
    ", no milking, milked, no nipples, no nipple, not naked, no ass, suggestive, no boobs, bad quality, "
    "worst quality, artistic error, wrong hand, wrong foot, bad anatomy, bad feet, bad reflection, "
    "bad perspective, bad arm, bad proportions, watermark, signature, artist name, copyright name, "
    "censored, text, error, cropped, worst quality, low quality, jpeg artifacts, ugly, duplicate, morbid, "
    "mutilated, out of frame, extra fingers, mutated hands, poorly drawn hands, poorly drawn face, "
    "mutation, deformed, blurry, dehydrated, extra limbs, cloned face, disfigured, gross proportions, "
    "malformed limbs, missing arms, missing legs, extra arms, extra legs, fused fingers, too many fingers, "
    "long neck, username",
)

PRESETS = {
    "default": {
        "prompt_add": "photorealistic photograph, ultra-detailed, 8k, never the focus, photo-realistic skin texture, sfw, do not crop the face from thestudio / natural lighting, shot on 85mm lens, shallow depth of field, realistic proportions, natural poses. DO NOT create an illustration, painting, cartoon, anime, digital art, or 3D render. Preserve natural facial features and realistic lighting. No stylized brush strokes or painting effects",
        "image_size": "1024x1024",
    },
    "photo": {
        "prompt_add": "photorealistic photograph, ultra-detailed, 8k, photo-realistic skin texture, studio / natural lighting, shot on 85mm lens, shallow depth of field, realistic proportions, natural poses. DO NOT create an illustration, painting, cartoon, anime, digital art, or 3D render. Preserve natural facial features and realistic lighting. No stylized brush strokes or painting effects",
        "image_size": "2048x1152",
    },
    "anime": {
        "prompt_add": "anime style, cel-shaded, vibrant colors, studio lighting, 2d illustration, high detail, 4k, very detailed",
        "image_size": "1024x1024",
    },
    "realistic": {
        "prompt_add": "photo-realistic, ultra-detailed, 35mm, cinematic lighting, realistic textures, 4k, very detailed",
        "image_size": "2048x1152",
    },
    "landscape": {
        "prompt_add": "epic landscape, ultra wide, atmospheric fog, volumetric light, high detail, 4k, very detailed",
        "image_size": "2048x1152",
    },
    "futuristic": {
        "prompt_add": "futuristic city, neon architecture, high-tech details, cinematic composition, 4k, very detailed",
        "image_size": "2048x1152",
    },
    "cyberpunk": {
        "prompt_add": "cyberpunk, neon rain, reflective surfaces, dystopian city, cinematic lightin, 4k, very detailedg",
        "image_size": "2048x1152",
    },
    "synthwave": {
        "prompt_add": "synthwave, neon grid, retro-futuristic, sunset gradient, cinematic atmosphere, 4k, very detailed",
        "image_size": "1600x900",
    },
    "vaporwave": {
        "prompt_add": "vaporwave, pastel palette, retro 80s aesthetics, washed colors, dreamy composition, 4k, very detailed",
        "image_size": "1600x900",
    },
    "lsd": {
        "prompt_add": "psychedelic, vibrant fractal patterns, surreal colors, high saturation, dreamlike, 4k, very detailed",
        "image_size": "1024x1024",
    },
    "portrait": {
        "prompt_add": "portrait, tight headshot, shallow depth of field, film grain, high detail, 4k, very detailed",
        "image_size": "1024x1536",
    },
    "watercolor": {
        "prompt_add": "watercolor painting, soft washes, paper texture, delicate color transitions",
        "image_size": "1536x2048",
    },
    "noir": {
        "prompt_add": "film noir, high contrast, dramatic shadows, rain-soaked street, moody lighting, 4k, very detailed",
        "image_size": "1024x1536",
    },
}

# Person tokens: when the prompt mentions the token, reference photos from the
# matching folder are attached and the token is replaced in the prompt.
PERSON_REFS = [
    {"token": os.environ.get("NEKO_PERSON_TOKEN", "moonmoon"), "folder": os.environ.get("NEKO_MOONMOON_GEN_PICS", str(settings.refs_dir / "moon-refs")), "max_images": 8},
    {"token": os.environ.get("NEKO_LOONA_TOKEN", "loona"), "folder": os.environ.get("NEKO_LOONA_GEN_PICS", str(settings.refs_dir / "loona-refs")), "max_images": 8},
    {"token": os.environ.get("KAT_GEN_PICS_GEN_TOKEN", "kat"), "folder": os.environ.get("KAT_GEN_PICS", str(settings.refs_dir / "kat-refs")), "max_images": 8},
    {"token": os.environ.get("GARRET_GEN_PICS_GEN_TOKEN", "garret"), "folder": os.environ.get("GARRET_GEN_PICS", str(settings.refs_dir / "garret-refs")), "max_images": 8},
]

USER_DAILY_LIMIT = int(os.environ.get("NEKOIMG_DAILY_LIMIT", "3"))

# ── Stats (global counter + cost tracking) ───────────────────────────────

STATS_FILE = settings.base_path / os.environ.get("NEKOIMG_STATS_FILE", "nekoimg_stats.json")
STATS_LOCK = asyncio.Lock()


def _sync_load_stats() -> dict:
    if not STATS_FILE.exists():
        return {"count": 0}
    try:
        return json.loads(STATS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"count": 0}


def _sync_save_stats(stats: dict) -> None:
    STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")


async def incr_stats(n: int = 1) -> dict:
    async with STATS_LOCK:
        loop = asyncio.get_running_loop()
        stats = await loop.run_in_executor(None, _sync_load_stats)
        stats["count"] = int(stats.get("count", 0)) + int(n)
        stats["last_ts"] = int(time.time())
        await loop.run_in_executor(None, _sync_save_stats, stats)
        return stats


# ── Daily quota (nekoimg_usage table) ────────────────────────────────────


async def get_user_count_today(username: str) -> int:
    async with acquire_conn() as conn:
        row = await conn.fetchrow(
            "SELECT count FROM nekoimg_usage WHERE username = $1 AND day = $2",
            username.lower(),
            date.today(),
        )
    return int(row["count"]) if row else 0


async def increment_user_count(username: str, n: int = 1) -> int:
    async with acquire_conn() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO nekoimg_usage (username, day, count)
            VALUES ($1, $2, $3)
            ON CONFLICT (username, day) DO UPDATE
              SET count = nekoimg_usage.count + EXCLUDED.count
            RETURNING count;
            """,
            username.lower(),
            date.today(),
            n,
        )
    if not row:
        raise RuntimeError("Failed to update nekoimg_usage")
    return int(row["count"])


# ── Prompt helpers ───────────────────────────────────────────────────────


def _sanitize_username(username: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", username).lower()[:24]


def save_image_local(image_bytes: bytes, username: str) -> tuple[str, str]:
    user_clean = _sanitize_username(username)
    utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"neko_{user_clean}_{utc}.png"

    user_dir = settings.images_dir / user_clean
    user_dir.mkdir(parents=True, exist_ok=True)
    path = user_dir / filename
    path.write_bytes(image_bytes)
    return str(path), filename


def parse_cmd_parameter(param: str) -> tuple[str, str]:
    """Extract (preset, prompt) from "--style=x ...", "x: ..." or "x ..." forms."""
    if not param:
        return "default", ""

    s = param.strip()
    m = re.match(r"^\s*--style=(\w+)\s+(.*)$", s, flags=re.IGNORECASE)
    if m:
        preset = m.group(1).lower()
        return (preset if preset in PRESETS else "default"), m.group(2).strip()

    m2 = re.match(r"^\s*(\w+)\s*:\s*(.*)$", s, flags=re.IGNORECASE)
    if m2:
        p = m2.group(1).lower()
        return (p if p in PRESETS else "default"), m2.group(2).strip()

    first, *rest_parts = s.split(None, 1)
    if first.lower() in PRESETS:
        return first.lower(), (rest_parts[0].strip() if rest_parts else "")

    return "default", s


def compose_final_prompt(user_prompt: str, preset: str = "default") -> str:
    preset = preset if preset in PRESETS else "default"
    parts = []
    if PERSISTENT_PROMPT.strip():
        parts.append(PERSISTENT_PROMPT.strip())
    preset_prompt = PRESETS[preset].get("prompt_add", "").strip()
    if preset_prompt:
        parts.append(preset_prompt)
    if user_prompt and user_prompt.strip():
        parts.append(user_prompt.strip())
    if NEGATIVE_PROMPT.strip():
        parts.append(f"-- Negative prompt: {NEGATIVE_PROMPT.strip()}")
    return " ".join(parts)


def _apply_person_refs(final_prompt: str) -> tuple[str, list | None]:
    """Detect person tokens, swap them for a neutral phrase and load their refs."""
    ref_imgs = None
    for person in PERSON_REFS:
        token = person["token"]
        if re.search(rf"\b{re.escape(token)}\b", final_prompt, flags=re.IGNORECASE):
            final_prompt = re.sub(
                rf"\b{re.escape(token)}\b", "the reference person", final_prompt, flags=re.IGNORECASE
            )
            ref_imgs = load_reference_images(person["folder"], person["max_images"])
            if not ref_imgs:
                logging.warning(
                    "Person token '%s' detected but no reference images found in %s",
                    token,
                    person["folder"],
                )
            else:
                logging.info(
                    "Person token '%s' detected: attaching %d reference images from %s",
                    token,
                    len(ref_imgs),
                    person["folder"],
                )
    return final_prompt, ref_imgs


# ── Commands ─────────────────────────────────────────────────────────────


async def rip_nekoimg(cmd_event: ChatCommand):
    await cmd_event.chat.send_message(
        cmd_event.room,
        "Nekoimg credits reached it's end o7 ping @Mistyсklol if you want creations dm'd through discord",
    )


@ban_wrapper
async def cmd_nekoimg(cmd: ChatCommand):
    sender = cmd.user.name.lower()

    if not await is_user_role(sender, "is_god"):
        await cmd.chat.send_message(cmd.room, "You thought LIMAO")
        return

    raw_param = (cmd.parameter or "").strip()
    preset_name, user_prompt = parse_cmd_parameter(raw_param)

    # Subscriber-only check (god/broadcaster bypass)
    try:
        room_name = (getattr(cmd.room, "name", "") or "").lower()
        is_broadcaster = sender == room_name
        is_subscriber = bool(getattr(cmd.user, "subscriber", False))
        if not (is_broadcaster or is_subscriber):
            await cmd.chat.send_message(
                cmd.room.name, "This command is for subscribers only. Subscribe to use this command moon2M 👍"
            )
            return
    except Exception:
        logging.exception("subscriber check failed; denying command for safety")
        return

    if not user_prompt:
        await cmd.chat.send_message(
            cmd.room.name,
            "Usage: !nekoimg --style=<preset> <prompt>  // presets available: photo, anime, realistic, "
            "landscape, futuristic, cyberpunk, synthwave, vaporwave, lsd , portrait, watercolor, noir",
        )
        return

    try:
        if is_message_banned(user_prompt):
            await cmd.chat.send_message(cmd.room.name, "Prompt rejected by filter.")
            return
    except Exception:
        logging.exception("chat_filter check failed; continuing")

    is_god = False
    try:
        is_god = await is_user_role(sender, "is_god")
    except Exception:
        logging.exception("is_user_role check failed; treating as non-god")

    if not is_god:
        try:
            used_today = await get_user_count_today(sender)
        except Exception:
            logging.exception("Failed to read user quota from DB; denying to be safe")
            await cmd.chat.send_message(cmd.room.name, "Unable to verify quota.")
            return
        if used_today >= USER_DAILY_LIMIT:
            return

    await cmd.chat.send_message(
        cmd.room.name, f"{cmd.user.name}: generating image (style={preset_name})… please wait Waiting"
    )

    try:
        final_prompt = compose_final_prompt(user_prompt, preset=preset_name)
        final_prompt, ref_imgs = _apply_person_refs(final_prompt)

        image_bytes = await generate_image(final_prompt, ref_images=ref_imgs)
        if not image_bytes or len(image_bytes) < 50:
            raise RuntimeError("Empty image payload from generator")

        try:
            await increment_user_count(sender, 1)
        except Exception:
            logging.exception("Failed to increment user count after generation")
        used_after = await get_user_count_today(sender)

        local_path, filename = save_image_local(image_bytes, sender)
        logging.info("!nekoimg generated | user=%s filename=%s saved_local=%s", sender, filename, local_path)

        try:
            asyncio.create_task(upload_image_to_s3_async(local_path))
        except Exception:
            logging.exception("failed to schedule s3 upload task for %s", local_path)

        stats = await incr_stats(1)
        total_count = int(stats.get("count", 0))
        spent_usd = total_count * settings.cost_per_image_usd
        spent_brl = spent_usd * settings.usd_to_brl

        public_url = await upload_bytes_with_fallback(image_bytes, filename)
        await cmd.chat.send_message(cmd.room.name, f"Here you go {cmd.user.name}: {public_url}")

        truncated_prompt = (final_prompt[:200] + "...") if len(final_prompt) > 200 else final_prompt
        logging.info(
            "!nekoimg success | user=%s filename=%s url=%s used_today=%d total_images=%d spent_usd=%.6f spent_brl=%.2f prompt=%s",
            sender, filename, public_url, used_after, total_count, spent_usd, spent_brl, truncated_prompt,
        )

    except Exception as exc:
        logging.exception(f"!nekoimg failed -  {str(exc)[:240]}")
        await cmd.chat.send_message(cmd.room.name, f"Image generation/upload failed {cmd.user.name} SHRUG")
