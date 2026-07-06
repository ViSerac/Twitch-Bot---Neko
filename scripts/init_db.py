"""Create every table the bot expects. Run once: python scripts/init_db.py

Reads the connection from DATABASE_URL / DB_* (same .env as the bot).
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncpg  # noqa: E402

from neko.config import settings  # noqa: E402

SCHEMA_SQL = """
-- Users and roles
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    is_god BOOLEAN DEFAULT FALSE,
    is_admin BOOLEAN DEFAULT FALSE,
    is_banned BOOLEAN DEFAULT FALSE,
    is_gigauser BOOLEAN DEFAULT FALSE,
    status_points INTEGER DEFAULT 0,
    potion_points INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Command cooldowns (global row uses username = 'global')
CREATE TABLE IF NOT EXISTS cooldowns (
    id SERIAL PRIMARY KEY,
    username TEXT,
    command TEXT,
    last_used TIMESTAMPTZ,
    UNIQUE(username, command)
);

-- Per-channel disabled commands (!turnon / !turnoff)
CREATE TABLE IF NOT EXISTS disabled_commands (
    id SERIAL PRIMARY KEY,
    command TEXT,
    channel TEXT,
    UNIQUE(command, channel)
);

-- Interaction counter (AI mentions)
CREATE TABLE IF NOT EXISTS interactions (
    username TEXT PRIMARY KEY,
    count INTEGER DEFAULT 0
);

-- Riddle reward currency
CREATE TABLE IF NOT EXISTS neko_kisses (
    username TEXT PRIMARY KEY,
    score INTEGER DEFAULT 0
);

-- !nekoimg daily quota
CREATE TABLE IF NOT EXISTS nekoimg_usage (
    username TEXT,
    day DATE NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (username, day)
);

-- AI response short-term memory
CREATE TABLE IF NOT EXISTS response_memory (
    id SERIAL PRIMARY KEY,
    response TEXT
);

-- ErrantDoge 999-roll counters
CREATE TABLE IF NOT EXISTS roll_counts (
    type TEXT PRIMARY KEY,
    count INTEGER DEFAULT 0
);

-- !summon daily quota
CREATE TABLE IF NOT EXISTS summon_counts (
    username TEXT PRIMARY KEY,
    day DATE NOT NULL,
    count INTEGER NOT NULL
);

-- Chat-log aggregates (moonmoon.chat API mirror)
CREATE TABLE IF NOT EXISTS user_messages (
    username TEXT PRIMARY KEY,
    total_onliner INTEGER DEFAULT 0,
    total_offliner INTEGER DEFAULT 0,
    total_messages INTEGER DEFAULT 0,
    last_processed_id BIGINT DEFAULT 0
);

-- Gambling economy
CREATE TABLE IF NOT EXISTS gamble_stats (
    username TEXT PRIMARY KEY,
    points BIGINT DEFAULT 0,
    wins INTEGER DEFAULT 0,
    losses INTEGER DEFAULT 0,
    streak INTEGER DEFAULT 0
);

-- !remind storage
CREATE TABLE IF NOT EXISTS chat_reminders (
    id BIGSERIAL PRIMARY KEY,
    channel TEXT NOT NULL,
    target_username TEXT NOT NULL,
    author_username TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delivered_at TIMESTAMPTZ,
    delivered_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_chat_reminders_pending
ON chat_reminders (channel, target_username, created_at)
WHERE delivered_at IS NULL;
"""


async def main():
    db = settings.db
    print("Connecting to database...")
    if db["dsn"]:
        conn = await asyncpg.connect(dsn=db["dsn"])
    else:
        missing = [k for k in ("user", "password", "database") if not db[k]]
        if missing:
            print(f"ERROR: incomplete DB config, missing: {', '.join(missing)}.")
            print("Set DATABASE_URL or DB_USER/DB_PASSWORD/DB_NAME in .env")
            return
        conn = await asyncpg.connect(
            user=db["user"], password=db["password"], database=db["database"],
            host=db["host"], port=db["port"],
        )
    try:
        print("Creating schema (IF NOT EXISTS)...")
        await conn.execute(SCHEMA_SQL)
        print("Schema created/confirmed successfully.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
