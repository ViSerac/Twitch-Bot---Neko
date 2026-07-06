"""Emotemon world state and persistence.

Holds the in-memory game world (players, fight history, boss state) and
saves/loads it to JSON with atomic writes, rotating backups and S3 upload.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from neko.config import settings
from neko.commands.emotemon.models import DateTimeEncoder, Player

GAME_PATH = settings.game_path
BACKUP_DIR = settings.backup_dir
USERS_FILE = str(GAME_PATH / "users.json")
HISTORY_FILE = str(GAME_PATH / "fight_history.json")
BOSSES_FILE = str(GAME_PATH / "bosses.json")

BACKUPS_KEPT = 100

# ── World state ──────────────────────────────────────────────────────────

players: Dict[str, Player] = {}
fight_history: List[dict] = []
boss_remaining: Dict[str, float] = {}
boss_stats: Dict[str, dict] = {}
last_killed_special: set = set()


def ensure_dir() -> None:
    os.makedirs(GAME_PATH, exist_ok=True)
    os.makedirs(BACKUP_DIR, exist_ok=True)


def load_data() -> None:
    ensure_dir()
    global players, fight_history, boss_remaining, boss_stats, last_killed_special

    if os.path.isfile(USERS_FILE):
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                users_data = json.load(f)
            players = {p.username: p for u in users_data for p in [Player.from_dict(u)] if p.username}
        except Exception as e:
            logging.error(f"Error reading {USERS_FILE}: {e}")
            players = {}
    else:
        players = {}

    if os.path.isfile(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                fight_history = json.load(f)
        except Exception as e:
            logging.error(f"Error reading {HISTORY_FILE}: {e}")
            fight_history = []
    else:
        fight_history = []

    if os.path.isfile(BOSSES_FILE):
        try:
            with open(BOSSES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            boss_remaining = data.get("remaining", {})
            boss_stats = data.get("stats", {})
            last_killed_special = set(data.get("special_tracker", []))
        except Exception as e:
            logging.error(f"Error reading {BOSSES_FILE}: {e}")
            boss_remaining, boss_stats, last_killed_special = {}, {}, set()
    else:
        boss_remaining, boss_stats, last_killed_special = {}, {}, set()


def _atomic_write(target_path: str, data_text: str) -> bool:
    """Write atomically: tmp file in the same dir + os.replace."""
    target = Path(target_path)
    td = target.parent
    td.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", delete=False, dir=str(td), prefix=target.name + ".tmp."
        ) as f:
            tmp = f.name
            f.write(data_text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(target))
        try:
            os.chmod(str(target), 0o644)
        except Exception:
            logging.debug("chmod failed for %s", str(target))
        return True
    except Exception:
        logging.exception("Atomic write failed for %s", target_path)
        try:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


def _create_backups() -> None:
    """Backup existing save files (main + daily + weekly, main rotated)."""
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    today = datetime.now().strftime("%Y%m%d")
    week = datetime.now().strftime("%G-W%V")

    daily_dir = BACKUP_DIR / "daily"
    weekly_dir = BACKUP_DIR / "weekly"
    daily_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir.mkdir(parents=True, exist_ok=True)

    for path in [USERS_FILE, HISTORY_FILE, BOSSES_FILE]:
        try:
            if not os.path.isfile(path):
                continue
            base = os.path.basename(path)
            shutil.copy2(path, BACKUP_DIR / f"{base}.{timestamp}.bak")

            daily_file = daily_dir / f"{base}.{today}.bak"
            if not daily_file.exists():
                shutil.copy2(path, daily_file)

            weekly_file = weekly_dir / f"{base}.{week}.bak"
            if not weekly_file.exists():
                shutil.copy2(path, weekly_file)

            # rotate main backups (keep the newest BACKUPS_KEPT)
            backups = sorted(
                (f for f in os.listdir(BACKUP_DIR) if f.startswith(base)),
                key=lambda f: os.path.getctime(os.path.join(BACKUP_DIR, f)),
            )
            for old in backups[:-BACKUPS_KEPT]:
                try:
                    os.remove(os.path.join(BACKUP_DIR, old))
                except Exception:
                    pass
        except Exception:
            logging.exception("Failed to create backup for %s", path)


def _schedule_s3_upload(local_path: str) -> None:
    """Fire-and-forget S3 upload of a save file (skipped when no loop runs)."""
    from neko.integrations.s3 import upload_game_backup_async

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logging.debug("No running loop; skipping S3 upload for %s", local_path)
        return
    loop.create_task(upload_game_backup_async(local_path))


def save_data() -> None:
    """Atomically save users/fight_history/bosses, back up and upload to S3."""
    ensure_dir()
    _create_backups()

    try:
        users_text = json.dumps(
            [p.to_dict() for p in players.values()], indent=2, ensure_ascii=False, cls=DateTimeEncoder
        )
    except Exception:
        logging.exception("Failed to dump players -> users.json")
        users_text = "[]"

    try:
        history_text = json.dumps(fight_history, indent=2, ensure_ascii=False, cls=DateTimeEncoder)
    except Exception:
        logging.exception("Failed to dump fight_history -> history.json")
        history_text = "[]"

    try:
        bosses_text = json.dumps(
            {
                "remaining": boss_remaining,
                "stats": boss_stats,
                "special_tracker": list(last_killed_special),
            },
            indent=2,
            ensure_ascii=False,
            cls=DateTimeEncoder,
        )
    except Exception:
        logging.exception("Failed to dump bosses -> bosses.json")
        bosses_text = "{}"

    for path, text in ((USERS_FILE, users_text), (HISTORY_FILE, history_text), (BOSSES_FILE, bosses_text)):
        if _atomic_write(path, text):
            try:
                _schedule_s3_upload(path)
            except Exception:
                logging.exception("Failed to schedule S3 upload for %s", path)
        else:
            logging.error("Local save failed, skipping S3 upload: %s", path)


def get_or_create_player(username: str) -> Player:
    username = username.lower()
    if username not in players:
        players[username] = Player(username)
    return players[username]
