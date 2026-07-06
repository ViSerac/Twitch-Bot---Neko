"""Emotemon collection commands: roster, upgrades, potions, rerolls, info."""

from __future__ import annotations

import logging
import random
import re
from collections import Counter

from twitchAPI.chat import ChatCommand

from neko.commands.emotemon import world
from neko.commands.emotemon.battle import BUFF_DISPLAY_NAMES, DEBUFF_DISPLAY_NAMES
from neko.commands.emotemon.data import (
    ALL_SPAWNABLE,
    BREED_ONLY,
    EMOTE_SPAWN_POOL_GEN1,
    EMOTE_SPAWN_POOL_GEN2,
    EMOTE_SPAWN_POOL_GEN3,
)
from neko.commands.emotemon.helpers import (
    display_name_with_suffix,
    emote_display_name,
    find_emote_by_id_or_nick,
    is_protected_interaction,
    is_valid_nickname,
    nickname_is_already_used,
)
from neko.commands.emotemon.models import LEVEL_XP, MAX_LEVEL, EmoteStat, Player
from neko.config.moderation import BANNABLE_REGEX_PATTERNS, BANNED_WORDS
from neko.core.chat_filter import ban_wrapper
from neko.db.users import is_user_role

# ── Roster listing ───────────────────────────────────────────────────────


async def my_emotes_command(cmd: ChatCommand):
    """!myemotes — active emotes (backpack excluded)."""
    user = cmd.user.name
    p = world.players.get(user)
    if not p:
        return await cmd.chat.send_message(cmd.room.name, "You have no emotes baldYIKES Try using !starter")

    hidden = {e.emote_id for e in p.backpack_emotes}
    visible = [e for e in p.emotes if e.emote_id not in hidden]

    if visible:
        emote_strs = [f"{display_name_with_suffix(em)} (Lv{em.level}, Rank: {em.tier})" for em in visible]
        return await cmd.chat.send_message(
            cmd.room.name,
            "Your Emotes: " + ", ".join(emote_strs) + f" | Potion Points: {p.potion_points}",
        )

    if hidden:
        return await cmd.chat.send_message(cmd.room.name, "All your emotes are safely tucked in your balls THISGE")
    return await cmd.chat.send_message(cmd.room.name, "You have no emotes baldYIKES Try using !starter")


async def dead_emotes_command(cmd: ChatCommand):
    user = cmd.user.name
    p = world.players.get(user)
    if not p or not p.dead_emotes:
        return await cmd.chat.send_message(cmd.room.name, "You have no dead emotes moon2GIGA")
    ctr = Counter(p.dead_emotes)
    lines = [f"{eid} ({count}x)" for eid, count in ctr.items()]
    await cmd.chat.send_message(cmd.room.name, "Dead Emotes: " + ", ".join(lines) + "...R.I.P. o7")


async def emote_list_command(cmd: ChatCommand):
    """!emotelist <gen1|gen2|gen3|breed> — emotes grouped by tier."""
    params = cmd.parameter.strip().lower() if cmd.parameter else ""

    if params in BANNED_WORDS:
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    pools = {
        "gen1": (EMOTE_SPAWN_POOL_GEN1, "Gen1 emotes"),
        "gen2": (EMOTE_SPAWN_POOL_GEN2, "Gen2 emotes"),
        "gen3": (EMOTE_SPAWN_POOL_GEN3, "Gen3 emotes"),
        "breed": (BREED_ONLY, "Breed only"),
    }
    if params not in pools:
        return await cmd.chat.send_message(cmd.room.name, "Choose <gen1>, <gen2>, <gen3> or <breed>")
    display_pool, title_prefix = pools[params]

    if not display_pool:
        logging.info("no emotes registred.")
        return await cmd.chat.send_message(cmd.room.name, "No emotes registered.")

    grouped: dict[str, list[str]] = {}
    for emote in display_pool:
        grouped.setdefault(emote["tier"], []).append(emote["emote_id"])

    tier_order = {"SSS": 0, "SS": 1, "S": 2, "A": 3, "B": 4, "D": 5, "F": 6, "P": 7}
    response_lines = [
        f"{tier}: {' , '.join(grouped[tier])}"
        for tier in sorted(grouped.keys(), key=lambda x: tier_order.get(x, 99))
    ]
    response = f"{title_prefix}: " + " | ".join(response_lines)

    if len(response) > 450:
        response = response[:423] + "...Message too big peepoBOOM"
    logging.info(response)
    await cmd.chat.send_message(cmd.room.name, response)


async def rank_emotes_command(cmd: ChatCommand):
    all_emotes = [(e.level, e.emote_id, u) for u, p in world.players.items() for e in p.emotes]
    top5 = sorted(all_emotes, key=lambda x: x[0], reverse=True)[:5]
    if not top5:
        return await cmd.chat.send_message(cmd.room.name, "No emotes.")
    lines = [f"{i + 1}. {eid} (Lv{lvl}) - {u}" for i, (lvl, eid, u) in enumerate(top5)]
    await cmd.chat.send_message(cmd.room.name, "Top Emotes: " + " | ".join(lines))


async def rank_mvps_command(cmd: ChatCommand):
    top = sorted(world.players.values(), key=lambda p: p.mvp_count, reverse=True)[:5]
    if not top:
        return await cmd.chat.send_message(cmd.room.name, "No MVPs.")
    lines = [f"{i + 1}. {p.username} -> {p.mvp_count}" for i, p in enumerate(top)]
    await cmd.chat.send_message(cmd.room.name, "Top MVPs: 👑 " + " | ".join(lines))


# ── Info / upgrades ──────────────────────────────────────────────────────

STAT_FIELD_MAP = {
    "attack": "attack",
    "atk": "attack",
    "defense": "defense",
    "def": "defense",
    "health": "health",
    "hp": "health",
    "heal": "heal",
}

# 1 SP -> stat gain
UPGRADE_MULTIPLIERS = {"attack": 2.0, "defense": 1.5, "health": 10.0, "heal": 2.0}


def get_upgrade_value(stat_type: str, points: int) -> float:
    return points * UPGRADE_MULTIPLIERS.get(stat_type, 1.0)


@ban_wrapper
async def emoteupgrade_command(cmd: ChatCommand):
    """!upgrade <emote> <stat> <points> — spend status points on a stat."""
    user = cmd.user.name
    parts = cmd.parameter.strip().split()
    if len(parts) != 3:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !upgrade <emote> <stat> <points>")

    emote_id, stat_key, pts_str = parts
    stat_key_l = stat_key.lower()
    if stat_key_l not in STAT_FIELD_MAP:
        return await cmd.chat.send_message(
            cmd.room.name, f"Invalid stat. Use one of: {', '.join(STAT_FIELD_MAP.keys())}"
        )
    stat_type = STAT_FIELD_MAP[stat_key_l]

    try:
        pts = int(pts_str)
        if pts <= 0:
            raise ValueError
    except ValueError:
        return await cmd.chat.send_message(cmd.room.name, "Points must be a positive integer.")

    p = world.players.get(user)
    if not p:
        return await cmd.chat.send_message(cmd.room.name, "You don't have any emotes.")
    p.emotes = [e for e in p.emotes if e.current_health > 0]
    world.save_data()

    em = find_emote_by_id_or_nick(p, emote_id)
    if not em:
        return await cmd.chat.send_message(cmd.room.name, f"You don't own an active emote named {emote_id}")

    max_pts = (em.level - 1) * 5  # strict cap even at/above max level
    used_pts = max_pts - em.status_points
    rem_pts = em.status_points

    if rem_pts < pts:
        return await cmd.chat.send_message(cmd.room.name, f"Not enough SP. You have {rem_pts:.0f} SP remaining.")
    if used_pts + pts > max_pts:
        can_spend = max_pts - used_pts
        return await cmd.chat.send_message(
            cmd.room.name,
            f"Upgrade exceeds per-level cap of {max_pts}. You can only spend {can_spend:.0f} more SP.",
        )

    delta = get_upgrade_value(stat_type, pts)
    em.apply_upgrade(stat_type, delta)
    em.status_points -= pts

    if stat_type == "health":
        old_max = em.base_health - delta
        ratio = em.current_health / old_max if old_max > 0 else 1.0
        em.current_health = em.base_health * ratio

    world.save_data()
    await cmd.chat.send_message(
        cmd.room.name,
        f"{user} upgraded {emote_display_name(em)} 's {stat_key.upper()} by {delta:.0f} "
        f"({pts} SP used, {em.status_points} SP remaining)",
    )


@ban_wrapper
async def emoteinfo_command(cmd: ChatCommand):
    """!emoteinfo <emote> — stats, SP usage, XP progress, buffs/debuffs."""
    user = cmd.user.name
    emote_id = cmd.parameter.strip()

    if emote_id in BANNED_WORDS:
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
    if not emote_id:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !emoteinfo <emote>")

    p = world.players.get(user)
    if not p or not p.emotes:
        return await cmd.chat.send_message(cmd.room.name, "You don't have any emotes baldYIKES")

    em = find_emote_by_id_or_nick(p, emote_id)
    if not em:
        return await cmd.chat.send_message(cmd.room.name, f"You don't own an emote named {emote_id}")

    current_xp = em.experience
    next_req = LEVEL_XP[em.level] if em.level < MAX_LEVEL else em.ascend_xp_req
    xp_msg = f"XP: {current_xp:.0f}/{next_req:.0f}"

    stats_msg = (
        f"{display_name_with_suffix(em)} (Lvl {em.level}, {em.tier}): "
        f"ATK {em.attack:.0f}, DEF {em.defense:.0f}, "
        f"HP {em.current_health:.0f}/{em.max_health:.0f}, HEAL {em.heal:.0f}, "
        f"Crit% {(em.crit_rate * 100):.0f}%"
    )

    sp_int = int(em.status_points)
    max_total = (em.level - 1) * 5
    used = max(0, max_total - sp_int)
    points_msg = f"Points: {used}/{max_total} used | SP: {sp_int} available"

    asc_msg = ""
    if em.level >= MAX_LEVEL:
        current_tier = em.tier.strip().upper()
        required_stacks = em.ASCEND_STACKS_REQ.get(current_tier)
        if required_stacks is None:  # final tier
            asc_msg = "You are already giga and cannot ascend further beyond"
        else:
            asc_msg = (
                f"Stacks: {em.extra_stacks}/{required_stacks} to ascend | "
                f"Next ascend XP: {em.ascend_xp_req:.0f}"
            )

    debuffs = [DEBUFF_DISPLAY_NAMES.get(key, key) for key, active in em.debuffs.items() if active]
    buffs = [BUFF_DISPLAY_NAMES.get(key, key) for key, active in em.buffs.items() if active]

    status_effects = []
    if debuffs:
        status_effects.append("Debuffs: " + ", ".join(debuffs))
    if buffs:
        status_effects.append("Buffs: " + ", ".join(buffs))

    parts = [stats_msg, xp_msg, points_msg]
    if asc_msg:
        parts.append(asc_msg)
    parts.extend(status_effects)
    await cmd.chat.send_message(cmd.room.name, " | ".join(parts))


# ── Potions ──────────────────────────────────────────────────────────────

POTION_MAP = {"eeel": "EEEL", "greedy": "Greedy", "berserk": "Berserk", "wisdom": "Wisdom", "respec": "Respec"}


@ban_wrapper
async def usepotion_command(cmd: ChatCommand):
    """!usepotion <type> <emote> [quantity if greedy]"""
    user_key = cmd.user.name.lower()
    p = world.players.get(user_key)
    parts = cmd.parameter.split()
    if len(parts) < 2:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !usepotion <type> <emote> [quantity if greedy]")

    typ = parts[0].lower()
    eid = parts[1].lower()
    qty = 1
    if typ == "greedy" and len(parts) >= 3:
        try:
            qty = int(parts[2])
            if qty <= 0:
                raise ValueError
        except ValueError:
            return await cmd.chat.send_message(cmd.room.name, "Quantity must be a positive integer.")

    if not p or p.potion_points < qty:
        return await cmd.chat.send_message(cmd.room.name, "Not enough potion points.")

    em = find_emote_by_id_or_nick(p, eid)
    if not em:
        return await cmd.chat.send_message(cmd.room.name, "You don't own that emote.")

    if typ not in POTION_MAP:
        return await cmd.chat.send_message(cmd.room.name, "Invalid potion. Try EEEL, Greedy, Berserk, Wisdom or Respec.")

    p.potion_points -= qty

    cap_message = ""
    if typ == "eeel":
        em.current_health = min(em.max_health, em.current_health + em.max_health * 0.2 * qty)

    elif typ == "greedy":
        # Crit from temporary buffs doesn't count toward the 50% base cap
        buff_crit_bonus = sum(
            buff_data.get("crit_rate", 0.0)
            for buff_name, buff_data in em.buffs.items()
            if buff_name == "allegations_fortune"
        )
        crit_base = em.crit_rate - buff_crit_bonus

        if crit_base >= 0.5:
            p.potion_points += qty
            return await cmd.chat.send_message(cmd.room.name, "Can't use Greedy: critical is already at 50%")

        max_possible_increase = 0.5 - crit_base
        actual_increase = min(0.015 * qty, max_possible_increase)

        if actual_increase < 0.015 * qty:
            actual_qty = max(1, int(actual_increase / 0.015))
            p.potion_points += qty - actual_qty
            qty = actual_qty
            cap_message = " (capped at 50%)"

        em.crit_bonus += actual_increase

    elif typ == "berserk":
        if em.berserk:
            p.potion_points += qty
            return await cmd.chat.send_message(cmd.room.name, f"{em.emote_id} already has Berserk.")
        em.berserk = True
        em.current_health *= 0.5

    elif typ == "wisdom":
        if em.wisdom:
            p.potion_points += qty
            return await cmd.chat.send_message(cmd.room.name, f"{em.emote_id} already has Wisdom.")
        em.wisdom = True

    else:  # respec
        em._reset_status_points_and_stats(force=True)
        em.current_health = min(em.current_health, em.max_health)

    world.save_data()
    logging.info(
        f"{POTION_MAP[typ]}{' x' + str(qty) if typ == 'greedy' and qty > 1 else ''} "
        f"used on {display_name_with_suffix(em)}{cap_message}"
    )


# ── Ascension / rerolls / pity ───────────────────────────────────────────


@ban_wrapper
async def ascend_command(cmd: ChatCommand):
    """!ascend <emote> — ascend past max level (requires XP and stacks)."""
    user = cmd.user.name
    eid = cmd.parameter.strip()
    if not eid:
        return await cmd.chat.send_message(cmd.room.name, "Specify an emote to ascend.")

    p = world.players.get(user)
    if not p:
        return await cmd.chat.send_message(cmd.room.name, "You have no emotes. Try using !starter")

    em = next((e for e in p.emotes if e.emote_id == eid), None)
    if not em:
        return await cmd.chat.send_message(cmd.room.name, f"You don't own {eid}")

    if not em.can_ascend():
        return await cmd.chat.send_message(cmd.room.name, f"{eid} cannot ascend. Requirements not met.")

    try:
        em.ascend(player=p)
        world.save_data()
        for emote in p.emotes + p.backpack_emotes:
            emote.fix_breeding_stats()

        if em.tier == "SSS":
            return await cmd.chat.send_message(
                cmd.room.name, f"{user}'s {eid} ascended to level {em.level}, now tier {em.tier}! "
            )
        return await cmd.chat.send_message(
            cmd.room.name,
            f"{user}'s {eid} ascended to level {em.level}, now tier {em.tier}! "
            f"Next ascend needs {em.ascend_xp_req} XP.",
        )
    except ValueError as e:
        return await cmd.chat.send_message(cmd.room.name, str(e))


PITY_THRESHOLDS = {"P": 10, "F": 10, "D": 10, "B": 10, "A": 10, "S": 10, "SS": 10, "SSS": 10}
REROLL_COST = 5


@ban_wrapper
async def randomize_emote_command(cmd: ChatCommand):
    """!randomizeemote <emote> [max] — reroll into another emote of the same tier.

    Costs 5 PP per roll; every roll advances the tier's pity counter, which
    grants a Pity Coin at the threshold.
    """
    user = cmd.user.name
    p = world.players.get(user)
    if not p:
        return await cmd.chat.send_message(cmd.room.name, "You have no emotes to randomize.")

    if not cmd.parameter:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !randomizeemote <emote> [max]")

    parts = cmd.parameter.split()
    target_id = parts[0]
    run_max = len(parts) > 1 and parts[1].lower() == "max"

    target = find_emote_by_id_or_nick(p, target_id)
    if not target:
        return await cmd.chat.send_message(cmd.room.name, f"You don't own an emote named {target_id}")

    if p.potion_points < REROLL_COST:
        return await cmd.chat.send_message(cmd.room.name, "You need at least 5 potion points to randomize an emote.")

    if p.pity_coins.get(target.tier, 0) > 0:
        return await cmd.chat.send_message(
            cmd.room.name,
            f"{user}, you already have a Pity Coin for tier {target.tier}. "
            "Use it first with !pity <emote> before rolling again.",
        )

    eligible = [e for e in ALL_SPAWNABLE if e["tier"] == target.tier and e["emote_id"] != target.emote_id]
    if not eligible:
        return await cmd.chat.send_message(cmd.room.name, "No other emotes of that tier are available right now.")

    # remove original once
    if target in p.emotes:
        p.emotes.remove(target)
    elif target in p.backpack_emotes:
        p.backpack_emotes.remove(target)

    threshold = PITY_THRESHOLDS.get(target.tier, 15)
    pity_count = p.pity_counters.get(target.tier, 0)

    obtained: list[EmoteStat] = []
    last_emote: EmoteStat | None = None

    while True:
        if p.potion_points < REROLL_COST:
            if run_max and last_emote:
                p.emotes.append(last_emote)
                world.save_data()
                return await cmd.chat.send_message(
                    cmd.room.name,
                    f"{user} ran out of potion points! You received {last_emote.emote_id} , "
                    f"currently {p.pity_counters[target.tier]}/{threshold} toward a pity coin for tier {target.tier}.",
                )
            return await cmd.chat.send_message(cmd.room.name, "You don't have enough potion points!")

        p.potion_points -= REROLL_COST
        pity_count += 1
        p.pity_counters[target.tier] = pity_count

        if pity_count >= threshold:
            p.pity_counters[target.tier] = 0
            p.pity_coins[target.tier] = p.pity_coins.get(target.tier, 0) + 1
            world.save_data()
            return await cmd.chat.send_message(
                cmd.room.name,
                f"{user} reached {threshold} rerolls for tier {target.tier}! "
                f"Instead of a new emote, you earned a Pity Coin 🎟️",
            )

        owned_ids = {e.emote_id for e in p.emotes + p.backpack_emotes + obtained}
        unique_pool = [e for e in eligible if e["emote_id"] not in owned_ids]

        if unique_pool:
            choice = random.choice(unique_pool)
            rolled_id = choice["emote_id"]

            existing = next((e for e in p.emotes + p.backpack_emotes if e.emote_id == rolled_id), None)
            if existing:
                if existing.level >= MAX_LEVEL:
                    existing.extra_stacks += 1
                    p.pity_counters[target.tier] = pity_count
                    world.save_data()
                    return await cmd.chat.send_message(
                        cmd.room.name,
                        f"{user} rolled {rolled_id} but already has it at level {MAX_LEVEL}! "
                        f"Added 1 ascend stack (now {existing.extra_stacks}) Clap",
                    )
                p.potion_points += REROLL_COST
                p.pity_counters[target.tier] = pity_count
                world.save_data()
                return await cmd.chat.send_message(
                    cmd.room.name,
                    f"{user} rolled {rolled_id} but already owns it. Received +5 potion point instead!",
                )

            new_emote = EmoteStat(rolled_id, choice["tier"])
            obtained.append(new_emote)
            last_emote = new_emote
        else:
            last_emote = None  # no unique emotes left → just grind pity

        if not run_max:
            if last_emote:
                p.emotes.append(last_emote)
                p.pity_counters[target.tier] = pity_count
                world.save_data()
                return await cmd.chat.send_message(
                    cmd.room.name, f"{user} rolled... {target.emote_id} ➡️ {last_emote.emote_id}"
                )
            p.pity_counters[target.tier] = pity_count
            world.save_data()
            return await cmd.chat.send_message(
                cmd.room.name,
                f"{user} tried rerolling {target.emote_id} but already owns every emote of tier {target.tier}! "
                f"You are now {pity_count}/{threshold} toward a pity coin.",
            )


@ban_wrapper
async def pity_command(cmd: ChatCommand):
    """!pity <emote> — spend a Pity Coin for a guaranteed emote of its tier."""
    user = cmd.user.name
    p = world.players.get(user)
    if not p:
        return await cmd.chat.send_message(cmd.room.name, "You have no emotes.")

    if not cmd.parameter:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !pity <emote>")

    requested_id = cmd.parameter.strip()

    owned = next(
        (e for e in p.emotes + p.backpack_emotes if e.emote_id.lower() == requested_id.lower()), None
    )
    if owned:
        tier = owned.tier  # use ascended tier
    else:
        choice = next((e for e in ALL_SPAWNABLE if e["emote_id"].lower() == requested_id.lower()), None)
        if not choice:
            return await cmd.chat.send_message(cmd.room.name, f"Emote {requested_id} does not exist.")
        tier = choice["tier"]

    tier = tier.strip().upper()
    # P/F/D emotes use the S-tier pity coin
    coin_tier = "S" if tier in ("P", "F", "D", "S") else tier

    if p.pity_coins.get(coin_tier, 0) <= 0:
        return await cmd.chat.send_message(cmd.room.name, f"{user}, you don't have a Pity Coin for tier {coin_tier}.")

    p.pity_coins[coin_tier] -= 1
    if p.pity_coins[coin_tier] <= 0:
        del p.pity_coins[coin_tier]

    if owned:
        if owned.level >= MAX_LEVEL:
            owned.extra_stacks += 1
            world.save_data()
            return await cmd.chat.send_message(
                cmd.room.name,
                f"{user} used a {coin_tier}-tier Pity Coin on {owned.emote_id} , "
                f"but already has it at level {MAX_LEVEL}! Added 1 ascend stack instead.",
            )
        p.potion_points += 5
        world.save_data()
        return await cmd.chat.send_message(
            cmd.room.name,
            f"{user} used a {coin_tier}-tier Pity Coin on {owned.emote_id}, "
            f"but already owns it. Received +5 potion points instead!",
        )

    choice = next((e for e in ALL_SPAWNABLE if e["emote_id"].lower() == requested_id.lower()), None)
    final_emote_id = choice["emote_id"]

    p.emotes.append(EmoteStat(final_emote_id, tier))
    world.save_data()
    await cmd.chat.send_message(
        cmd.room.name, f"{user} used a {coin_tier}-tier Pity Coin and received... {final_emote_id}"
    )


# ── Backpack / storage ───────────────────────────────────────────────────

BACKPACK_LIMIT = 8
ACTIVE_LIMIT = 3


@ban_wrapper
async def backpack_command(cmd: ChatCommand):
    """!backpack — inventory, pity coins and stored emotes."""
    user = cmd.user.name
    player = world.players.get(user)
    if not player:
        return await cmd.chat.send_message(cmd.room.name, "You have no account yet! Try using !starter")

    sections = []

    valid_items = {it: q for it, q in player.items.items() if q > 0}
    sections.append(
        "Items: " + (", ".join(f"{it}: {q}" for it, q in valid_items.items()) if valid_items else "none")
    )

    valid_pity = {tier: n for tier, n in player.pity_coins.items() if n > 0}
    if valid_pity:
        sections.append("Pity Coins: " + ", ".join(f"{tier}: {n}" for tier, n in valid_pity.items()))

    if player.backpack_emotes:
        sections.append("Emotes: " + " , ".join(e.emote_id for e in player.backpack_emotes))
    else:
        sections.append("Emotes: none")

    await cmd.chat.send_message(cmd.room.name, " | ".join(sections))


@ban_wrapper
async def storeemote_command(cmd: ChatCommand):
    """!store <emote> — stash an active emote in the backpack."""
    user = cmd.user.name
    emote_id = cmd.parameter.strip()
    player = world.players.get(user)
    if not player:
        return await cmd.chat.send_message(cmd.room.name, "You have no account yet! Try using !starter")

    if emote_id in BANNED_WORDS:
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    emote_obj = find_emote_by_id_or_nick(player, emote_id)
    if not emote_obj:
        return await cmd.chat.send_message(cmd.room.name, f"You don't own {emote_id}")
    if any(e.emote_id == emote_id for e in player.backpack_emotes):
        return await cmd.chat.send_message(cmd.room.name, f"{emote_id} already in backpack.")
    if len(player.backpack_emotes) >= BACKPACK_LIMIT:
        return await cmd.chat.send_message(cmd.room.name, f"Your backpack is full (max {BACKPACK_LIMIT}).")

    player.emotes.remove(emote_obj)
    player.backpack_emotes.append(emote_obj)
    world.save_data()
    await cmd.chat.send_message(cmd.room.name, f"{emote_id} stored in your balls.")


@ban_wrapper
async def removeemote_command(cmd: ChatCommand):
    """!remove <emote> — restore a backpack emote to active slots."""
    user = cmd.user.name
    emote_id = cmd.parameter.strip()
    player = world.players.get(user)
    if not player:
        return await cmd.chat.send_message(cmd.room.name, "You have no account yet! Try using !starter")

    if emote_id in BANNED_WORDS:
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    emote_obj = find_emote_by_id_or_nick(player, emote_id)
    if not emote_obj:
        return await cmd.chat.send_message(cmd.room.name, f"{emote_id} is not in your backpack.")

    if len(player.emotes) >= ACTIVE_LIMIT:
        return await cmd.chat.send_message(cmd.room.name, f"You already have {ACTIVE_LIMIT} active emotes.")

    player.backpack_emotes.remove(emote_obj)
    player.emotes.append(emote_obj)
    world.save_data()
    await cmd.chat.send_message(cmd.room.name, f"{emote_id} removed from your balls and restored to active slots.")


@ban_wrapper
async def swapemote_command(cmd: ChatCommand):
    """!swapemote <active_emote> <backpack_emote> — direct swap."""
    user = cmd.user.name
    player = world.players.get(user)
    if not player:
        return await cmd.chat.send_message(cmd.room.name, "You have no account yet! Try using !starter")

    params = cmd.parameter.strip().split()
    if len(params) != 2:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !swapemote <active_emote> <backpack_emote>")

    active_emote_id, backpack_emote_id = params

    if active_emote_id in BANNED_WORDS or backpack_emote_id in BANNED_WORDS:
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    all_valid_emotes = {e["emote_id"] for e in ALL_SPAWNABLE + BREED_ONLY}
    if active_emote_id not in all_valid_emotes:
        return await cmd.chat.send_message(cmd.room.name, f"{active_emote_id} is not a valid emote.")
    if backpack_emote_id not in all_valid_emotes:
        return await cmd.chat.send_message(cmd.room.name, f"{backpack_emote_id} is not a valid emote.")

    active_emote_obj = find_emote_by_id_or_nick(player, active_emote_id)
    if not active_emote_obj or active_emote_obj not in player.emotes:
        return await cmd.chat.send_message(cmd.room.name, f"{active_emote_id} is not in your active emotes.")

    backpack_emote_obj = find_emote_by_id_or_nick(player, backpack_emote_id)
    if not backpack_emote_obj or backpack_emote_obj not in player.backpack_emotes:
        return await cmd.chat.send_message(cmd.room.name, f"{backpack_emote_id} is not in your backpack.")

    player.emotes.remove(active_emote_obj)
    player.backpack_emotes.remove(backpack_emote_obj)
    player.emotes.append(backpack_emote_obj)
    player.backpack_emotes.append(active_emote_obj)

    world.save_data()
    await cmd.chat.send_message(
        cmd.room.name, f"Swapped {active_emote_obj.emote_id} (active) ↔ {backpack_emote_obj.emote_id} (backpack)"
    )


# ── Release / nickname / starter / fixstats ──────────────────────────────


@ban_wrapper
async def release_command(cmd: ChatCommand):
    """!release <emotes...> — release owned emotes (with protection checks)."""
    user = cmd.user.name
    parts = [p.strip() for p in cmd.parameter.split() if p.strip()]

    if not parts:
        return await cmd.chat.send_message(cmd.room.name, "Specify at least one emote to release.")

    player = world.players.get(user)
    if not player or (not player.emotes and not player.backpack_emotes):
        return await cmd.chat.send_message(cmd.room.name, "You have no emotes to release.")

    emotes_to_release = []
    for emote_input in parts:
        emote = find_emote_by_id_or_nick(player, emote_input)
        if emote:
            if is_protected_interaction(user, emote):
                return await cmd.chat.send_message(cmd.room.name, "No, i don't think i will do that Stare")
            emotes_to_release.append(emote)

    if not emotes_to_release:
        return await cmd.chat.send_message(cmd.room.name, "No matching emotes to release.")

    released_names = []
    for emote in emotes_to_release:
        if emote in player.emotes:
            player.emotes.remove(emote)
        elif emote in player.backpack_emotes:
            player.backpack_emotes.remove(emote)
        released_names.append(emote_display_name(emote))

    world.save_data()
    await cmd.chat.send_message(cmd.room.name, f"Released: {', '.join(released_names)} ... o7")


async def nickname_command(cmd: ChatCommand):
    """!nickname <emote> <nickname> — name a level 5+ emote ('-' removes)."""
    args = cmd.parameter.strip().split()
    if len(args) < 2:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !nickname <emote> <nickname>")

    emote_id, nickname = args[0], " ".join(args[1:])
    player = world.players.get(cmd.user.name)
    if not player:
        return await cmd.chat.send_message(cmd.room.name, "You have no account. Try using !starter")

    target = find_emote_by_id_or_nick(player, emote_id)
    if not target:
        return await cmd.chat.send_message(cmd.room.name, "You don't have this emote.")

    if target.level < 5:
        return await cmd.chat.send_message(cmd.room.name, "Only level 5+ emotes can be nicknamed.")

    if nickname.strip() == "-":
        target.nickname = ""
        world.save_data()
        return await cmd.chat.send_message(cmd.room.name, f"{target.emote_id} nickname removed.")

    is_valid, error_msg = is_valid_nickname(nickname)
    if not is_valid:
        return await cmd.chat.send_message(cmd.room.name, error_msg)

    if nickname_is_already_used(nickname, world.players):
        return await cmd.chat.send_message(cmd.room.name, "That nickname is already used.")

    nickname_lower = nickname.lower()
    for banned_word in BANNED_WORDS:
        if banned_word.lower() in nickname_lower:
            return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
    for pattern in BANNABLE_REGEX_PATTERNS:
        if re.search(pattern, nickname, re.IGNORECASE):
            return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    target.nickname = nickname
    world.save_data()
    await cmd.chat.send_message(cmd.room.name, f"{target.emote_id} is now nicknamed {nickname}!")


async def starter_command(cmd: ChatCommand):
    """!starter — claim a random A-tier emote (max 2 uses, only when broke)."""
    username = cmd.user.name
    user = world.players.get(username)
    if not user:
        user = Player(username)
        world.players[username] = user

    if user.starter_uses == 0 and (len(user.emotes) > 0 or len(user.backpack_emotes) > 0):
        return await cmd.chat.send_message(cmd.room.name, f"{username}, you already have an emote!")

    if user.starter_uses >= 2:
        return await cmd.chat.send_message(
            cmd.room.name, f"{username}, you've already used !starter the maximum 2 times."
        )

    a_emotes = [e for e in ALL_SPAWNABLE if e["tier"].strip().upper() == "A"]
    if not a_emotes:
        return await cmd.chat.send_message(cmd.room.name, "No A-tier emotes are available.")

    chosen = random.choice(a_emotes)
    user.emotes.append(EmoteStat(emote_id=chosen["emote_id"], tier="A"))
    user.starter_uses += 1
    world.save_data()

    return await cmd.chat.send_message(
        cmd.room.name,
        f"{username}, you received {chosen['emote_id']} (Tier A) from !starter! "
        f"{2 - user.starter_uses} use remaining.",
    )


async def cmd_fixstats(cmd: ChatCommand):
    """!fixstats — repair any emotes whose stats fell below the expected curve."""
    username = cmd.user.name
    user = world.players.get(username)
    if not user:
        return await cmd.chat.send_message(cmd.room.name, f"{username}, you are not registered.")

    fixed_emotes = []
    for emote in user.emotes + user.backpack_emotes:
        if emote.fix_breeding_stats():
            fixed_emotes.append(f"{emote.emote_id} ({emote.tier})")

    if fixed_emotes:
        await cmd.chat.send_message(
            cmd.room.name,
            f"{username}, fixed {len(fixed_emotes)} emote(s) with bugged stats: {', '.join(fixed_emotes)}",
        )


# ── Held items ───────────────────────────────────────────────────────────


def _resolve_held_emote(player: Player, emote_id: str) -> EmoteStat | None:
    target = next((e for e in player.emotes + player.backpack_emotes if e.emote_id == emote_id), None)
    if not target:
        target = next(
            (
                e
                for e in player.emotes + player.backpack_emotes
                if e.nickname and e.nickname.lower() == emote_id.lower()
            ),
            None,
        )
    return target


@ban_wrapper
async def cmd_hold(cmd: ChatCommand):
    """!hold <emote> <item> — give an item to an emote."""
    world.load_data()
    username = cmd.user.name
    if username not in world.players:
        return

    parts = cmd.parameter.strip().split()
    if len(parts) != 2:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !hold <emote> <item>")

    emote_id, item_name = parts
    player = world.players[username]
    item_name = item_name.capitalize()

    if player.items.get(item_name, 0) <= 0:
        return await cmd.chat.send_message(cmd.room.name, f"{username} you don't have any {item_name}!")

    target_emote = _resolve_held_emote(player, emote_id)
    if not target_emote:
        return await cmd.chat.send_message(cmd.room.name, f"{username} emote {emote_id} not found!")

    current_held = target_emote.held_items.get(item_name, 0)
    player.items[item_name] -= 1
    if player.items[item_name] == 0:
        del player.items[item_name]
    target_emote.held_items[item_name] = current_held + 1

    world.save_data()
    await cmd.chat.send_message(
        cmd.room.name, f"{username} {emote_id} is now holding {target_emote.held_items[item_name]}x {item_name}!"
    )


@ban_wrapper
async def cmd_unhold(cmd: ChatCommand):
    """!unhold <emote> <item> — return a held item to the inventory."""
    world.load_data()
    username = cmd.user.name
    if username not in world.players:
        return

    parts = cmd.parameter.strip().split()
    if len(parts) != 2:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !unhold <emote> <item>")

    emote_id, item_name = parts
    player = world.players[username]
    item_name = item_name.capitalize()

    target_emote = _resolve_held_emote(player, emote_id)
    if not target_emote:
        return await cmd.chat.send_message(cmd.room.name, f"{username} emote {emote_id} not found!")

    if target_emote.held_items.get(item_name, 0) <= 0:
        return await cmd.chat.send_message(cmd.room.name, f"{username} {emote_id} is not holding any {item_name}!")

    target_emote.held_items[item_name] -= 1
    if target_emote.held_items[item_name] == 0:
        del target_emote.held_items[item_name]
    player.items[item_name] = player.items.get(item_name, 0) + 1

    world.save_data()

    remaining = target_emote.held_items.get(item_name, 0)
    if remaining > 0:
        await cmd.chat.send_message(
            cmd.room.name,
            f"{username} returned 1x {item_name} to your inventory. {emote_id} still holding {remaining}x {item_name}.",
        )
    else:
        await cmd.chat.send_message(
            cmd.room.name,
            f"{username} returned 1x {item_name} to your inventory. {emote_id} is no longer holding {item_name}.",
        )


@ban_wrapper
async def cmd_holding(cmd: ChatCommand):
    """!holding [emote] — list held items."""
    world.load_data()
    username = cmd.user.name
    if username not in world.players:
        return await cmd.chat.send_message(cmd.room.name, "You are not registered!")

    player = world.players[username]
    parts = cmd.parameter.strip().split()

    if len(parts) == 0:
        all_held = {e.emote_id: e.held_items for e in player.emotes + player.backpack_emotes if e.held_items}
        if not all_held:
            return await cmd.chat.send_message(cmd.room.name, f"{username} none of your emotes are holding items.")
        held_descriptions = [
            f"{emote_id} : {', '.join(f'{c}x {i}' for i, c in items.items())}"
            for emote_id, items in all_held.items()
        ]
        await cmd.chat.send_message(cmd.room.name, f"{username} held items: {' | '.join(held_descriptions)}")
    elif len(parts) == 1:
        emote_id = parts[0]
        target_emote = _resolve_held_emote(player, emote_id)
        if not target_emote:
            return await cmd.chat.send_message(cmd.room.name, f"{username} emote {emote_id} not found!")
        if not target_emote.held_items:
            return await cmd.chat.send_message(cmd.room.name, f"{username} {emote_id} is not holding any items.")
        item_list = [f"{count}x {item}" for item, count in target_emote.held_items.items()]
        await cmd.chat.send_message(cmd.room.name, f"{username} {emote_id} is holding: {', '.join(item_list)}")
    else:
        await cmd.chat.send_message(cmd.room.name, "Usage: !holding <emote>")


# ── Admin roster commands ────────────────────────────────────────────────


async def addemote_command(cmd: ChatCommand):
    """!giveemote <user> <emote> [level] — grant an emote (god only)."""
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return

    parts = cmd.parameter.split()
    if len(parts) < 2 or len(parts) > 3:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !giveemote <user> <emote> [level]")

    user_input = parts[0]
    user_key = user_input.lower()
    eid = parts[1]

    lvl = 1
    if len(parts) >= 3:
        try:
            maybe_lvl = int(parts[2])
            if 1 <= maybe_lvl <= MAX_LEVEL:
                lvl = maybe_lvl
        except ValueError:
            pass

    emote_in_pool = next((e for e in ALL_SPAWNABLE if e["emote_id"].lower() == eid.lower()), None)
    if not emote_in_pool:
        available_emotes = " , ".join(e["emote_id"] for e in ALL_SPAWNABLE[:5]) + "..."
        return await cmd.chat.send_message(
            cmd.room.name, f"Emote {eid} is not in the spawn pool. Valid emotes: {available_emotes} MAAAAN"
        )

    tier = emote_in_pool["tier"]
    p = world.players.setdefault(user_key, Player(user_key))

    if any(e.emote_id.lower() == eid.lower() for e in p.emotes):
        return await cmd.chat.send_message(cmd.room.name, f"{user_input} already owns {eid}")

    em = EmoteStat(eid, tier)
    em.level = lvl
    em.current_health = em.max_health

    p.emotes.append(em)
    world.save_data()
    await cmd.chat.send_message(cmd.room.name, f"GivePLZ Added {eid} (Lv {lvl}, Tier: {tier}) to {user_input}")


async def killemote_command(cmd: ChatCommand):
    """!killemote <username> <emote> — remove an emote from a player (god only)."""
    room = cmd.room.name
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return

    parts = cmd.parameter.strip().split()
    if len(parts) != 2:
        return await cmd.chat.send_message(room, "Usage: !killemote <username> <emote>")

    target_name, eid = parts
    p = world.players.get(target_name.lower())
    if not p:
        return await cmd.chat.send_message(room, f"User {target_name} not found.")

    emote_obj = find_emote_by_id_or_nick(p, eid)
    if not emote_obj:
        return await cmd.chat.send_message(room, f"{target_name} does not own {eid}")

    emote_removed = False
    if emote_obj in p.emotes:
        p.emotes.remove(emote_obj)
        emote_removed = True
    if emote_obj in p.backpack_emotes:
        p.backpack_emotes.remove(emote_obj)
        emote_removed = True
    if not emote_removed:
        return logging.error(f"Error: Could not locate {eid} in {target_name}'s collection")

    if eid not in p.dead_emotes:
        p.dead_emotes.append(eid)

    world.save_data()
    await cmd.chat.send_message(room, f"Mistycklol killed {target_name}'s {eid} BLAAP Looking")


async def alter_command(cmd: ChatCommand):
    """!alter <username> <field> <+/-value> — edit player fields (god only)."""
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    parts = cmd.parameter.split()
    if len(parts) != 3:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !alter <username> <field> <+/-value>")

    target, field, delta_str = parts
    try:
        delta = int(delta_str)
    except ValueError:
        return await cmd.chat.send_message(cmd.room.name, "Delta must be an integer, e.g. +5 or -2.")

    target = target.lower()
    player = world.players.get(target)
    if not player:
        return await cmd.chat.send_message(cmd.room.name, f"Player {target} not found.")

    if field == "pp":
        new = max(0, player.potion_points + delta)
        player.potion_points = new
        response = f"{target}'s potion_points set to {new}."
    elif field in ("skip_spawn", "skip_spawns"):
        new = max(0, player.skip_spawns + delta)
        player.skip_spawns = new
        response = f"{target}'s skip_spawns set to {new}."
    elif field.endswith("_head"):
        head_key = field[:-5].replace("_", " ").title()
        new = max(0, player.heads.get(head_key, 0) + delta)
        player.heads[head_key] = new
        response = f"{target} has {new} {head_key} heads."
    elif isinstance(player.items, dict):
        new = max(0, player.items.get(field, 0) + delta)
        player.items[field] = new
        response = f"{target} now has {new}x {field}."
    else:
        if hasattr(player, field) and isinstance(getattr(player, field), (int, float)):
            current = getattr(player, field)
            new = current + delta
            if isinstance(current, int):
                new = max(0, int(new))
            setattr(player, field, new)
            response = f"{target}'s {field} set to {new}."
        else:
            return await cmd.chat.send_message(cmd.room.name, f"Field {field} not found or not numeric.")

    world.save_data()
    await cmd.chat.send_message(cmd.room.name, response)


# ── Info / static commands ───────────────────────────────────────────────


async def forms_command(cmd: ChatCommand):
    await cmd.chat.send_message(
        cmd.room.name,
        "Please answer these questions if you want to help improve emotemon Okay https://forms.gle/hqEn1wbTe4DBL6Jy9",
    )


async def tutorial_command(cmd: ChatCommand):
    await cmd.chat.send_message(
        cmd.room.name,
        "Okay Here is the complete tutorial for Emotemon: https://paste.rs/ukYmi.md Questions? @Mistyсklol iAsk",
    )


async def patchnotes_command(cmd: ChatCommand):
    await cmd.chat.send_message(cmd.room.name, "v3.0.13 (14/10) Okay")


async def emotecommands(cmd: ChatCommand):
    commands_list = [
        "!capture", "!join", "!move", "!loot", "!rankemotes", "!rankmvp", "!swap", "!myemotes",
        "!deademotes", "!release", "!emotelist", "!emoteinfo", "!upgrade", "!tutorial", "!usepotion",
        "!myheads", "!ascend", "!patchnotes", "!randomizeemote", "!store", "!remove", "!nickname",
        "!market", "!buy", "!sell", "!hold", "!unhold", "!holding", "!summon", "!starter", "!fixstats",
        "!swapemote", "!pity",
    ]
    await cmd.chat.send_message(cmd.room, f"Available commands: {', '.join(commands_list)}")
