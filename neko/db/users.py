"""User roles, bans, interaction tracking and neko_kisses persistence."""

from __future__ import annotations

import logging

from neko.db.pool import acquire_conn, db_execute, db_fetch, db_fetchrow

# Only these columns may be used as role flags — guards the interpolated
# column name in the queries below.
VALID_ROLES = {"is_god", "is_admin", "is_banned", "is_gigauser"}


def _validate_role(role: str) -> str:
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role column: {role!r}")
    return role


async def is_user_role(username: str, role: str) -> bool:
    role = _validate_role(role)
    result = await db_fetchrow(
        f"SELECT {role} FROM users WHERE username = $1", username.lower()
    )
    return bool(result[role]) if result else False


async def modify_user_role(username: str, role: str, value: bool) -> None:
    role = _validate_role(role)
    await db_execute(
        f"INSERT INTO users (username, {role}) VALUES ($1, $2) "
        f"ON CONFLICT (username) DO UPDATE SET {role} = $2",
        username.lower(),
        value,
    )


async def get_banned_users() -> set[str]:
    try:
        rows = await db_fetch("SELECT username FROM users WHERE is_banned = TRUE")
        return {r["username"].lower() for r in rows if r.get("username")}
    except Exception as exc:
        logging.warning("Failed to fetch banned users: %s", exc)
        return set()


async def is_user_banned(username: str) -> bool:
    return username.lower() in await get_banned_users()


# ── Interaction tracking ─────────────────────────────────────────────────

# In-memory cache, populated at startup and updated alongside the DB
interaction_count: dict[str, int] = {}


async def populate_interaction_cache() -> None:
    global interaction_count
    try:
        rows = await db_fetch("SELECT username, count FROM interactions")
        interaction_count = {
            row["username"]: row["count"] for row in rows if row.get("username") is not None
        }
        logging.info("Loaded interaction cache (%d users).", len(interaction_count))
    except Exception:
        logging.exception("Failed to populate interaction cache")


async def track_interaction(username: str) -> None:
    username = username.lower()
    try:
        await db_execute(
            "INSERT INTO interactions (username, count) VALUES ($1, 1) "
            "ON CONFLICT (username) DO UPDATE SET count = interactions.count + 1",
            username,
        )
        interaction_count[username] = interaction_count.get(username, 0) + 1
    except Exception as e:
        logging.error(f"Interaction tracking error: {e}")


# ── neko_kisses (riddle reward currency) ─────────────────────────────────


async def increment_neko_kisses(username: str) -> None:
    async with acquire_conn() as conn:
        await conn.execute(
            "INSERT INTO users (username) VALUES ($1) ON CONFLICT (username) DO NOTHING",
            username.lower(),
        )
        await conn.execute(
            "INSERT INTO neko_kisses (username, score) VALUES ($1, 1) "
            "ON CONFLICT (username) DO UPDATE SET score = neko_kisses.score + 1",
            username.lower(),
        )


async def get_neko_kisses(username: str) -> int:
    async with acquire_conn() as conn:
        return (
            await conn.fetchval(
                "SELECT score FROM neko_kisses WHERE username = $1", username.lower()
            )
            or 0
        )
