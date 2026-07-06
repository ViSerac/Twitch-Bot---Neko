"""Emotemon economy: coins, market, selling, boss heads and summons."""

from __future__ import annotations

import logging
import random
from datetime import date, datetime

from twitchAPI.chat import ChatCommand

from neko.commands.emotemon import world
from neko.commands.emotemon.battle import BOSS_STATS_DEF, process_boss_battle
from neko.commands.emotemon.breeding import breeding_system
from neko.commands.emotemon.helpers import find_emote_by_id_or_nick, is_protected_interaction
from neko.commands.emotemon.models import Player
from neko.core.chat_filter import ban_wrapper
from neko.db.pool import acquire_conn
from neko.db.users import is_user_role

# ── Boss heads ───────────────────────────────────────────────────────────

# Rarity weight per boss: 25 common / 15 rare / 5 ultra-rare
BOSS_WEIGHTS = dict(
    zip(
        ["C LI N T", "Beer Box", "Hair Island", "Moon Lord", "Moonmoon", "Gas Stove", "_OW", "Allegations", "Fanaly", "Poop Killer"],
        [25, 25, 25, 25, 15, 15, 15, 5, 5, 5],
    )
)

HEAD_SELL_VALUES = {
    5: 5,   # ultra rare
    15: 3,  # rare
    25: 1,  # common
}


def head_points_for_boss(boss: str) -> int:
    w = BOSS_WEIGHTS.get(boss, 25)
    return 1 if w == 25 else 2 if w == 15 else 5


async def myheads_command(cmd: ChatCommand):
    user = cmd.user.name
    p = world.players.get(user)
    if not p or not p.heads:
        return await cmd.chat.send_message(cmd.room.name, "You don't have any boss heads yet.")

    lines = []
    total_pts = 0
    for boss, count in p.heads.items():
        total = head_points_for_boss(boss) * count
        total_pts += total
        lines.append(f"{boss}: {count}x ({total} pts)")

    await cmd.chat.send_message(
        cmd.room.name, "Your boss heads: " + " | ".join(lines) + f" | Total: {total_pts} pts" + ("." if total_pts >= 5 else "")
    )


# ── Coin drops (extra boss rewards; not wired into battles currently) ────


def coin_drop(participants, msgs, chance):
    winners = []
    for user, em in participants.items():
        if em.current_health > 0 and random.random() < chance:
            player = world.players.get(user)
            if player:
                old = player.items.get("coins", 0)
                player.items = {
                    "Coins": old + 1,
                    **{k.title(): v for k, v in player.items.items() if k.lower() != "coins"},
                }
                winners.append(user)
    if winners:
        if len(winners) == 1:
            names = winners[0]
        elif len(winners) == 2:
            names = f"{winners[0]} and {winners[1]}"
        else:
            names = ", ".join(winners[:-1]) + f", and {winners[-1]}"
        msgs.append(f"{names} looted 1 Coin from the boss! 💰")


# ── Market ───────────────────────────────────────────────────────────────

SHOP_ITEMS = {
    "weed": {"price": 2, "desc": "Weed"},
    "potion point": {"price": 1, "desc": "5x Potion Points"},
    "pp": {"alias_for": "potion point"},
    "summon ritual": {"price": 2, "desc": "Summon Ritual"},
    "breeding permit": {"price": 49, "desc": "Breeding Permit"},
}


def get_item_entry(item_name: str):
    """Canonical SHOP_ITEMS entry for a name or alias (case-insensitive)."""
    item = SHOP_ITEMS.get(item_name)
    if item is None:
        for key in SHOP_ITEMS:
            if key.lower() == item_name.lower():
                item = SHOP_ITEMS[key]
                break
    if item and "alias_for" in item:
        return SHOP_ITEMS.get(item["alias_for"])
    return item


def show_market() -> str:
    return " | ".join(f"{data['desc']} - {data['price']} coins" for item, data in SHOP_ITEMS.items() if "price" in data)


def process_purchase(user: str, item_name: str, quantity) -> str:
    player = world.players.get(user)
    if player is None:
        return "Player not found."

    try:
        quantity = int(quantity)
    except (ValueError, TypeError):
        return "Quantity must be an integer."
    if quantity <= 0:
        return "Quantity must be a positive integer."

    item_name = item_name.lower().strip()
    item = get_item_entry(item_name)
    if not item or "price" not in item:
        return f"Unknown item {item_name}."

    price = item.get("price", 0)
    if price <= 0:
        return f"Item {item.get('desc', 'unknown')} has invalid price."

    total_cost = price * quantity

    coins_key = next((k for k in player.items if k.lower() == "coins"), None)
    if coins_key is None:
        coins_key = "Coins"
        player.items[coins_key] = 0

    if player.items.get(coins_key, 0) < total_cost:
        return f"Not enough coins. You need {total_cost} coins to buy {quantity} {item['desc']}."

    player.items[coins_key] = player.items.get(coins_key, 0) - total_cost

    desc = item["desc"]
    canonical_key = next((k for k, v in SHOP_ITEMS.items() if v is item), None)

    if canonical_key == "weed":
        player.items["Weed"] = player.items.get("Weed", 0) + quantity
    elif canonical_key == "potion point":
        player.potion_points += 5 * quantity
    elif canonical_key == "summon ritual":
        player.items["Summon Ritual"] = player.items.get("Summon Ritual", 0) + quantity
    elif canonical_key == "breeding permit":
        player.items["Breeding Permit"] = player.items.get("Breeding Permit", 0) + quantity
    else:
        player.items[desc] = player.items.get(desc, 0) + quantity

    world.save_data()
    return f"{user} bought {quantity} {desc}!"


@ban_wrapper
async def market_command(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room.name, "Available Items: " + show_market())


@ban_wrapper
async def buy_command(cmd: ChatCommand):
    args = cmd.parameter.strip().split()
    if not args:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !buy <item> <qty>")

    qty = 1
    item_name = " ".join(args).lower()
    if len(args) >= 2:
        try:
            qty = int(args[-1])
            item_name = " ".join(args[:-1]).lower()
        except ValueError:
            qty = 1
            item_name = " ".join(args).lower()

    msg = process_purchase(cmd.user.name, item_name, qty)
    await cmd.chat.send_message(cmd.room.name, msg)


# ── Selling ──────────────────────────────────────────────────────────────

# Emote sell price by level (level 5 minimum)
SELL_VALUES = {5: 1, 6: 2, 7: 3, 8: 5, 9: 7, 10: 10, 11: 15, 12: 22, 13: 30}

SPECIAL_SELL_ITEMS = {
    "divorce tear": 10,
    "believer tear": 10,
    "balding tear": 10,
    "nessie scale": 10,
    "strand of hair": 10,
    "breeding permit": 48,
}


def add_coins_to_player(player: Player, amount: int) -> None:
    player.items["Coins"] = player.items.get("Coins", 0) + amount
    world.save_data()


def normalize_for_comparison(text: str) -> str:
    return text.lower().replace(" ", "")


def find_boss_head_in_heads(player_heads: dict, boss_name: str):
    boss_normalized = normalize_for_comparison(boss_name)
    for head_key, quantity in player_heads.items():
        if quantity <= 0:
            continue
        if normalize_for_comparison(head_key) == boss_normalized:
            return head_key
    return None


def find_item_by_pattern(items_dict: dict, pattern: str):
    pattern_normalized = normalize_for_comparison(pattern)
    for key, value in items_dict.items():
        if value <= 0:
            continue
        if normalize_for_comparison(key) == pattern_normalized:
            return key
    return None


def sell_boss_head(player: Player, item_param: str) -> str:
    """!sell <boss> head [<amount|all>]"""
    s = item_param.strip()
    if not s:
        return "Invalid command"

    tokens = s.split()
    qty_token = None
    if tokens[-1].lower() == "all":
        qty_token = "all"
        s = " ".join(tokens[:-1]).strip()
    elif tokens[-1].isdigit():
        qty_token = int(tokens[-1])
        s = " ".join(tokens[:-1]).strip()

    if not s.lower().endswith(" head"):
        return "To sell a boss head, use !sell <boss> head [<amount|all>]"

    boss_name = s[:-5].strip()
    head_key = find_boss_head_in_heads(player.heads, boss_name)
    if not head_key:
        return f"You don't have {boss_name}'s head"

    available = player.heads.get(head_key, 0)
    sell_qty = available if qty_token == "all" else int(qty_token or 1)

    if sell_qty <= 0:
        return "You must sell at least 1 head."
    if sell_qty > available:
        return f"You only have {available} {head_key} head(s) to sell."
    if head_key not in BOSS_WEIGHTS:
        return f"No boss weight found for {head_key}"

    unit_value = HEAD_SELL_VALUES.get(BOSS_WEIGHTS.get(head_key, 25), 1)
    total = unit_value * sell_qty

    player.heads[head_key] = available - sell_qty
    if player.heads[head_key] <= 0:
        player.heads.pop(head_key, None)

    add_coins_to_player(player, total)
    return f"Sold {sell_qty} {head_key} head(s) for {total} coins 🦲 Corpa📈 Invest in emotemon"


def sell_emote(player: Player, emote_id: str, player_name: str = None) -> str:
    found = find_emote_by_id_or_nick(player, emote_id)
    if not found:
        return f"you don't own {emote_id}"

    if is_protected_interaction(player_name, found):
        return "no, i don't think i will do that Stare"

    if found.level < 5:
        return f"{found.emote_id} must be level 5 or higher to sell."

    if found in player.backpack_emotes:
        player.backpack_emotes.remove(found)
    elif found in player.emotes:
        player.emotes.remove(found)

    reward = SELL_VALUES.get(found.level, 1)
    add_coins_to_player(player, reward)
    return f"Sold {found.emote_id} for {reward} 🦲 Coins Corpa📈 Invest in emotemon"


def sell_potion_points(player: Player, pp_to_sell: int) -> str:
    if pp_to_sell <= 0:
        return "you must sell at least 1 potion point."
    if pp_to_sell > player.potion_points:
        return f"you only have {player.potion_points} potion points to sell."

    # Only full bundles of 5 convert to coins
    bundles = pp_to_sell // 5
    if bundles == 0:
        return "you need at least 5 potion points to get coins."

    coins_gained = bundles
    pp_spent = bundles * 5

    player.potion_points -= pp_spent
    player.items["Coins"] = player.items.get("Coins", 0) + coins_gained

    return (
        f"Sold {pp_spent} PP for {coins_gained} 🦲 Coins Corpa📈 Invest in emotemon. "
        f"You still have {player.potion_points} PP left."
    )


def sell_special_item(player: Player, item_param: str):
    """!sell <special item> [<amount|all>]. Returns None when not a special item."""
    s = item_param.strip()
    if not s:
        return "Invalid command"

    tokens = s.split()
    qty_token = None
    if tokens[-1].lower() == "all":
        qty_token = "all"
        s = " ".join(tokens[:-1]).strip()
    elif tokens[-1].isdigit():
        qty_token = int(tokens[-1])
        s = " ".join(tokens[:-1]).strip()

    matched_key = find_item_by_pattern(player.items, s)
    if not matched_key:
        norm_specials = {normalize_for_comparison(k): k for k in SPECIAL_SELL_ITEMS}
        if normalize_for_comparison(s) not in norm_specials:
            return None  # not a special item — caller falls through to emote sale
        return f"You don't have any {s} to sell."

    price_key_norm = normalize_for_comparison(s)
    unit_price = next(
        (price for special_key, price in SPECIAL_SELL_ITEMS.items() if normalize_for_comparison(special_key) == price_key_norm),
        None,
    )
    if unit_price is None:
        return f"{s} cannot be sold."

    available = player.items.get(matched_key, 0)
    sell_qty = available if qty_token == "all" else int(qty_token or 1)

    if sell_qty <= 0:
        return "You must sell at least 1 item."
    if sell_qty > available:
        return f"You only have {available} {matched_key}(s) to sell."

    try:
        player.add_item(matched_key, -sell_qty)
    except Exception:
        player.items[matched_key] = player.items.get(matched_key, 0) - sell_qty
        if player.items[matched_key] <= 0:
            player.items.pop(matched_key, None)

    total = unit_price * sell_qty
    add_coins_to_player(player, total)
    return f"Sold {sell_qty} {matched_key}(s) for {total} 🦲 Coins Corpa📈 Invest in emotemon"


@ban_wrapper
async def sell_command(cmd: ChatCommand):
    item_param = (cmd.parameter or "").strip()
    player = world.players.get(cmd.user.name)

    if not player or not item_param:
        return await cmd.chat.send_message(
            cmd.room.name, "Usage: !sell <emote | boss head | pp amount | special item>"
        )

    if item_param.lower().endswith(" head"):
        result = sell_boss_head(player, item_param)
    elif item_param.split()[0].lower() == "pp":
        tokens = item_param.split()
        try:
            if len(tokens) > 1 and tokens[1].lower() == "all":
                pp_to_sell = player.potion_points
            elif len(tokens) > 1:
                pp_to_sell = int(tokens[1])
            else:
                pp_to_sell = player.potion_points
        except (IndexError, ValueError):
            return await cmd.chat.send_message(cmd.room.name, "Usage: !sell pp <amount | all>")
        result = sell_potion_points(player, pp_to_sell)
    else:
        special_result = sell_special_item(player, item_param)
        result = special_result if special_result is not None else sell_emote(player, item_param, cmd.user.name)

    await cmd.chat.send_message(cmd.room.name, f"{cmd.user.name} {result}")


# ── Breeding command ─────────────────────────────────────────────────────


@ban_wrapper
async def cmd_breed(cmd: ChatCommand):
    inputs = cmd.parameter.strip().split()
    username = cmd.user.name
    user = world.players.get(username)

    if not user:
        return await cmd.chat.send_message(cmd.room.name, f"{username}, you are not registered.")
    if not inputs:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !breed <sequence of breedable emotes>")

    user_emotes = [e.emote_id for e in user.emotes + user.backpack_emotes]
    recipe, error = breeding_system.can_breed(inputs, user.items, user_emotes)

    trying = " , ".join(inputs)
    if recipe and not error:
        breeding_system.perform_breed(user, recipe)
        world.save_data()
        await cmd.chat.send_message(
            cmd.room.name, f"{username}, you successfully bred {recipe.output} ! Looking SALAMIhand00"
        )
    else:
        if recipe and recipe.output == "moon2E" and error.startswith("Not the right moment"):
            return await cmd.chat.send_message(cmd.room.name, error)
        if recipe and error:
            msg = (
                f"{username}, the emotes you chose are a match and can produce {recipe.output} "
                f"but you're missing: {error.replace('Missing item: ', '')}"
            )
        else:
            msg = f"{username}, you cannot breed {trying} , they're not a match."
        logging.warning(f"[BREED] {username} failed to breed {inputs} → {error}")
        return await cmd.chat.send_message(cmd.room.name, msg)


# ── Summons ──────────────────────────────────────────────────────────────

BOSS_ALIASES = {
    "clint": "C LI N T",
    "c li n t": "C LI N T",
    "clintonw": "C LI N T",
    "allegations": "Allegations",
    "beer box": "Beer Box",
    "beerbox": "Beer Box",
    "hair island": "Hair Island",
    "hairisland": "Hair Island",
    "moon lord": "Moon Lord",
    "moonlord": "Moon Lord",
    "moonmoon": "Moonmoon",
    "gas stove": "Gas Stove",
    "gasstove": "Gas Stove",
    "_ow": "_OW",
    "ow": "_OW",
    "fanaly": "Fanaly",
    "poopkiller": "Poop Killer",
    "moonmoon_ow": "MoonMoon_OW",
}

SUMMON_LIMIT = 2


def normalize_boss_name(name: str) -> str:
    return BOSS_ALIASES.get(normalize_for_comparison(name), name.title())


def find_boss_key_in_stats(boss_name: str):
    normalized = normalize_boss_name(boss_name)
    if normalized in BOSS_STATS_DEF:
        return normalized

    boss_normalized = normalize_for_comparison(boss_name)
    for stats_key in BOSS_STATS_DEF:
        if normalize_for_comparison(stats_key) == boss_normalized:
            return stats_key
    return None


def can_summon_now() -> bool:
    """Summons are blocked around the top of the hour (xx:56 - xx:04)."""
    cur_min = datetime.now().minute
    return not (56 <= cur_min or cur_min <= 4)


def is_free_summon_period() -> bool:
    """Free summon window: 05:00 (inclusive) to 07:00 (exclusive)."""
    return 5 <= datetime.now().hour < 7


async def get_user_summons_today_db(username: str) -> int:
    today = date.today()
    async with acquire_conn() as conn:
        row = await conn.fetchrow(
            "SELECT count FROM summon_counts WHERE username = $1 AND day = $2", username.lower(), today
        )
        return int(row["count"]) if row else 0


async def increment_user_summons_db(username: str, n: int = 1) -> int:
    """Increment today's counter; resets automatically on day rollover."""
    today = date.today()
    async with acquire_conn() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO summon_counts(username, day, count)
            VALUES ($1, $2, $3)
            ON CONFLICT (username) DO UPDATE
            SET
                day = EXCLUDED.day,
                count = CASE
                    WHEN summon_counts.day = EXCLUDED.day THEN summon_counts.count + EXCLUDED.count
                    ELSE EXCLUDED.count
                END
            RETURNING count;
            """,
            username.lower(),
            today,
            n,
        )
        if not row:
            raise RuntimeError("Failed to update summon_counts")
        return int(row["count"])


@ban_wrapper
async def summon_command(cmd: ChatCommand):
    """!summon <boss name> — consume a Summon Ritual + boss head to force a battle.

    Free period (05:00-07:00) skips the daily limit but not the minute window.
    """
    boss_name = (cmd.parameter or "").strip()
    if not boss_name:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !summon <boss name>")

    boss_key = find_boss_key_in_stats(boss_name)
    if not boss_key:
        return await cmd.chat.send_message(cmd.room.name, f"{boss_name} is not a valid boss.")

    player = world.players.get(cmd.user.name)
    if player is None:
        player = Player(cmd.user.name)
        world.players[cmd.user.name] = player

    free_period = is_free_summon_period()

    if not can_summon_now():
        return await cmd.chat.send_message(cmd.room.name, "You can only summon between xx:05 and xx:55")

    username_lower = cmd.user.name.lower()

    # Daily limit check BEFORE consuming items
    try:
        is_god = await is_user_role(username_lower, "is_god")
        if not is_god and not free_period:
            used_today = await get_user_summons_today_db(cmd.user.name)
            if used_today >= SUMMON_LIMIT:
                return await cmd.chat.send_message(
                    cmd.room.name,
                    f"{cmd.user.name}, you've already used your {SUMMON_LIMIT} summons for today.",
                )
    except Exception as exc:
        logging.exception("Database error while checking summon limit for %s: %s", cmd.user.name, exc)
        return await cmd.chat.send_message(cmd.room.name, "Summon service temporarily unavailable. Try again later.")

    # Inventory checks (ritual + boss head)
    ritual_key = find_item_by_pattern(player.items, "summon ritual")
    if not ritual_key or player.items.get(ritual_key, 0) <= 0:
        return await cmd.chat.send_message(cmd.room.name, "You need a Summon Ritual to perform this command.")

    head_key = find_boss_head_in_heads(player.heads, boss_key)
    if not head_key or player.heads.get(head_key, 0) <= 0:
        return await cmd.chat.send_message(cmd.room.name, f"You need the head of {boss_key} to summon them.")

    # Consume items and persist
    try:
        player.items[ritual_key] = player.items.get(ritual_key, 0) - 1
        if player.items[ritual_key] <= 0:
            player.items.pop(ritual_key, None)

        player.heads[head_key] = player.heads.get(head_key, 0) - 1
        if player.heads[head_key] <= 0:
            player.heads.pop(head_key, None)

        world.save_data()
    except Exception as exc:
        logging.exception("Failed to consume or persist player items for %s: %s", cmd.user.name, exc)
        return await cmd.chat.send_message(cmd.room.name, "Internal error while consuming items. Try again later.")

    # Record the summon (skipped for god/free period); rollback items on failure
    try:
        if not is_god and not free_period:
            new_count = await increment_user_summons_db(cmd.user.name, 1)
        else:
            new_count = await get_user_summons_today_db(cmd.user.name)
    except Exception as exc:
        logging.exception("Database error while recording/fetching summon count for %s: %s", cmd.user.name, exc)
        try:
            player.items[ritual_key] = player.items.get(ritual_key, 0) + 1
            player.heads[head_key] = player.heads.get(head_key, 0) + 1
            world.save_data()
        except Exception:
            logging.exception("Failed to roll back consumed items for %s", cmd.user.name)
        return await cmd.chat.send_message(
            cmd.room.name,
            "Summon service temporarily unavailable (Database fucked up). Your items were not consumed. Try again later.",
        )

    remaining = max(0, SUMMON_LIMIT - new_count)
    try:
        free_note = " (free summon period)" if free_period else ""
        await cmd.chat.send_message(
            cmd.room.name,
            f"/me {cmd.user.name} has summoned the boss {boss_key}! Prepare yourselves! "
            f"({new_count}/{SUMMON_LIMIT} today, {remaining} remaining){free_note}",
        )
    except Exception as exc:
        logging.exception("Failed to announce summon for %s: %s", cmd.user.name, exc)

    try:
        await process_boss_battle(cmd.chat, cmd.room.name, boss_key)
    except Exception as exc:
        logging.exception("Error processing boss battle triggered by %s: %s", cmd.user.name, exc)
        try:
            await cmd.chat.send_message(cmd.room.name, "Error processing boss battle.")
        except Exception:
            logging.exception("Also failed to send boss error message for %s", cmd.user.name)
