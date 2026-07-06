"""Small persistence helpers: AI response memory, roll counters, message stats."""

from __future__ import annotations

import logging

from neko.db.pool import acquire_conn, get_db_pool

RESPONSE_MEMORY_KEEP = 40


async def load_response_memory() -> list[str]:
    """Most recent AI responses (newest first, up to 5)."""
    try:
        rows = None
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT response FROM response_memory ORDER BY id DESC LIMIT 5"
            )
        return [row["response"] for row in rows]
    except Exception as e:
        logging.error(f"Memory load error: {e}")
        return []


async def update_response_memory(new_response: str) -> None:
    """Append a response, keeping only the newest RESPONSE_MEMORY_KEEP rows."""
    pool = await get_db_pool()
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "INSERT INTO response_memory (response) VALUES ($1)", new_response
            )
            await connection.execute(
                "DELETE FROM response_memory WHERE id NOT IN "
                f"(SELECT id FROM response_memory ORDER BY id DESC LIMIT {RESPONSE_MEMORY_KEEP})"
            )


# ── Roll counters (ErrantDoge 999 easter egg) ────────────────────────────


async def load_roll_count() -> int:
    async with acquire_conn() as conn:
        return await conn.fetchval("SELECT count FROM roll_counts WHERE type = 'attempt'") or 0


async def save_roll_count(count: int) -> None:
    async with acquire_conn() as conn:
        await conn.execute(
            "INSERT INTO roll_counts (type, count) VALUES ('attempt', $1) "
            "ON CONFLICT (type) DO UPDATE SET count = $1",
            count,
        )


async def load_roll_success_count() -> int:
    async with acquire_conn() as conn:
        return await conn.fetchval("SELECT count FROM roll_counts WHERE type = 'success'") or 0


async def save_roll_success_count(count: int) -> None:
    async with acquire_conn() as conn:
        await conn.execute(
            "INSERT INTO roll_counts (type, count) VALUES ('success', $1) "
            "ON CONFLICT (type) DO UPDATE SET count = $1",
            count,
        )


# ── user_messages aggregates ─────────────────────────────────────────────


async def load_user_data(username: str) -> dict:
    """Cached aggregate message counts for a user (zeros when unknown)."""
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM user_messages WHERE username = $1", username.lower()
            )
        if not row:
            return {"total_onliner": 0, "total_offliner": 0, "total_messages": 0}
        return {
            "total_onliner": row["total_onliner"],
            "total_offliner": row["total_offliner"],
            "total_messages": row["total_messages"],
        }
    except Exception as e:
        logging.error(f"User data load failed: {e}")
        return {"total_onliner": 0, "total_offliner": 0, "total_messages": 0}
