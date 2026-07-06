"""asyncpg connection pooling, one pool per event loop.

Each event loop gets its own pool to avoid loop-attachment issues when the
bot library or background threads run coroutines on different loops.

All public helpers retry on transient connection errors through a single
generic wrapper (`_with_retries`).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, Awaitable, Callable

import asyncpg

from neko.config import settings

_pools: dict[int, asyncpg.Pool] = {}
_pool_locks: dict[int, asyncio.Lock] = {}
_closing: set[int] = set()

POOL_MIN_SIZE = 3
POOL_MAX_SIZE = 15
COMMAND_TIMEOUT = 60


async def get_db_pool() -> asyncpg.Pool:
    """Get or create the pool bound to the current event loop."""
    loop_id = id(asyncio.get_running_loop())

    pool = _pools.get(loop_id)
    if pool is not None and not getattr(pool, "_closed", False):
        return pool
    if pool is not None:
        await close_pool_for_loop(loop_id)

    lock = _pool_locks.setdefault(loop_id, asyncio.Lock())
    async with lock:
        pool = _pools.get(loop_id)
        if pool is not None:
            if not getattr(pool, "_closed", False):
                return pool
            await close_pool_for_loop(loop_id)

        db = settings.db
        try:
            if db["dsn"]:
                pool = await asyncpg.create_pool(
                    dsn=db["dsn"],
                    min_size=POOL_MIN_SIZE,
                    max_size=POOL_MAX_SIZE,
                    command_timeout=COMMAND_TIMEOUT,
                )
            else:
                missing = [k for k in ("user", "password", "database") if not db[k]]
                if missing:
                    raise RuntimeError(
                        f"Database configuration incomplete. Missing: {', '.join(missing)}. "
                        "Provide DATABASE_URL or DB_USER/DB_PASSWORD/DB_NAME in .env"
                    )
                pool = await asyncpg.create_pool(
                    user=db["user"],
                    password=db["password"],
                    database=db["database"],
                    host=db["host"],
                    port=db["port"],
                    min_size=POOL_MIN_SIZE,
                    max_size=POOL_MAX_SIZE,
                    command_timeout=COMMAND_TIMEOUT,
                )
        except Exception:
            logging.exception("Failed to create DB pool for loop %s", loop_id)
            raise

        logging.info("Created DB pool for loop %s", loop_id)
        _pools[loop_id] = pool
        return pool


async def close_pool_for_loop(loop_id: int) -> None:
    if loop_id in _closing or loop_id not in _pools:
        return
    _closing.add(loop_id)
    try:
        pool = _pools.pop(loop_id, None)
        if pool:
            try:
                await pool.close()
            except Exception:
                logging.exception("Exception while closing DB pool for loop %s", loop_id)
    finally:
        _closing.discard(loop_id)
        _pool_locks.pop(loop_id, None)


async def close_all_pools() -> None:
    for loop_id in list(_pools.keys()):
        try:
            await close_pool_for_loop(loop_id)
        except Exception:
            logging.exception("Error closing pool for loop %s", loop_id)


def _is_transient(exc: Exception) -> bool:
    return "another operation is in progress" in str(exc).lower()


async def _reset_current_pool() -> None:
    try:
        await close_pool_for_loop(id(asyncio.get_running_loop()))
    except Exception:
        logging.exception("Error while resetting DB pool after connection error")


async def _with_retries(op: Callable[[asyncpg.Pool], Awaitable[Any]], name: str, attempts: int) -> Any:
    """Run `op(pool)`, retrying on transient asyncpg connection errors.

    Transient "another operation is in progress" errors get a short backoff;
    anything else connection-shaped resets the current loop's pool first.
    """
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            pool = await get_db_pool()
            return await op(pool)
        except asyncpg.exceptions.InterfaceError as exc:
            last_exc = exc
            if _is_transient(exc):
                logging.warning("Transient InterfaceError in %s (attempt %d/%d): %s", name, attempt, attempts, exc)
                await asyncio.sleep(0.02 * attempt)
            else:
                logging.warning("InterfaceError in %s; resetting pool (attempt %d/%d): %s", name, attempt, attempts, exc)
                await _reset_current_pool()
                await asyncio.sleep(0.05 * attempt)
        except asyncpg.exceptions.ConnectionDoesNotExistError as exc:
            last_exc = exc
            logging.warning("ConnectionDoesNotExistError in %s (attempt %d/%d): %s", name, attempt, attempts, exc)
            await _reset_current_pool()
            await asyncio.sleep(0.05 * attempt)
        except Exception:
            logging.exception("Unexpected exception in %s", name)
            raise
    raise last_exc if last_exc is not None else RuntimeError(f"{name} failed after retries")


async def db_fetch(query: str, *args: Any, attempts: int = 4) -> list[asyncpg.Record]:
    return await _with_retries(lambda pool: pool.fetch(query, *args), "db_fetch", attempts)


async def db_fetchrow(query: str, *args: Any, attempts: int = 4) -> asyncpg.Record | None:
    return await _with_retries(lambda pool: pool.fetchrow(query, *args), "db_fetchrow", attempts)


async def db_execute(query: str, *args: Any, attempts: int = 4) -> str:
    return await _with_retries(lambda pool: pool.execute(query, *args), "db_execute", attempts)


@asynccontextmanager
async def acquire_conn():
    """Acquire a connection from the current loop's pool, with retries.

    Use for multi-statement transactions; single statements should prefer
    db_fetch/db_fetchrow/db_execute.
    """
    last_exc: Exception | None = None
    for attempt in range(1, 4):
        try:
            pool = await get_db_pool()
            async with pool.acquire(timeout=10) as conn:
                yield conn
                return
        except asyncpg.exceptions.InterfaceError as exc:
            last_exc = exc
            logging.warning("InterfaceError acquiring connection (attempt %d/3): %s", attempt, exc)
            if not _is_transient(exc):
                await _reset_current_pool()
            await asyncio.sleep(0.05 * attempt)
        except asyncpg.exceptions.ConnectionDoesNotExistError as exc:
            last_exc = exc
            logging.warning("ConnectionDoesNotExistError acquiring connection (attempt %d/3): %s", attempt, exc)
            await _reset_current_pool()
            await asyncio.sleep(0.05 * attempt)
    raise last_exc if last_exc is not None else RuntimeError("Failed to acquire DB connection after retries")
