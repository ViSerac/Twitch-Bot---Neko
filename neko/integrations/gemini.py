"""Google Gemini image generation plus image-host upload helpers."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import os
import re

import aiohttp
from google import genai
from google.genai import types

from neko.config import settings

IMAGE_MODEL = "gemini-2.5-flash-image"

_IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def _list_image_files_in_folder(folder: str) -> list[str]:
    if not folder or not os.path.isdir(folder):
        return []
    names = [
        os.path.join(folder, entry)
        for entry in os.listdir(folder)
        if entry.lower().endswith(_IMG_EXTS)
    ]
    names.sort()  # deterministic: always the same first N
    return names


def load_reference_images(folder: str, max_images: int = 8) -> list:
    """Read up to max_images from folder as google.genai Part objects."""
    out = []
    for fp in _list_image_files_in_folder(folder)[:max_images]:
        try:
            with open(fp, "rb") as f:
                b = f.read()
            if not b:
                logging.warning("Empty file skipped: %s", fp)
                continue

            mime_type, _ = mimetypes.guess_type(fp)
            if not mime_type:
                if b[:3] == b"\xff\xd8\xff":
                    mime_type = "image/jpeg"
                else:
                    mime_type = "image/png"

            out.append(types.Part.from_bytes(data=b, mime_type=mime_type))
        except Exception:
            logging.exception("Failed to read/convert reference image %s", fp)
    return out


def _generate_image_sync(prompt: str, ref_images: list | None = None, model: str = IMAGE_MODEL) -> bytes:
    """Blocking GenAI call. Returns raw image bytes."""
    api_key = os.environ.get("GOOGLE_API_KEY") or settings.gemini_api_key
    if not api_key:
        raise RuntimeError("Missing API key: set GOOGLE_API_KEY or GEMINI_API_KEY")

    client = genai.Client(api_key=api_key)
    contents: list = [prompt]
    if ref_images:
        contents.extend(ref_images)
    response = client.models.generate_content(model=model, contents=contents)

    try:
        cand = response.candidates[0]
    except Exception:
        raise RuntimeError("No candidate returned from model")

    for part in getattr(cand.content, "parts", []):
        inline = getattr(part, "inline_data", None)
        if inline and getattr(inline, "data", None):
            return inline.data

    # fallback: some responses embed base64 in text parts
    for part in getattr(cand.content, "parts", []):
        text = getattr(part, "text", None) or ""
        m = re.search(r"data:image\/(png|jpeg);base64,([A-Za-z0-9+/=\n]+)", text)
        if m:
            import base64

            return base64.b64decode(m.group(2))

    raise RuntimeError("No image bytes found in model response")


async def generate_image(final_prompt: str, ref_images: list | None = None, model: str = IMAGE_MODEL) -> bytes:
    """Async wrapper around the blocking generator."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _generate_image_sync, final_prompt, ref_images, model)


# ── Public image hosting ─────────────────────────────────────────────────


async def _try_upload_uguu(image_bytes: bytes, filename: str, timeout: int = 60) -> str:
    url = "https://uguu.se/upload.php"
    async with aiohttp.ClientSession() as sess:
        form = aiohttp.FormData()
        form.add_field("files[]", image_bytes, filename=filename, content_type="image/png")
        async with sess.post(url, data=form, timeout=timeout) as r:
            js = await r.json()
            if "files" in js and js["files"]:
                return js["files"][0]["url"]
            raise RuntimeError(f"uguu.se failed {r.status}: {js}")


async def upload_bytes_with_fallback(image_bytes: bytes, filename: str) -> str:
    try:
        return await _try_upload_uguu(image_bytes, filename)
    except Exception as e2:
        logging.warning("Upload via uguu.se failed: %s", e2)
        raise RuntimeError(f"All uploads failed: {e2}")
