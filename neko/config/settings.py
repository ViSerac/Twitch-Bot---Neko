"""Application settings, loaded from environment variables / .env.

Every credential lives in the environment — nothing secret is hardcoded.
Copy .env.example to .env and fill it in.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

# Repo root (two levels up from this file: neko/config/settings.py)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _load_dotenv() -> None:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(dotenv_path=str(env_path))
    except ImportError:
        # Lightweight fallback parse
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _env_list(key: str, default: str) -> list[str]:
    return [item.strip() for item in _env(key, default).split(",") if item.strip()]


def _db_config_from_env() -> dict:
    """Build asyncpg connection kwargs from DATABASE_URL or DB_* vars."""
    database_url = _env("DATABASE_URL")
    if database_url:
        parsed = urlparse(database_url)
        return {
            "dsn": database_url,
            "user": unquote(parsed.username) if parsed.username else None,
            "password": unquote(parsed.password) if parsed.password else None,
            "database": parsed.path.lstrip("/") or None,
            "host": parsed.hostname,
            "port": str(parsed.port) if parsed.port else "5432",
        }
    return {
        "dsn": None,
        "user": _env("DB_USER") or None,
        "password": _env("DB_PASSWORD") or None,
        "database": _env("DB_NAME") or None,
        "host": _env("DB_HOST", "localhost"),
        "port": _env("DB_PORT", "5432"),
    }


@dataclass(frozen=True)
class Settings:
    # Twitch
    client_id: str = _env("CLIENT_ID")
    client_secret: str = _env("CLIENT_SECRET")
    channels: list[str] = field(default_factory=lambda: _env_list("CHANNELS", "mistycklol,MOONMOON"))
    bot_nick: str = _env("BOT_NICK", "nekomancermeow")

    # Database
    db: dict = field(default_factory=_db_config_from_env)

    # External APIs
    weather_api_key: str = _env("WEATHER_API_KEY")
    gemini_api_key: str = _env("GEMINI_API_KEY")
    ollama_base_url: str = _env("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = _env("OLLAMA_MODEL", "qwen3:8b")

    # AWS
    aws_region: str = _env("AWS_REGION", "us-east-2")
    s3_bucket: str = _env("S3_BUCKET", "nekobot-bucket")

    # OAuth callback server
    oauth_host: str = _env("OAUTH_HOST", "localhost")
    oauth_port: int = int(_env("OAUTH_PORT", "17563"))

    # Paths — all runtime data lives under base_path (gitignored by default)
    base_path: Path = field(
        default_factory=lambda: Path(_env("NEKO_BASE_PATH") or PROJECT_ROOT / "data" / "runtime")
    )

    # nekoimg cost tracking
    cost_per_image_usd: float = float(_env("COST_PER_IMAGE_USD", "0.039"))
    usd_to_brl: float = float(_env("USD_TO_BRL", "5.5"))

    # Chat behaviour
    message_cooldown_seconds: float = 1.3
    max_message_length: int = 400

    @property
    def refresh_token_file(self) -> Path:
        return self.base_path / _env("TWITCH_REFRESH_FILE", "twitch_refresh.json")

    @property
    def game_path(self) -> Path:
        """Emotemon save data (users.json, bosses.json, fight_history.json)."""
        return self.base_path / "emote-game"

    @property
    def backup_dir(self) -> Path:
        return self.base_path / "backups"

    @property
    def images_dir(self) -> Path:
        return self.base_path / "neko-images"

    @property
    def chatters_messages_path(self) -> Path:
        """Per-user cached chat logs from the moonmoon.chat API."""
        return self.base_path / "chatters-messages"

    @property
    def refs_dir(self) -> Path:
        """Reference images for !nekoimg person tokens (moonmoon, loona, ...)."""
        return self.base_path / "refs"

    def ensure_dirs(self) -> None:
        for path in (
            self.base_path,
            self.game_path,
            self.backup_dir,
            self.images_dir,
            self.chatters_messages_path,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
