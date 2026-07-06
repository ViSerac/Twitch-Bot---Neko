"""AWS S3 uploads (images and game-data backups), offloaded to a thread."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from neko.config import settings

S3_IMAGES_PREFIX = "twitchbot/neko-images/"
S3_GAME_PREFIX = "twitchbot/emote-game/"

_s3_client = None


def get_s3_client():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3", region_name=settings.aws_region)
    return _s3_client


def _upload_file_blocking(local_path: str, bucket: str, key: str) -> None:
    s3 = get_s3_client()
    content_type, _ = mimetypes.guess_type(local_path)
    extra_args = {"ContentType": content_type} if content_type else {}
    s3.upload_file(local_path, bucket, key, ExtraArgs=extra_args)


async def upload_file_async(local_path: str, prefix: str, bucket: str | None = None) -> dict | None:
    """Upload local_path -> s3://bucket/prefix/<filename> without blocking the loop.

    Returns {"bucket", "key"} on success, None on failure (never raises —
    an S3 outage must not break bot flows).
    """
    bucket = bucket or settings.s3_bucket
    p = Path(local_path)
    key = prefix.rstrip("/") + "/" + p.name
    loop = asyncio.get_running_loop()
    try:
        await loop.run_in_executor(None, _upload_file_blocking, str(p), bucket, key)
        return {"bucket": bucket, "key": key}
    except ClientError:
        logging.exception("S3 upload failed for %s", local_path)
        return None


async def upload_image_to_s3_async(local_path: str) -> dict | None:
    return await upload_file_async(local_path, S3_IMAGES_PREFIX)


async def upload_game_backup_async(local_path: str) -> dict | None:
    return await upload_file_async(local_path, S3_GAME_PREFIX)
