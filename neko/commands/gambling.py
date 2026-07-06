"""Gamble/roulette: pooled 20s betting rounds with rare multipliers and streaks.

Points are stored in the gamble_stats table; users passively earn points by
chatting. Results sync to the external Render dashboard.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Tuple

from twitchAPI.chat import Chat, ChatCommand

from neko.core.chat_filter import ban_wrapper
from neko.core.cooldowns import check_cooldown
from neko.db.pool import acquire_conn
from neko.db.users import is_user_role
from neko.integrations.render_sync import sync_gamble_to_render

GAMBLE_LOCK = asyncio.Lock()
# channel_lower -> {ends_at, entries: {username_lower: {bet_raw, amount, display_name}}, round_multiplier, resolving}
active_gambles: Dict[str, Dict[str, Any]] = {}

# Passive reward tracking: username_lower -> last window start (epoch seconds)
_passive_last_window: Dict[str, float] = {}
PASSIVE_WINDOW_SECONDS = 5 * 60
PASSIVE_REWARD = 969

GAMBLE_ROUND_SECONDS = 20
GAMBLE_GLOBAL_COOLDOWN_SECONDS = 600
STREAK_BONUS_PCT = 25  # +25% payout per previous consecutive win

GAMBLE_WIN_EMOTE = "spongePls"
GAMBLE_LOSS_EMOTE = "SMH"
GAMBLE_PUSH_EMOTE = "moon2N"


# ── gamble_stats persistence ─────────────────────────────────────────────


async def ensure_gamble_table():
    """Create gamble_stats if missing and ensure the streak column exists."""
    async with acquire_conn() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gamble_stats (
                username TEXT PRIMARY KEY,
                points BIGINT DEFAULT 0,
                wins INTEGER DEFAULT 0,
                losses INTEGER DEFAULT 0,
                streak INTEGER DEFAULT 0
            )
            """
        )
        await conn.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_name='gamble_stats'
                    AND column_name='streak'
                ) THEN
                    ALTER TABLE gamble_stats
                    ADD COLUMN streak INTEGER DEFAULT 0;
                END IF;
            END
            $$;
            """
        )


async def get_gambler(username: str) -> dict:
    """Gambler row (created when missing)."""
    username = (username or "").lower()
    if not username:
        return {"username": "", "points": 0, "wins": 0, "losses": 0, "streak": 0}

    async with acquire_conn() as conn:
        row = await conn.fetchrow(
            "SELECT username, COALESCE(points,0) AS points, COALESCE(wins,0) AS wins, "
            "COALESCE(losses,0) AS losses, COALESCE(streak,0) AS streak FROM gamble_stats WHERE username = $1",
            username,
        )
        if row:
            return {
                "username": row["username"],
                "points": int(row["points"]),
                "wins": int(row["wins"]),
                "losses": int(row["losses"]),
                "streak": int(row["streak"]),
            }

        await conn.execute(
            "INSERT INTO gamble_stats (username, points, wins, losses, streak) VALUES ($1, $2, $3, $4, $5)",
            username, 0, 0, 0, 0,
        )
        return {"username": username, "points": 0, "wins": 0, "losses": 0, "streak": 0}


async def update_gambler_points_and_record(username: str, delta_points: int, won: bool):
    """Atomically apply a point delta and update wins/losses/streak (points >= 0)."""
    username = (username or "").lower()
    if not username:
        return

    async with acquire_conn() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT points, wins, losses, streak FROM gamble_stats WHERE username = $1 FOR UPDATE",
                username,
            )

            if not row:
                current_points = current_wins = current_losses = current_streak = 0
                await conn.execute(
                    "INSERT INTO gamble_stats (username, points, wins, losses, streak) VALUES ($1,$2,$3,$4,$5)",
                    username, 0, 0, 0, 0,
                )
            else:
                current_points = int(row["points"] or 0)
                current_wins = int(row["wins"] or 0)
                current_losses = int(row["losses"] or 0)
                current_streak = int(row["streak"] or 0)

            new_points = max(0, current_points + int(delta_points))
            new_wins = current_wins + (1 if won else 0)
            new_losses = current_losses + (0 if won else 1)
            new_streak = (current_streak + 1) if won else 0

            await conn.execute(
                """
                UPDATE gamble_stats
                SET points = $2, wins = $3, losses = $4, streak = $5
                WHERE username = $1
                """,
                username, new_points, new_wins, new_losses, new_streak,
            )


async def compute_winrate(username: str) -> float:
    username = username.lower()
    async with acquire_conn() as conn:
        row = await conn.fetchrow("SELECT wins, losses FROM gamble_stats WHERE username = $1", username)
        if not row:
            return 0.0
        wins = row["wins"] or 0
        losses = row["losses"] or 0
        total = wins + losses
        return (wins / total) if total > 0 else 0.0


async def add_points_only(username: str, delta_points: int):
    """Add points without touching wins/losses."""
    username = username.lower()
    async with acquire_conn() as conn:
        await conn.execute(
            """
            INSERT INTO gamble_stats (username, points, wins, losses)
            VALUES ($1, $2, 0, 0)
            ON CONFLICT (username) DO UPDATE
            SET points = gamble_stats.points + $2
            """,
            username, delta_points,
        )


async def award_passive_points_for_speaking(username: str):
    """Grant PASSIVE_REWARD once per 5-minute window whenever the user chats."""
    if not username:
        return
    uname = username.lower()
    now = time.time()
    window_start = now - (now % PASSIVE_WINDOW_SECONDS)
    if _passive_last_window.get(uname) == window_start:
        return
    _passive_last_window[uname] = window_start

    try:
        await ensure_gamble_table()
        await add_points_only(uname, PASSIVE_REWARD)
    except Exception:
        logging.exception("award_passive_points_for_speaking failed for %s", uname)


# ── Bet parsing / round resolution ───────────────────────────────────────


def _parse_bet_param(param: str, current_points: int) -> Tuple[int, str]:
    """Parse '100', '10%', '11.5%', 'half' or 'all'.

    Minimum bet is 1 when the user has points; 0 points always bets 0.
    """
    p = str(param).strip()
    if not p:
        raise ValueError("empty")

    p_lower = p.lower()

    if p_lower == "all":
        return int(current_points), "100%"
    if p_lower == "half":
        amt = current_points // 2
        if current_points > 0:
            amt = max(1, amt)
        return amt, "50%"

    if p.endswith("%"):
        try:
            pct = float(p[:-1])
        except Exception:
            raise ValueError("invalid percentage")
        if pct <= 0:
            raise ValueError("percentage must be positive")
        pct = min(pct, 100.0)
        amt = int((current_points * pct) / 100.0)
        if current_points > 0:
            amt = max(1, amt)
        return amt, f"{pct:g}%"

    try:
        amt = int(p)
    except Exception:
        raise ValueError("invalid amount")
    if amt <= 0:
        raise ValueError("amount must be positive")
    return amt, p


async def _send_results_chunks(chat: Chat, channel: str, results: list, max_len: int = 450):
    """Send results in chunks without splitting individual entries."""
    if not results:
        return

    buffer = ""
    for entry in results:
        if not buffer:
            buffer = entry
            continue
        candidate = buffer + " " + entry
        if len(candidate) > max_len:
            await chat.send_message(channel, buffer)
            buffer = entry
        else:
            buffer = candidate

    if buffer:
        await chat.send_message(channel, buffer)


def _pick_round_multiplier() -> float:
    """Weighted rare payout multipliers for the round."""
    r = random.random()
    if r < 0.01:
        return 5.0
    if r < 0.02:
        return 3.0
    if r < 0.04:
        return 2.0
    if r < 0.07:
        return 1.5
    return 1.0


async def _resolve_gamble_for_channel(chat, channel: str):
    """Resolve the channel's round; safe against late joins (steals entries)."""
    try:
        g = active_gambles.get(channel)
        if not g:
            return

        ends_at = g.get("ends_at")
        if ends_at:
            seconds = (ends_at - datetime.now()).total_seconds()
            if seconds > 0:
                await asyncio.sleep(seconds)

        # Atomically take entries and mark resolving so late joins aren't lost
        async with GAMBLE_LOCK:
            g = active_gambles.get(channel)
            if not g:
                return
            entries = g.pop("entries", {})
            g["resolving"] = True
            round_multiplier = float(g.get("round_multiplier", 1.0))

        if not entries:
            async with GAMBLE_LOCK:
                active_gambles.pop(channel, None)
            return

        results = []

        for username_lower, info in entries.items():
            try:
                bet_amount = int(info.get("amount", 0))
            except Exception:
                bet_amount = 0

            try:
                gambler = await get_gambler(username_lower)
            except Exception:
                gambler = {"streak": 0, "points": 0}

            previous_streak = int(gambler.get("streak", 0) or 0)

            won = random.choice([True, False])

            bonus_percent = previous_streak * STREAK_BONUS_PCT
            bonus_multiplier = 1.0 + (bonus_percent / 100.0)

            if won:
                delta = int(round(bet_amount * round_multiplier * bonus_multiplier))
                emote = GAMBLE_WIN_EMOTE
                sign = f"+{delta}"
            else:
                delta = -bet_amount
                emote = GAMBLE_LOSS_EMOTE
                sign = f"-{bet_amount}"

            try:
                await update_gambler_points_and_record(username_lower, delta, won)
            except Exception:
                logging.exception("Failed updating gambler %s", username_lower)

            try:
                latest = await get_gambler(username_lower)
                asyncio.create_task(
                    sync_gamble_to_render(
                        latest["username"],
                        int(latest.get("wins", 0)),
                        int(latest.get("losses", 0)),
                        int(latest.get("points", 0)),
                    )
                )
            except Exception:
                logging.exception("Failed syncing gambler %s", username_lower)

            display_name = info.get("display_name") or username_lower
            if won and bonus_percent > 0:
                results.append(f"{sign} (+{bonus_percent}%) {display_name} {emote}")
            else:
                results.append(f"{sign} {display_name} {emote}")

        try:
            await _send_results_chunks(chat, channel, results)
        except Exception:
            try:
                await chat.send_message(channel, " ".join(results))
            except Exception:
                logging.exception("Failed sending gamble result message")

    except Exception:
        logging.exception("Error in _resolve_gamble_for_channel")
    finally:
        try:
            async with GAMBLE_LOCK:
                active_gambles.pop(channel, None)
        except Exception:
            logging.exception("Failed to pop active_gambles for %s", channel)


@ban_wrapper
async def gamble_command(cmd: ChatCommand):
    """!gamble/!roulette <amount|N%|half|all> — start or join a 20s round."""
    from neko.commands.blackjack import _ACTIVE_TABLES

    room = cmd.room.name.lower()
    user = cmd.user.name
    user_lower = user.lower()

    raw_param = (cmd.parameter or "").strip()
    if not raw_param:
        return
    param_token = raw_param.split()[0]

    try:
        await ensure_gamble_table()
    except Exception:
        logging.exception("ensure_gamble_table failed")

    try:
        is_cooldown, remaining = await check_cooldown("global_gamble", user_lower, GAMBLE_GLOBAL_COOLDOWN_SECONDS, 0)
    except Exception:
        logging.exception("check_cooldown failed")
        is_cooldown = False

    async with GAMBLE_LOCK:
        active = active_gambles.get(room)

    # Never overlap with a blackjack table
    if _ACTIVE_TABLES.get(room):
        return

    if not active:
        if is_cooldown and not (await is_user_role(user_lower, "is_god")):
            return

    gambler = await get_gambler(user_lower)
    current_points = int(gambler.get("points", 0))

    try:
        amount, raw = _parse_bet_param(param_token, current_points)
    except ValueError:
        return

    if amount > current_points:
        amount = current_points
        raw = "100%"
    if amount == 0:
        return

    started = False
    async with GAMBLE_LOCK:
        g = active_gambles.get(room)

        # A round that is resolving or past its window counts as "no active"
        if g:
            resolving = bool(g.get("resolving"))
            ends_at = g.get("ends_at")
            already_closed = bool(ends_at and datetime.now() >= ends_at)
            if resolving or already_closed:
                g = None

        if not g:
            active_gambles[room] = {
                "ends_at": datetime.now() + timedelta(seconds=GAMBLE_ROUND_SECONDS),
                "entries": {},
                "round_multiplier": _pick_round_multiplier(),
            }
            started = True
            g = active_gambles[room]

        g.setdefault("entries", {})[user_lower] = {
            "amount": amount,
            "bet_raw": raw,
            "display_name": user,
        }

    if started:
        try:
            await check_cooldown("global_gamble", user_lower, GAMBLE_GLOBAL_COOLDOWN_SECONDS, 0)
        except Exception:
            logging.exception("Failed to set gamble cooldown")

        try:
            round_multiplier = g.get("round_multiplier", 1.0)
            if round_multiplier > 1.0:
                mult_text = f"{int(round_multiplier)}" if float(round_multiplier).is_integer() else f"{round_multiplier:g}"
                announcement = (
                    f"/me Surprise! {mult_text}x payout gambabert "
                    f"A gamble has started! Bets open for {GAMBLE_ROUND_SECONDS}s, "
                    f"join with !gamble <amount> or !roulette <amount> GAMBA"
                )
            else:
                announcement = (
                    f"/me A gamble has started! Bets open for {GAMBLE_ROUND_SECONDS}s, "
                    f"join with !gamble <amount> or !roulette <amount> GAMBA"
                )
            await cmd.chat.send_message(cmd.room.name, announcement)
        except Exception:
            logging.exception("Failed sending gamble start message")

        asyncio.create_task(_resolve_gamble_for_channel(cmd.chat, room))
    # joining an existing round is silent


async def leaderboards(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room, "Check the gamba leaderboard here: https://nekobot.online/")
