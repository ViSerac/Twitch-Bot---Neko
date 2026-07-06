"""Sync gamble stats to the external Render-hosted dashboard database.

Optional: requires RENDER_DATABASE_URL; failures never affect the bot.
"""

from __future__ import annotations

import logging
import os

import asyncpg

_render_pool: asyncpg.Pool | None = None


async def _get_render_pool() -> asyncpg.Pool:
    """Lazily create the connection pool to the Render database."""
    global _render_pool
    if _render_pool is not None:
        return _render_pool

    database_url = os.getenv("RENDER_DATABASE_URL")
    if not database_url:
        raise RuntimeError("RENDER_DATABASE_URL is not set")

    _render_pool = await asyncpg.create_pool(
        dsn=database_url,
        ssl="require",
        min_size=1,
        max_size=5,
    )
    logging.info("Render DB pool initialized")
    return _render_pool


async def sync_gamble_to_render(username: str, wins: int, losses: int, points: int) -> None:
    """Upsert a user's gamble stats into Render's gamble_stats table.

    Must NEVER crash the bot — all failures are swallowed and logged.
    """
    try:
        pool = await _get_render_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO gamble_stats (username, wins, losses, points)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (username)
                DO UPDATE SET
                    wins = EXCLUDED.wins,
                    losses = EXCLUDED.losses,
                    points = EXCLUDED.points
                """,
                username.strip(),
                int(wins),
                int(losses),
                int(points),
            )
    except Exception:
        logging.exception("Failed to sync gamble stats to Render for user=%r", username)
