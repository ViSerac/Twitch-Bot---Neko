"""Blackjack tables: !bj to start/join, !hitme / !stand during action windows.

Rules: dealer stands on 17, blackjack pays 3:2, 6-card Charlie wins instantly,
streak bonus from the shared gamble streak applies to wins.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Dict

from neko.core.chat_filter import ban_wrapper
from neko.core.cooldowns import check_cooldown
from neko.commands.gambling import (
    GAMBLE_LOSS_EMOTE,
    GAMBLE_PUSH_EMOTE,
    GAMBLE_WIN_EMOTE,
    _parse_bet_param,
    get_gambler,
    update_gambler_points_and_record,
)
from neko.db.users import is_user_role

BLACKJACK_BET_WINDOW_SECONDS = 30
BLACKJACK_GLOBAL_COOLDOWN_SECONDS = 10 * 60
SIX_CARD_CHARLIE = 6

_BLACKJACK_LOCKS: Dict[str, asyncio.Lock] = {}
_ACTIVE_TABLES: Dict[str, "BlackjackTable"] = {}


def _ensure_bj_lock(room: str) -> asyncio.Lock:
    if room not in _BLACKJACK_LOCKS:
        _BLACKJACK_LOCKS[room] = asyncio.Lock()
    return _BLACKJACK_LOCKS[room]


# ── Card helpers ─────────────────────────────────────────────────────────

RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]


def new_deck() -> list:
    deck = [r for r in RANKS for _ in range(4)]
    random.shuffle(deck)
    return deck


def card_value_for_sum(card: str) -> int:
    if card in ("J", "Q", "K"):
        return 10
    if card == "A":
        return 11
    return int(card)


def hand_value(cards: list) -> int:
    total = sum(card_value_for_sum(c) for c in cards)
    aces = sum(1 for c in cards if c == "A")
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def pretty_hand(cards: list) -> str:
    return " ".join(cards)


# ── Table ────────────────────────────────────────────────────────────────


class BlackjackTable:
    """Table lifecycle: join window -> repeated action windows -> resolve.

    phase='join'   - players join with !bj <amount>
    phase='action' - players type !hitme or !stand; no action = stand
    phase='done'   - resolved
    `accepting` is True only while a window is open (checked under lock).
    """

    def __init__(self, room_key: str, starter_name: str, chat):
        self.room_key = room_key
        self.starter_name = starter_name
        self.chat = chat
        self.deck = new_deck()
        self.dealer_cards: list = []

        self.phase = "join"
        self.accepting = False

        # user_lower -> {name, bet, cards, stood, busted, natural, settled}
        self.players: Dict[str, Dict] = {}

        # moves submitted this action window: user_lower -> 'hitme' | 'stand'
        self.window_moves: Dict[str, str] = {}

        # players active when the window opened (only they auto-stand if absent)
        self.window_eligible: set = set()

    def draw(self) -> str:
        if not self.deck:
            self.deck = new_deck()
        return self.deck.pop()

    def join(self, user_lower: str, display_name: str, bet: int) -> tuple:
        """Called from !bj (under lock) during the join phase."""
        if not self.accepting or self.phase != "join":
            return False, "join window closed"
        if user_lower in self.players:
            return False, "already joined"
        self.players[user_lower] = {
            "name": display_name,
            "bet": bet,
            "cards": [],
            "stood": False,
            "busted": False,
            "natural": False,
            "settled": False,
        }
        return True, "ok"

    def register_move(self, user_lower: str, move: str) -> tuple:
        """Called from !hitme / !stand (under lock) during the action phase."""
        if not self.accepting or self.phase != "action":
            return False, "window closed"
        p = self.players.get(user_lower)
        if not p:
            return False, "not in game"
        if p["stood"] or p["busted"]:
            return False, "already finished"
        self.window_moves[user_lower] = move
        return True, "ok"

    async def start(self):
        self.accepting = True  # open join window BEFORE announcing
        await self._send(
            f"/me {self.starter_name} started Blackjack! "
            f"Type !bj <amount> to join in {BLACKJACK_BET_WINDOW_SECONDS}s GAMBA"
        )
        asyncio.create_task(self._loop())

    async def _loop(self):
        try:
            # ── join window ──
            await asyncio.sleep(BLACKJACK_BET_WINDOW_SECONDS)

            lock = _ensure_bj_lock(self.room_key)
            async with lock:
                self.accepting = False
                self.phase = "action"

            if not self.players:
                await self._send("No players joined. Blackjack table closed.")
                return

            # deal cards to all players and dealer
            self.dealer_cards = [self.draw(), self.draw()]
            for p in self.players.values():
                p["cards"] = [self.draw(), self.draw()]
                if hand_value(p["cards"]) == 21:
                    p["natural"] = True
                    p["stood"] = True

            await self._announce_deal_and_prompt()

            if self._all_done():
                await self._resolve()
                return

            # ── action windows ──
            while True:
                async with lock:
                    self.window_moves.clear()
                    self.window_eligible = {
                        u for u, p in self.players.items() if not p["stood"] and not p["busted"]
                    }
                    self.accepting = True

                await asyncio.sleep(BLACKJACK_BET_WINDOW_SECONDS)

                async with lock:
                    self.accepting = False
                    moves = dict(self.window_moves)
                    eligible = set(self.window_eligible)
                    self.window_moves.clear()
                    self.window_eligible.clear()

                await self._apply_moves(moves, eligible)

                if self._all_done():
                    break

            await self._resolve()

        except Exception:
            logging.exception("Blackjack loop error room=%s", self.room_key)
        finally:
            self.phase = "done"
            self.accepting = False
            _ACTIVE_TABLES.pop(self.room_key, None)

    async def _announce_deal_and_prompt(self):
        """One combined message after the join window closes."""
        active = []
        done = []
        for p in self.players.values():
            val = hand_value(p["cards"])
            if p["natural"]:
                done.append(f"{p['name']}: [{pretty_hand(p['cards'])}] = {val} BLACKJACK!")
            elif p["stood"] or p["busted"]:
                done.append(f"{p['name']}: [{pretty_hand(p['cards'])}] = {val}")
            else:
                active.append(f"{p['name']}: [{pretty_hand(p['cards'])}] = {val}")

        parts = active + done
        parts.append(f"Dealer up-card: {self.dealer_cards[0]}")
        if active:
            parts.append(f"!hitme or !stand ({BLACKJACK_BET_WINDOW_SECONDS}s) - no action = stand")

        await self._send_chunked_list(parts)

    async def _apply_moves(self, moves: dict, eligible: set):
        for user_lower, p in list(self.players.items()):
            if p["stood"] or p["busted"]:
                continue

            move = moves.get(user_lower)

            if move is None:
                if user_lower in eligible:
                    p["stood"] = True
                continue

            if move == "stand":
                p["stood"] = True
            else:  # hitme — exactly one card per window
                if hand_value(p["cards"]) == 17:
                    await self._send("PePeGUAAH HITTING THE HАRD 17!!!")
                card = self.draw()
                p["cards"].append(card)
                val = hand_value(p["cards"])
                suffix = " BUST!" if val > 21 else (" - 21! Standing." if val == 21 else "")
                await self._send(f"{p['name']} draws {card} -> [{pretty_hand(p['cards'])}] = {val}{suffix}")

                if val > 21:
                    p["busted"] = True
                elif val == 21:
                    p["stood"] = True

                # 6-card Charlie: six cards without busting = instant win
                if len(p["cards"]) >= SIX_CARD_CHARLIE and not p.get("busted", False) and not p.get("settled", False):
                    p["settled"] = True
                    p["stood"] = True
                    bet = int(p.get("bet", 0))

                    try:
                        bonus_pct, payout = await self._streak_payout(user_lower, bet)
                    except Exception:
                        logging.exception("6-card Charlie _streak_payout failed for %s", user_lower)
                        payout = int(round(bet * 2.0))
                        bonus_pct = 0

                    try:
                        await self._persist(user_lower, payout, True)
                    except Exception:
                        logging.exception("6-card Charlie persist failed for %s", user_lower)

                    bonus_tag = f" (+{bonus_pct}% streak)" if bonus_pct > 0 else ""
                    await self._send(f"{p['name']} got 6-card Charlie and wins {payout}{bonus_tag} {GAMBLE_WIN_EMOTE}")

    def _all_done(self) -> bool:
        if not self.players:
            return True
        return all(p["stood"] or p["busted"] for p in self.players.values())

    async def _resolve(self):
        self.phase = "done"
        self.accepting = False

        while hand_value(self.dealer_cards) < 17:
            self.dealer_cards.append(self.draw())

        dealer_val = hand_value(self.dealer_cards)
        dealer_bust = dealer_val > 21
        dealer_natural = len(self.dealer_cards) == 2 and dealer_val == 21

        dealer_suffix = " BUST!" if dealer_bust else ""
        dealer_line = f"Dealer: [{pretty_hand(self.dealer_cards)}] = {dealer_val}{dealer_suffix}"

        result_parts = []

        for user_lower, p in self.players.items():
            name = p["name"]
            bet = int(p["bet"])
            val = hand_value(p["cards"])
            hand_str = f"[{pretty_hand(p['cards'])}] = {val}"

            # players already settled (6-card Charlie) skip resolution
            if p.get("settled"):
                continue

            if p["busted"]:
                await self._persist(user_lower, -bet, won=False)
                result_parts.append(f"-{bet} {name} (bust) {hand_str} {GAMBLE_LOSS_EMOTE}")
                continue

            if val == dealer_val:
                result_parts.append(f"0 {name} (push {val}) {hand_str} {GAMBLE_PUSH_EMOTE}")
                continue

            if p["natural"]:
                base = int(round(bet * 1.5))
                bonus_pct, net = await self._streak_payout(user_lower, base)
                await self._persist(user_lower, net, won=True)
                bonus_tag = f" (+{bonus_pct}% streak)" if bonus_pct > 0 else ""
                result_parts.append(f"+{net} {name} BLACKJACK!{bonus_tag} {hand_str} {GAMBLE_WIN_EMOTE}")
                continue

            if dealer_natural:
                await self._persist(user_lower, -bet, won=False)
                result_parts.append(f"-{bet} {name} (dealer natural) {hand_str} {GAMBLE_LOSS_EMOTE}")
                continue

            if dealer_bust or val > dealer_val:
                bonus_pct, net = await self._streak_payout(user_lower, bet)
                await self._persist(user_lower, net, won=True)
                bonus_tag = f" (+{bonus_pct}% streak)" if bonus_pct > 0 else ""
                result_parts.append(f"+{net} {name}{bonus_tag} {hand_str} {GAMBLE_WIN_EMOTE}")
            else:
                await self._persist(user_lower, -bet, won=False)
                result_parts.append(f"-{bet} {name} {hand_str} {GAMBLE_LOSS_EMOTE}")

        await self._send_chunked_list([dealer_line] + result_parts)

    async def _streak_payout(self, user_lower: str, base_bet: int):
        try:
            gambler = await get_gambler(user_lower)
            prev_streak = int(gambler.get("streak", 0) or 0)
        except Exception:
            prev_streak = 0
        bonus_pct = prev_streak * 25
        net = int(round(base_bet * (1.0 + bonus_pct / 100.0)))
        return bonus_pct, net

    async def _persist(self, user_lower: str, delta: int, won: bool):
        try:
            await update_gambler_points_and_record(user_lower, delta, won)
        except Exception:
            logging.exception("BJ persist failed for %s", user_lower)

    async def _send(self, text: str):
        try:
            await self.chat.send_message(self.room_key, text)
        except Exception:
            logging.exception("BJ send failed: %s", text)

    async def _send_chunked_list(self, parts: list, max_len: int = 420):
        buffer = ""
        for entry in parts:
            candidate = (buffer + " | " + entry) if buffer else entry
            if len(candidate) > max_len:
                await self._send(buffer)
                buffer = entry
            else:
                buffer = candidate
        if buffer:
            await self._send(buffer)


# ── Commands ─────────────────────────────────────────────────────────────


@ban_wrapper
async def blackjack_start(cmd):
    """!bj <amount> — start a table or join the open join window."""
    room_key = cmd.room.name.lower()
    user = cmd.user.name
    user_lower = user.lower()
    raw = (cmd.parameter or "").strip()

    if not raw:
        await cmd.chat.send_message(cmd.room.name, f"{user}: usage: !bj <amount>")
        return

    # fetch points outside the lock (DB call)
    try:
        gambler = await get_gambler(user_lower)
    except Exception:
        gambler = {"points": 0}
    current_points = int(gambler.get("points", 0) or 0)

    try:
        amount, _ = _parse_bet_param(raw.split()[0], current_points)
    except Exception:
        return

    if amount <= 0:
        return
    if amount > current_points:
        amount = current_points
    if amount <= 0:
        return

    lock = _ensure_bj_lock(room_key)
    async with lock:
        table = _ACTIVE_TABLES.get(room_key)

        if table:
            if table.phase == "join" and table.accepting:
                table.join(user_lower, user, amount)  # silent join
            return

        # no table — check cooldown before starting
        try:
            is_cooldown, _ = await check_cooldown(
                "global_blackjack", user_lower, BLACKJACK_GLOBAL_COOLDOWN_SECONDS, 0
            )
        except Exception:
            is_cooldown = False

        try:
            is_god = await is_user_role(user_lower, "is_god")
        except Exception:
            is_god = False

        if is_cooldown and not is_god:
            return

        table = BlackjackTable(room_key, user, cmd.chat)
        _ACTIVE_TABLES[room_key] = table
        table.accepting = True  # so join() works before start()
        table.join(user_lower, user, amount)

        try:
            await check_cooldown("global_blackjack", user_lower, BLACKJACK_GLOBAL_COOLDOWN_SECONDS, 0)
        except Exception:
            logging.exception("Failed to set blackjack cooldown")

    await table.start()


@ban_wrapper
async def blackjack_hit(cmd):
    """!hitme"""
    room_key = cmd.room.name.lower()
    lock = _ensure_bj_lock(room_key)
    async with lock:
        table = _ACTIVE_TABLES.get(room_key)
        if not table:
            return
        table.register_move(cmd.user.name.lower(), "hitme")


@ban_wrapper
async def blackjack_stand(cmd):
    """!stand"""
    room_key = cmd.room.name.lower()
    lock = _ensure_bj_lock(room_key)
    async with lock:
        table = _ACTIVE_TABLES.get(room_key)
        if not table:
            return
        table.register_move(cmd.user.name.lower(), "stand")
