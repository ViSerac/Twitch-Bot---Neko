"""Boss battles: abilities, combat resolution, loot, and battle commands.

Battle state is module-level by design — only one boss battle runs at a time
(hourly loop or manual spawn), mirroring the original game's behavior.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

from twitchAPI.chat import Chat, ChatCommand

from neko.commands.emotemon import state, world
from neko.commands.emotemon.helpers import (
    find_active_emote_by_id_or_nick,
    truncate_message,
)
from neko.commands.emotemon.models import (
    BOSS_JOIN_WINDOW,
    Boss,
    EmoteStat,
    Player,
    process_xp,
)
from neko.config import settings
from neko.config.moderation import BANNED_WORDS
from neko.core.chat_filter import ban_wrapper
from neko.db.users import is_user_role

# ── Battle state ─────────────────────────────────────────────────────────

BOSS_JOIN_OPEN = False
MOVE_OPEN = False
ACTIVE_BOSS: Optional[str] = None

participants: Dict[str, EmoteStat] = {}
moves: Dict[str, str] = {}

VALID_MOVES = ["Cumblast", "Strong", "Weak", "Defend", "Parry", "Heal"]

# ── Boss definitions ─────────────────────────────────────────────────────

# boss_id -> (hp, attack, defense), ordered easiest to hardest
BOSS_STATS_DEF = {
    "C LI N T": (800, 30, 15),
    "Beer Box": (1000, 40, 20),
    "Hair Island": (1200, 70, 25),
    "Moon Lord": (1600, 90, 35),
    "Moonmoon": (2000, 120, 45),
    "Gas Stove": (2400, 130, 50),
    "_OW": (2600, 160, 55),
    "Allegations": (3200, 220, 65),
    "Fanaly": (3500, 300, 60),
    "Poop Killer": (4200, 360, 90),
    "MoonMoon_OW": (5000, 450, 80),
}

BOSS_DROP_TABLE: Dict[str, List[tuple]] = {
    "Hair Island": [("Strand of Hair", 0.05)],
    "Moonmoon": [("Breeding Permit", 0.05)],
    "MoonMoon_OW": [("Breeding Permit", 0.10)],
    "Fanaly": [("Balding Tear", 0.05)],
    "C LI N T": [("Believer Tear", 0.05)],
    "Gas Stove": [("Divorce Tear", 0.05)],
    "Beer Box": [("Nessie Scale", 0.05)],
}

LOOT_EMOTE_COMBOS = {
    "Breeding Permit": " ERPing Clap",
    "Strand of Hair": " Baldge Clap",
    "Balding Tear": " IHATEEVERYTHING Clap",
    "Divorce Tear": " MYEXWIFE Clap",
}

DEBUFF_DISPLAY_NAMES = {
    "beer_box": "Beer Box Curse",
    "Cumblasted": "Cumblasted",
}

BUFF_DISPLAY_NAMES = {
    "allegations_fortune": "Allegations Buff",
}

# ── Ability system ───────────────────────────────────────────────────────

BossAbilityHandler = Callable[
    [Boss, Dict[str, EmoteStat], List[Tuple[str, str, str, float, str]], List[str], List[Tuple[str, str]]],
    None,
]
OnDamageHandler = Callable[[Boss, EmoteStat, float], Optional[float]]
OnHitHandler = Callable[[Boss, str, EmoteStat, float, List[str]], float]


class BossAbilityManager:
    def __init__(self):
        self.on_damage_handlers: Dict[str, List[OnDamageHandler]] = defaultdict(list)
        self.on_hit_handlers: Dict[str, List[OnHitHandler]] = defaultdict(list)

    def register_on_damage(self, boss_id: str, fn: OnDamageHandler):
        self.on_damage_handlers[boss_id].append(fn)

    def register_on_hit(self, boss_id: str, fn: OnHitHandler):
        self.on_hit_handlers[boss_id].append(fn)

    def trigger_on_damage(self, boss: Boss, em: EmoteStat, taken: float) -> float:
        for fn in self.on_damage_handlers.get(boss.boss_id, []):
            modified = fn(boss, em, taken)
            if modified is not None:
                taken = modified
        return taken

    def trigger_on_hit(self, boss: Boss, user: str, em: EmoteStat, taken: float, msgs: List[str]) -> float:
        for fn in self.on_hit_handlers.get(boss.boss_id, []):
            taken = fn(boss, user, em, taken, msgs)
        return taken


mgr = BossAbilityManager()


def gas_stove_ability(boss, participants_, revived, msgs, dead):
    """On death: explode, dealing 150 damage to every living emote."""
    if boss.current_health > 0:
        return
    if boss.ability_processed:
        return
    boss.ability_processed = True

    explosion_damage = 150
    for user, em in list(participants_.items()):
        if em.current_health > 0:
            em.current_health = max(0.0, em.current_health - explosion_damage)
            if em.current_health <= 0:
                dead.append((user, em.emote_id))
                if user in world.players:
                    if em.emote_id not in world.players[user].dead_emotes:
                        world.players[user].dead_emotes.append(em.emote_id)
                    world.players[user].emotes = [
                        e for e in world.players[user].emotes
                        if e.emote_id != em.emote_id or e.current_health > 0
                    ]
                if boss.boss_id in world.boss_stats:
                    world.boss_stats[boss.boss_id]["emotes_killed"] += 1

    if participants_:
        msgs.append(f"GASLEAK Gas Stove exploded! Dealt {explosion_damage} damage to all emotes!")


def beer_box_on_battle_end(boss, participants_, revived, msgs, dead):
    """Curse all emotes with a taunt debuff (once per boss instance)."""
    if not boss.debuffs.get("beer_box_cursed", False):
        boss.debuffs["beer_box_cursed"] = True
        for em in participants_.values():
            if not em.debuffs.get("beer_box", False):
                em.debuffs["beer_box"] = True
        msgs.append(
            "TAUNTED Beer Box curses all emotes. They are now carrying a taunting curse... "
            "pepoYELL SpeedR GRAB THE BEER BOX!!!"
        )


def moonmoon_on_damage(boss, em, taken):
    """Double damage against emotes carrying the Beer Box curse (consumes it)."""
    if em.debuffs.get("beer_box", False):
        em.debuffs.pop("beer_box", None)
        return taken * 2
    return None


def moonmoon_on_battle_end(boss, participants_, revived, msgs, dead):
    msgs.append("Moonmoon delivers an extra smash to emotes who carry the Beer Box curse DESKCHAN")


def allegations_on_battle_end(boss, participants_, revived, msgs, dead):
    """On defeat: 24h fortune buff for every surviving emote."""
    if boss.current_health <= 0 and not boss.ability_processed:
        boss.ability_processed = True
        expire = datetime.now() + timedelta(hours=24)
        for em in participants_.values():
            if em.current_health > 0:
                em.buffs["allegations_fortune"] = {
                    "expires": expire,
                    "crit_rate": 0.25,
                    "attack": 75,
                    "defense": 15,
                    "health": 250,
                    "heal": 50,
                    "xp_multiplier": 1.2,
                }
        msgs.append("For those who have beaten the allegations, a day of fortune shall be bestowed LIfe ")


def hair_island_on_battle_end(boss, participants_, revived, msgs, dead):
    """On defeat: 10% chance per survivor to loot a Strand of Hair."""
    if boss.current_health <= 0 and not boss.ability_processed:
        boss.ability_processed = True

        looters: List[str] = []
        for user, em in participants_.items():
            if em.current_health > 0 and random.random() < 0.10:
                player = world.players.get(user)
                if player:
                    player.items.setdefault("Strand of Hair", 0)
                    player.items["Strand of Hair"] += 1
                looters.append(user)

        if looters:
            if len(looters) == 1:
                names = looters[0]
            elif len(looters) == 2:
                names = f"{looters[0]} and {looters[1]}"
            else:
                names = ", ".join(looters[:-1]) + f", and {looters[-1]}"
            msgs.append(f"{names} looted a Strand of Hair Baldge Clap")


def moon_lord_on_hit(boss, user, em, taken, msgs):
    """10% chance to double damage; targets announced once at battle end."""
    if random.random() < 0.10:
        boss.boulder_targets = getattr(boss, "boulder_targets", [])
        boss.boulder_targets.append((user, em.emote_id))
        return taken * 2
    return taken


def moon_lord_on_battle_end(boss, participants_, revived, msgs, dead):
    targets = getattr(boss, "boulder_targets", [])
    if targets and not getattr(boss, "ability_processed", False):
        boss.ability_processed = True
        labels = {f"{u}'s {e} " for u, e in targets}

        def fmt(names: List[str]) -> str:
            if len(names) == 1:
                return names[0]
            if len(names) == 2:
                return f"{names[0]} and {names[1]}"
            return f"{', '.join(names[:-1])}, and {names[-1]}"

        msgs.append(
            f"Moon Boulder Impact! {fmt(sorted(labels))} were struck by Moon Lord's boulders this battle! BOULDER"
        )
        boss.boulder_targets.clear()


def format_targets(names: List[str]) -> str:
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} , and {names[1]}"
    return f"{' , '.join(names[:-1])} , and {names[-1]}"


def has_weed_protection(participants_: Dict[str, EmoteStat]) -> bool:
    """True if any emote (alive or dead) holds at least 1 Weed."""
    return any(em.held_items.get("Weed", 0) >= 1 for em in participants_.values())


def consume_weed_protection(participants_: Dict[str, EmoteStat], msgs: List[str]):
    """Consume 1 Weed from a single random holder; protects everyone."""
    candidates = [(user, em) for user, em in participants_.items() if em.held_items.get("Weed", 0) >= 1]
    if not candidates:
        return

    victim_user, victim_emote = random.choice(candidates)
    victim_emote.held_items["Weed"] -= 1
    if victim_emote.held_items["Weed"] <= 0:
        del victim_emote.held_items["Weed"]

    users_str = format_targets([victim_user])
    msgs.append(f"{users_str}'s Weed protected everyone from Poop Killer's deadly poop throw! moon2DODGE ")


def process_boss_abilities_early(boss, participants_, msgs) -> bool:
    """Abilities that run before death registration. True when blocked."""
    if boss.boss_id == "Poop Killer":
        return poop_killer_early_check(boss, participants_, msgs)
    return False


def poop_killer_early_check(boss, participants_, msgs) -> bool:
    if not participants_:
        return False
    if has_weed_protection(participants_):
        consume_weed_protection(participants_, msgs)
        return True
    return False


def poop_killer_on_battle_end(boss, participants_, revived, msgs, dead):
    """Kill one random living emote."""
    if not participants_:
        return

    alive_users = [(user, em) for user, em in participants_.items() if em.current_health > 0]
    if not alive_users:
        return

    victim_user, victim_emote = random.choice(alive_users)
    victim_emote.current_health = 0

    dead_key = (victim_user, victim_emote.emote_id)
    if dead_key not in dead:
        dead.append(dead_key)

    if victim_user in world.players:
        player = world.players[victim_user]
        if victim_emote.emote_id not in player.dead_emotes:
            player.dead_emotes.append(victim_emote.emote_id)
        player.emotes = [e for e in player.emotes if e is not victim_emote]

    if boss.boss_id in world.boss_stats:
        world.boss_stats[boss.boss_id].setdefault("emotes_killed", 0)
        world.boss_stats[boss.boss_id]["emotes_killed"] += 1

    boss.ability_processed = True
    msgs.append(f"{victim_user}'s {victim_emote.emote_id} ChocolateTime00 got pooped on by Poop Killer and died! PEWP")


BOSS_ABILITY_HANDLERS: Dict[str, List[BossAbilityHandler]] = {
    "Gas Stove": [gas_stove_ability],
    "Beer Box": [beer_box_on_battle_end],
    "Moonmoon": [moonmoon_on_battle_end],
    "Allegations": [allegations_on_battle_end],
    "Hair Island": [hair_island_on_battle_end],
    "Moon Lord": [moon_lord_on_battle_end],
    "Poop Killer": [poop_killer_on_battle_end],
}

mgr.register_on_damage("Moonmoon", moonmoon_on_damage)
mgr.register_on_hit("Moon Lord", moon_lord_on_hit)


def process_boss_abilities(boss, participants_, revived, msgs, dead):
    for handler in BOSS_ABILITY_HANDLERS.get(boss.boss_id, []):
        handler(boss, participants_, revived, msgs, dead)


# ── Combat math helpers ──────────────────────────────────────────────────


def parry_damage(boss_atk: float, DEF: float) -> float:
    """Counter damage when parry succeeds."""
    return boss_atk * (0.5 + DEF / (DEF + boss_atk) * 3)


def parry_success_chance(boss_atk: float, DEF: float) -> float:
    return DEF / (DEF + boss_atk**0.6)


def handle_cumblast(player: Player, emote: EmoteStat, boss: Boss) -> Optional[str]:
    """Resolve a Cumblast attempt: 10% chance to OHKO the boss.

    Always applies the 6h penalty debuff and 24h refractory period.
    Returns the kill message on OHKO, else None.
    """
    try:
        if emote.level < 5:
            return None
        if not player.can_use_cumblast():
            return None

        player_name = getattr(player, "username", None) or "<unknown>"
        emote_id = getattr(emote, "emote_id", None) or "emote"

        msg = None
        if random.random() < 0.10:
            boss.current_health = 0.0
            msg = f"{player_name}'s {emote_id} CUMBLASTED {boss.boss_id} to death! GOONED GlueTime00"

        try:
            emote.apply_cumblast_penalty()
        except Exception:
            logging.exception("apply_cumblast_penalty failed for %s/%s", player_name, emote_id)
        try:
            player.mark_cumblast_used()
        except Exception:
            logging.exception("mark_cumblast_used failed for %s", player_name)

        return truncate_message(msg) if msg else None

    except Exception:
        logging.exception("handle_cumblast unexpected error")
        return None


# ── Battle resolution ────────────────────────────────────────────────────


async def process_boss_battle(chat: Chat, target_chan: str, boss_id: str = None) -> bool:
    """Run a full boss battle. Returns True if the boss was defeated."""
    world.load_data()
    global BOSS_JOIN_OPEN, MOVE_OPEN, ACTIVE_BOSS

    # Weighted boss selection (easiest bosses more likely; MoonMoon_OW never natural)
    boss_list = list(BOSS_STATS_DEF.keys())
    num_bosses = len(boss_list)
    weights = [3.0 + (num_bosses - i) / 2 for i in range(num_bosses)]
    if "MoonMoon_OW" in boss_list:
        weights[boss_list.index("MoonMoon_OW")] = 0

    selected = boss_id if boss_id in BOSS_STATS_DEF else random.choices(boss_list, weights, k=1)[0]
    ACTIVE_BOSS = selected
    base_hp, base_atk, base_def = BOSS_STATS_DEF[selected]
    b = Boss(selected, base_hp, base_atk, base_def, [])

    # Restore or init boss HP
    prev = world.boss_remaining.get(b.boss_id, b.health)
    b.current_health = round(prev if prev > 0 else b.health, 1)
    world.boss_remaining[b.boss_id] = b.current_health
    boss_start_hp = b.current_health

    participants.clear()
    moves.clear()
    player_start_hp = {}

    stats = world.boss_stats.setdefault(b.boss_id, {})
    for k, v in {
        "times_attempted": 0,
        "times_defeated": 0,
        "emotes_killed": 0,
        "total_participants": 0,
        "total_damage": 0.0,
    }.items():
        stats.setdefault(k, v)
    stats["times_attempted"] += 1

    # ── Join phase ──
    BOSS_JOIN_OPEN = True
    if selected == "Allegations":
        join_msg = (
            f"/me peepoBox GIGA Boss {b.boss_id} appeared! Can you beat it?! HP: {b.current_health}/{b.health}. "
            f"!join <emote> <Cumblast|Strong|Weak|Defend|Parry|Heal> in {BOSS_JOIN_WINDOW}s!"
        )
    elif selected == "MoonMoon_OW":
        join_msg = (
            f"/me moon2M Lightning00 The God Gamer - MoonMoon_OW appears! "
            f"HP: {b.current_health:.0f}/{b.health:.0f}. "
            f"!join <emote> <Cumblast|Strong|Weak|Defend|Parry|Heal> in {BOSS_JOIN_WINDOW}s and prepare to DIE! moon2H"
        )
    else:
        join_msg = (
            f"/me peepoBox Boss {b.boss_id} appears! HP: {b.current_health}/{b.health}. "
            f"!join <emote> <Cumblast|Strong|Weak|Defend|Parry|Heal> in {BOSS_JOIN_WINDOW}s!"
        )

    await chat.send_message(target_chan, truncate_message(join_msg))
    await asyncio.sleep(BOSS_JOIN_WINDOW)
    BOSS_JOIN_OPEN = False

    if not participants:
        await chat.send_message(target_chan, "No challengers. :(")
        return False

    for u in participants:
        world.players.setdefault(u, Player(u))

    for u, em in participants.items():
        player_start_hp[u] = em.current_health

    # Participants summary grouped by move
    grouped: Dict[str, List[str]] = defaultdict(list)
    for user in participants:
        grouped[moves.get(user, "Defend")].append(user)
    parts = [
        f"{move_name} ({len(users)}x): {', '.join(users)}"
        for move_name in VALID_MOVES
        if (users := grouped.get(move_name))
    ]
    await chat.send_message(target_chan, truncate_message("Participants: " + ". ".join(parts) + "."))

    revived: list = []
    saved_list: list = []
    msgs: List[str] = []
    summary_msg = ""
    cumblast_msg = ""
    defeated = False

    try:
        # ── Combat resolution ──
        turn_sequence = sorted(participants.items(), key=lambda item: (item[1].level, item[1].attack))
        guard_reduction_total = 0.0
        total_heal = 0.0
        total_dmg = 0.0
        contributions: Dict[str, Dict[str, float]] = {}
        crit_flags: Dict[str, bool] = {}
        miss_flags: Dict[str, bool] = {}
        dead: List[tuple] = []

        defend_count = sum(1 for m in moves.values() if m == "Defend")
        group_def_mult = max(0.5, 1.0 - 0.1 * defend_count)

        for user, em in turn_sequence:
            mv = moves.get(user, "Defend").capitalize()
            is_crit = is_miss = False
            dmg = healed = 0.0
            parry_contrib = 0.0

            factor = {"Cumblast": 1.2, "Strong": 1.0, "Weak": 0.5, "Heal": 1.0, "Defend": 0.2, "Parry": 0.8}.get(mv, 0.2)
            boss_atk = b.base_attack * factor * group_def_mult

            if mv == "Defend":
                guard = b.base_attack * 0.1 * len(turn_sequence)
                guard_reduction_total += guard

            if mv == "Strong":
                if random.random() <= 0.1:
                    is_miss = True
                else:
                    dmg = em.attack * (2 if random.random() < em.crit_rate else 1)
                    is_crit = dmg > em.attack
            elif mv == "Weak":
                dmg = em.attack * 0.75 * (2 if random.random() < em.crit_rate else 1)
            elif mv == "Cumblast":
                cumblast_msg = handle_cumblast(world.players[user], em, b)
                if cumblast_msg:
                    msgs.append(cumblast_msg)
            elif mv == "Parry":
                boss_atk = b.base_attack  # raw attack for the parry check
                chance = parry_success_chance(boss_atk, em.defense)
                if random.random() <= chance:
                    dmg = parry_damage(boss_atk, em.defense)
                    if random.random() < em.crit_rate:
                        dmg *= 2
                        is_crit = True
                    taken = boss_atk * 0.5
                    parry_contrib = boss_atk - taken
                else:
                    dmg = 0.0
                    taken = boss_atk
                    parry_contrib = 0.0

                actual = min(dmg, b.current_health)
                b.current_health = max(0.0, b.current_health - dmg)
                em.current_health -= taken
                total_dmg += actual

                contributions.setdefault(user, {"damage": 0.0, "blocked": 0.0, "heal": 0.0, "parry": 0.0})
                contributions[user]["damage"] += actual
                contributions[user]["parry"] += parry_contrib
            elif mv == "Heal":
                is_crit = random.random() < em.crit_rate
                heal_amount = em.heal * (2.0 if is_crit else 1.0) * 1.5
                remaining_heal = heal_amount

                # Dead targets first, then living sorted by missing HP ratio
                dead_targets = [(u2, em2) for u2, em2 in participants.items() if em2.current_health <= 0]
                living_targets = sorted(
                    [(u2, em2) for u2, em2 in participants.items() if em2.current_health > 0],
                    key=lambda item: item[1].current_health / item[1].max_health,
                )
                heal_targets = dead_targets + living_targets

                revived_now = []
                for u2, em2 in heal_targets:
                    if remaining_heal <= 0:
                        break

                    if em2.current_health <= 0:
                        revive_amount = min(remaining_heal, max(1.0, em2.max_health * 0.10))
                        em2.current_health = max(0, em2.current_health) + revive_amount
                        if em2.current_health > em2.max_health:
                            em2.current_health = em2.max_health

                        remaining_heal -= revive_amount
                        total_heal += revive_amount
                        saved_list.append((u2, revive_amount))
                        revived_now.append((u2, em2.emote_id, user, revive_amount, participants[user].emote_id))

                        dead = [d for d in dead if d[0] != u2]
                        world.players[u2].dead_emotes = [
                            e for e in world.players[u2].dead_emotes if e != em2.emote_id
                        ]
                        if em2 not in world.players[u2].emotes and em2.current_health > 0:
                            world.players[u2].emotes.append(em2)
                    else:
                        max_missing = em2.max_health - em2.current_health
                        if max_missing <= 0:
                            continue
                        actual = min(remaining_heal, max_missing)
                        em2.current_health += actual
                        remaining_heal -= actual
                        total_heal += actual
                        if actual > 0:
                            saved_list.append((u2, actual))

                healed = heal_amount - remaining_heal
                if revived_now:
                    revived.extend(revived_now)

            # Damage taken by the emote
            defense_val = em.defense * (0.5 if mv == "Weak" else 1.0)
            if mv in ("Cumblast", "Strong", "Weak", "Heal"):
                taken = max(0.0, boss_atk - defense_val)
            elif mv != "Parry":
                taken = max(0.0, b.base_attack * 0.2 - em.defense) * 0.8 * group_def_mult
            taken = mgr.trigger_on_damage(b, em, taken)
            taken = mgr.trigger_on_hit(b, user, em, taken, msgs)
            blocked = max(0.0, boss_atk - taken)

            if mv != "Parry":
                actual = min(dmg, b.current_health)
                b.current_health = max(0.0, b.current_health - dmg)
                em.current_health -= taken
                total_dmg += actual

                contributions.setdefault(user, {"damage": 0.0, "blocked": 0.0, "heal": 0.0, "parry": 0.0})
                contributions[user]["damage"] += actual
                contributions[user]["heal"] += healed
                contributions[user]["blocked"] += blocked
            else:
                contributions[user]["heal"] += healed

            crit_flags[user] = is_crit
            miss_flags[user] = is_miss

            if em.current_health <= 0:
                dead.append((user, em.emote_id))
                world.players[user].dead_emotes.append(em.emote_id)
                world.players[user].emotes = [e for e in world.players[user].emotes if e.current_health > 0]
                stats["emotes_killed"] += 1

        if saved_list or guard_reduction_total or total_heal or revived:
            msgs = []
            if revived:
                revives_by_healer: dict = {}
                for target_user, emote_id, healer_user, heal_amt, healer_emote in revived:
                    revives_by_healer.setdefault((healer_user, healer_emote), []).append(
                        (target_user, emote_id, heal_amt)
                    )
                all_revive_descriptions = [
                    f"{healer_user}'s {healer_emote} revived: "
                    + ", ".join(f"{user}'s {emote} (+{amt:.0f})" for user, emote, amt in targets)
                    for (healer_user, healer_emote), targets in revives_by_healer.items()
                ]
                if all_revive_descriptions:
                    msgs.append("AngelThump " + " | ".join(all_revive_descriptions))
                    revived.clear()

            if guard_reduction_total:
                msgs.append(f"Guard reduced damage by {guard_reduction_total:.0f}")
            if total_heal:
                msgs.append(f"Team healed for {total_heal:.0f}")
            if cumblast_msg:
                msgs.append(cumblast_msg)

            summary_msg = truncate_message(" | ".join(msgs)) if msgs else ""
            revived.clear()

        # Early boss abilities (before death registration)
        early_msgs: List[str] = []
        poop_killer_blocked = process_boss_abilities_early(b, participants, early_msgs)
        if early_msgs:
            msgs.extend(early_msgs)
        summary_msg = truncate_message(" | ".join(msgs)) if msgs else ""

        # Regular boss abilities (skip Poop Killer if blocked by Weed)
        ability_msgs: List[str] = []
        if not (b.boss_id == "Poop Killer" and poop_killer_blocked):
            process_boss_abilities(b, participants, revived, ability_msgs, dead)

        # ── MVP and rewards ──
        for u, em in participants.items():
            if em.current_health > 0:
                world.players[u].potion_points += 1

        WEIGHTS = {"damage": 0.2, "blocked": 6, "parry": 0.2, "heal": 0.4}
        scores = {
            u: (
                contributions[u].get("damage", 0.0) * WEIGHTS["damage"]
                + contributions[u].get("blocked", 0.0) * WEIGHTS["blocked"]
                + contributions[u].get("heal", 0.0) * WEIGHTS["heal"]
                + contributions[u].get("parry", 0.0) * WEIGHTS["parry"]
            )
            for u in contributions
        }
        mvp = max(scores, key=scores.get) if scores else None
        mvp_score = scores.get(mvp, 0.0)
        defeated = b.current_health <= 0
        if mvp is not None:
            world.players[mvp].mvp_count += 1

        if defeated:
            stats["times_defeated"] += 1
            drops = BOSS_DROP_TABLE.get(selected, [])
            loot_registry: Dict[str, List[str]] = {item_name: [] for item_name, _ in drops}

            for user, em in participants.items():
                if em.current_health <= 0:
                    continue  # only survivors can loot
                for item_name, chance in drops:
                    if random.random() < chance:
                        world.players[user].items.setdefault(item_name, 0)
                        world.players[user].items[item_name] += 1
                        loot_registry[item_name].append(user)

            for item_name, users in loot_registry.items():
                if not users:
                    continue
                names = users[0] if len(users) == 1 else ", ".join(users[:-1]) + " and " + users[-1]
                combo = LOOT_EMOTE_COMBOS.get(item_name, "")
                await chat.send_message(target_chan, f"{names} looted a {item_name}! {combo}")

        if defeated and selected in ("Moonmoon", "_OW"):
            world.last_killed_special.add(selected)
            world.save_data()

        # Head drop (contribution-weighted among survivors)
        head_looted = None
        head_msg = ""
        if defeated:
            idx = boss_list.index(b.boss_id)
            if idx <= 3:
                pts = 1
            elif idx <= 6:
                pts = 2
            else:
                pts = 5

            total_contrib = sum(scores[u] for u in contributions if participants[u].current_health > 0)
            rnd = random.random()
            cum = 0.0
            winner = None
            for u, c in contributions.items():
                if participants[u].current_health > 0:
                    if total_contrib > 0:
                        chance = scores.get(u, 0.0) / total_contrib
                    else:
                        alive = [x for x, em in participants.items() if em.current_health > 0]
                        chance = 1 / len(alive)
                    cum += chance
                    if rnd <= cum:
                        winner = u
                        break

            if winner:
                world.players[winner].heads[b.boss_id] = world.players[winner].heads.get(b.boss_id, 0) + 1
                head_looted = winner
                head_msg = f" But wait... 🏆 {winner} looted {b.boss_id}'s head! LOOTA (+{pts} head pts)"

        # XP + per-player trackers
        loot_log = {}
        for u, em in participants.items():
            base = scores.get(u, 0)
            total_xp = base * (1.1 if u == mvp else 1.0) * 1.2
            process_xp(em, total_xp)
            world.players[u].total_battles += 1
            if defeated:
                world.players[u].battles_won += 1
            world.players[u].total_damage_dealt += contributions[u]["damage"]
            world.players[u].total_damage_taken += contributions[u]["blocked"]
            world.players[u].total_heal_done += contributions[u]["heal"]
            mv = moves.get(u, "Defend")
            world.players[u].move_usage[mv] = world.players[u].move_usage.get(mv, 0) + 1
            if em.current_health <= 0:
                world.players[u].deaths += 1
            loot_log[u] = {
                "xp": round(total_xp, 1),
                "crit": crit_flags[u],
                "miss": miss_flags[u],
                "berserk": em.berserk,
                "wisdom": em.wisdom,
            }

        dead_list = ", ".join(f"{u} ( {eid} )" for u, eid in dead) or "None"
        dead_display = f"{dead_list} ... o7" if dead else dead_list

        combined_contributions = {
            player: {**loot_log.get(player, {}), **contributions.get(player, {})}
            for player in set(loot_log) | set(contributions)
        }

        world.fight_history.append(
            {
                "timestamp": datetime.now().isoformat(),
                "boss_id": b.boss_id,
                "boss_start_hp": boss_start_hp,
                "boss_end_hp": round(b.current_health, 1),
                "result": (
                    f"👑 MVP: {mvp} ({mvp_score:.0f}), DMG: {total_dmg:.0f}, "
                    f"HP: {b.current_health:.0f}/{b.health}, Dead: {dead_display}"
                ),
                "turn_order": [f"{u}({em.emote_id} -> Lv{em.level})" for u, em in turn_sequence],
                "player_start_hp": player_start_hp,
                "player_end_hp": {u: participants[u].current_health for u in participants},
                "revived": revived,
                "moves": moves.copy(),
                "contributions": combined_contributions,
                "loot": loot_log,
                "head_looted": head_looted,
            }
        )

        world.boss_remaining[b.boss_id] = round(b.current_health, 1)
        world.save_data()

        # Final battle line
        seen = set()
        deduped_ability_msgs = []
        for m in ability_msgs:
            if m not in seen:
                seen.add(m)
                deduped_ability_msgs.append(m)
        boss_ability_msg = " ".join(deduped_ability_msgs)

        history_suffix = (world.fight_history[-1]["result"] + head_msg) if world.fight_history else (head_msg or "")

        parts_to_join = [p for p in (summary_msg, boss_ability_msg, history_suffix) if p]
        final_line = " | ".join(parts_to_join).strip()
        await chat.send_message(target_chan, truncate_message(final_line))

        # Special boss: after defeating both Moonmoon and _OW, spawn MoonMoon_OW
        if defeated and selected in ("Moonmoon", "_OW"):
            world.last_killed_special.add(selected)
            world.save_data()

        if world.last_killed_special == {"Moonmoon", "_OW"}:
            world.last_killed_special.clear()
            world.save_data()

            await chat.send_message(
                target_chan,
                f"/me A powerful entity approaches... peepoS prepare to fight in {BOSS_JOIN_WINDOW}s, "
                "only the fittest may survive! moon2H",
            )
            for e in participants.values():
                e.berserk = False
                e.wisdom = False

            await asyncio.sleep(30)
            asyncio.create_task(process_boss_battle(chat, target_chan, "MoonMoon_OW"))

    except Exception as e:
        logging.error(f"Error processing boss battle: {e}")
        await chat.send_message(target_chan, truncate_message(f"Error: {e}"))
        return False

    finally:
        for e in participants.values():
            e.berserk = False
            e.wisdom = False

    return defeated


# ── Loops and admin spawns ───────────────────────────────────────────────


def _boss_channel() -> Optional[str]:
    return settings.channels[1] if len(settings.channels) > 1 else None


async def spawn_boss_loop(chat: Chat):
    """Spawn a boss at the top of every hour (sleeps while disabled)."""
    world.load_data()
    while True:
        if not state.is_enabled():
            logging.info("[BossLoop] Emotemon disabled - sleeping 3600s")
            await asyncio.sleep(3600)
            continue

        now = datetime.now()
        secs = (60 - now.minute) * 60 - now.second
        await asyncio.sleep(secs)

        target_chan = _boss_channel()
        if target_chan is None:
            return

        try:
            await process_boss_battle(chat, target_chan)
        except Exception as e:
            logging.error(f"Erro em spawn_boss_loop: {e}")
            await asyncio.sleep(60)


async def do_boss_spawn(chat: Chat, channel: Optional[str] = None, boss_req: Optional[str] = None):
    target_chan = channel or _boss_channel() or settings.channels[0]
    try:
        await process_boss_battle(chat, target_chan, boss_req)
    except Exception as e:
        await chat.send_message(target_chan, f"Error spawning boss: {e}")


async def spawnboss_command(cmd: ChatCommand):
    """!spawnboss [Boss Name] — spawn a boss immediately (god only)."""
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return
    boss_req = cmd.parameter.strip() or None
    try:
        await process_boss_battle(cmd.chat, cmd.room.name, boss_req)
    except Exception as e:
        await cmd.chat.send_message(cmd.room.name, f"Error processing boss battle: {e}")


# ── Player battle commands ───────────────────────────────────────────────


@ban_wrapper
async def join_command(cmd: ChatCommand):
    if not BOSS_JOIN_OPEN:
        return await cmd.chat.send_message(
            cmd.room.name, "There is no boss to join right now! Wait until xx:00h FeelsLateMan"
        )

    user = cmd.user.name
    tokens = cmd.parameter.strip().split()
    if not tokens:
        return await cmd.chat.send_message(
            cmd.room.name, "Usage: !join <emote> <Cumblast|Strong|Weak|Defend|Parry|Heal>"
        )

    raw_emote = tokens[0]
    p = world.players.get(user)

    if raw_emote in BANNED_WORDS:
        return await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")

    em = find_active_emote_by_id_or_nick(p, raw_emote)
    if not p or not em:
        return await cmd.chat.send_message(
            cmd.room.name,
            f"{cmd.user.name} invalid or inactive emote {raw_emote} Use !myemotes to see your active emotes.",
        )

    if len(tokens) > 1:
        raw_move = tokens[1].capitalize()
        if raw_move not in set(VALID_MOVES):
            return await cmd.chat.send_message(
                cmd.room.name, f"Invalid move {raw_move}. Must be one of: {', '.join(VALID_MOVES)}"
            )

        if raw_move == "Cumblast" and em.level < 5:
            return await cmd.chat.send_message(
                cmd.room.name, f"{raw_emote} must be at least level 5 to Cumblast Tssk"
            )
        if raw_move == "Cumblast" and not p.can_use_cumblast():
            return await cmd.chat.send_message(cmd.room.name, "Refractory period aaAAAAA GlueTime00")

        moves[user] = raw_move
    else:
        moves[user] = "Defend"

    participants[user] = em
    # No immediate ack; participants summary is sent after the join window


@ban_wrapper
async def move_command(cmd: ChatCommand):
    if not MOVE_OPEN:
        return
    user = cmd.user.name
    if user not in participants:
        return
    parts = cmd.parameter.strip().split()
    move = next((part.capitalize() for part in parts if part.capitalize() in VALID_MOVES), None)
    if not move:
        return await cmd.chat.send_message(cmd.room.name, "Usage: !move <Cumblast|Strong|Weak|Defend|Parry|Heal>")
    moves[user] = move


async def loot_command(cmd: ChatCommand):
    """!loot — contributions/XP from the last fight."""
    if not world.fight_history:
        return await cmd.chat.send_message(cmd.room.name, "No fights yet.")

    last = world.fight_history[-1]
    contributions_ = last.get("contributions", {})

    lines = [last.get("result", "")]
    for idx, (user, data) in enumerate(contributions_.items()):
        flags = []
        if data.get("crit"):
            flags.append("CRIT")
        if data.get("miss"):
            flags.append("MISS")
        flag_str = f" [{' & '.join(flags)}]" if flags else ""
        xp = data.get("xp", 0)
        prefix = "LOOTA " if idx == 0 else ""
        lines.append(f"{prefix}{user} : XP {xp:.0f}{flag_str}")

    response = " | ".join(lines)
    if len(response) > 450:
        response = response[:423] + "...Message too big peepoBOOM"
    logging.info(response)
    await cmd.chat.send_message(cmd.room.name, response)
