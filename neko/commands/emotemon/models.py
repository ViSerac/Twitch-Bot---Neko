"""Emotemon data models: EmoteStat, Player, Boss and the XP/level system."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

# XP thresholds per level
LEVEL_XP = {
    1: 45,
    2: 120,
    3: 250,
    4: 450,
    5: 750,
    6: 1200,
    7: 1800,
    8: 2600,
    9: 3600,
}
MAX_LEVEL = 10

# Growth configuration: per-stat growth factor and curvature exponent
G = {
    "attack": 0.4,
    "defense": 0.15,
    "health": 0.15,
    "heal": 0.12,
}
P = 1.3

# Time windows (seconds)
EMOTE_WINDOW = 60
BOSS_JOIN_WINDOW = 60
MOVE_WINDOW = 30
SWAP_WINDOW = 60
RESOLVE_DELAY = 3


class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


@dataclass
class EmoteStat:
    emote_id: str
    tier: str
    level: int = 1
    experience: float = 0
    ascensions: int = 0
    status_points: float = 0
    base_attack: float = 10.0
    base_defense: float = 5.0
    base_health: float = 100.0
    base_heal: float = 15.0
    crit_bonus: float = 0.0
    extra_stacks: int = 0
    berserk: bool = False
    wisdom: bool = False
    debuffs: Dict[str, Any] = field(default_factory=dict)
    buffs: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    nickname: str = ""
    held_items: Dict[str, int] = field(default_factory=dict)
    status_points_spent: float = 0
    _current_health: float = field(default=None, init=False)

    TIERS = ["P", "F", "D", "B", "A", "S", "SS", "SSS"]
    TIER_MULTIPLIERS = {"P": 0.5, "F": 0.6, "D": 0.8, "B": 0.9, "A": 1.0, "S": 1.3, "SS": 1.6, "SSS": 2.2}
    ASCEND_STACKS_REQ = {"P": 2, "F": 2, "D": 2, "A": 2, "S": 3, "SS": 3}
    SP_PER_LEVEL = 5
    BASE_STATS = {"attack": 10.0, "defense": 5.0, "health": 100.0, "heal": 15.0}

    def __init__(
        self,
        emote_id: str,
        tier: str,
        level: int = 1,
        experience: float = 0,
        status_points: float = 0,
        base_attack: float = None,
        base_defense: float = None,
        base_health: float = None,
        base_heal: float = None,
    ):
        self.emote_id = emote_id
        self.tier = tier
        self.level = level
        self.experience = experience
        self.status_points = status_points
        self.crit_bonus = 0.0
        self.extra_stacks = 0
        self.ascensions = 0
        self.berserk = False
        self.wisdom = False
        self.debuffs = {}
        self.buffs = {}
        self.nickname = ""
        self.held_items = {}
        self.status_points_spent = 0
        self._current_health = None
        self.sp_attack = 0.0
        self.sp_defense = 0.0
        self.sp_health = 0.0
        self.sp_heal = 0.0

        if any(stat is None for stat in [base_attack, base_defense, base_health, base_heal]):
            # New emote: derive stats from tier and level
            self._update_tier_multipliers()
            self._recalculate_all_base_stats()
        else:
            # Stats provided explicitly (loading from save)
            self.base_attack = base_attack
            self.base_defense = base_defense
            self.base_health = base_health
            self.base_heal = base_heal
            self._update_tier_multipliers()

        if self._current_health is None:
            self._current_health = self.max_health

    def _cleanup_buffs(self):
        now = datetime.now()
        expired = [name for name, vals in self.buffs.items() if vals.get("expires") <= now]
        for name in expired:
            del self.buffs[name]

    def _cleanup_debuffs(self):
        now = datetime.now()
        expired = []
        for name, vals in self.debuffs.items():
            if isinstance(vals, dict) and "expires" in vals:
                if isinstance(vals["expires"], str):
                    try:
                        expires_dt = datetime.fromisoformat(vals["expires"])
                    except Exception:
                        expires_dt = now  # fallback: expire immediately
                else:
                    expires_dt = vals["expires"]
                if expires_dt <= now:
                    expired.append(name)
        for name in expired:
            del self.debuffs[name]

    def apply_cumblast_penalty(self):
        penalty_end = (datetime.now() + timedelta(hours=6)).isoformat()
        self.debuffs["Cumblasted"] = {
            "attack": -self.base_attack * 0.5,
            "defense": -self.base_defense * 0.5,
            "health": -self.base_health * 0.5,
            "heal": -self.base_heal * 0.5,
            "expires": penalty_end,
        }

    def is_cumblast_penalty_active(self):
        return "Cumblasted" in self.debuffs and self.debuffs["Cumblasted"]["expires"] > datetime.now()

    def _update_tier_multipliers(self):
        tier_key = self.tier.strip().upper()
        multiplier = self.TIER_MULTIPLIERS.get(tier_key, 1.0)
        self.attack_mult = self.defense_mult = self.health_mult = self.heal_mult = multiplier

    def _calculate_base_stat(self, stat_type: str, level: int, tier_multiplier: float) -> float:
        base_value = self.BASE_STATS[stat_type]
        growth_factor = G[stat_type]
        return base_value * tier_multiplier * (1 + growth_factor * (level - 1) ** P)

    def _recalculate_all_base_stats(self):
        tier_multiplier = self.attack_mult  # all multipliers are the same
        self.base_attack = self._calculate_base_stat("attack", self.level, tier_multiplier)
        self.base_defense = self._calculate_base_stat("defense", self.level, tier_multiplier)
        self.base_health = self._calculate_base_stat("health", self.level, tier_multiplier)
        self.base_heal = self._calculate_base_stat("heal", self.level, tier_multiplier)

    def can_ascend(self) -> bool:
        current_tier_idx = self.TIERS.index(self.tier.strip().upper())
        if current_tier_idx >= len(self.TIERS) - 1:
            return False
        if self.level < MAX_LEVEL:
            return False
        required_xp = self.ascend_xp_req
        required_stacks = self.ASCEND_STACKS_REQ.get(self.tier.strip().upper(), float("inf"))
        return self.experience >= required_xp and self.extra_stacks >= required_stacks

    def ascend(self, player: "Player | None" = None):
        """Ascend to the next tier: consume XP/stacks, upgrade tier, level up."""
        if not self.can_ascend():
            current_tier = self.tier.strip().upper()
            req_xp = self.ascend_xp_req
            req_stacks = self.ASCEND_STACKS_REQ.get(current_tier, float("inf"))
            raise ValueError(
                f"Cannot ascend {self.emote_id}. Requirements: Level {MAX_LEVEL}, "
                f"{req_xp} XP ({self.experience:.0f} current), "
                f"{req_stacks} stacks ({self.extra_stacks} current)"
            )

        current_tier = self.tier.strip().upper()
        self.experience -= self.ascend_xp_req
        self.extra_stacks -= self.ASCEND_STACKS_REQ.get(current_tier, float("inf"))

        current_tier_idx = self.TIERS.index(current_tier)
        next_tier = self.TIERS[current_tier_idx + 1]
        # Skip "B" unless the emote is already B
        if next_tier == "B" and current_tier != "B":
            next_tier = "A"

        self.tier = next_tier
        self._update_tier_multipliers()

        self.level += 1
        self.status_points += self.SP_PER_LEVEL
        self.current_health = self.max_health

        if player:
            player.total_ascensions += 1
        self.ascensions += 1

    def _reset_status_points_and_stats(self, force: bool = False):
        if not force:
            assert self.level >= MAX_LEVEL, "SP reset should only occur during ascension"

        total_sp_available = (self.level - 1) * self.SP_PER_LEVEL

        self.sp_attack = 0.0
        self.sp_defense = 0.0
        self.sp_health = 0.0
        self.sp_heal = 0.0

        self._recalculate_all_base_stats()

        self.status_points = total_sp_available
        self.status_points_spent = 0
        self.current_health = min(self.current_health, self.max_health)

    def recalculate_stats(self):
        self._update_tier_multipliers()

    def apply_upgrade(self, stat: str, value: float):
        if stat == "attack":
            self.sp_attack += value
        elif stat == "defense":
            self.sp_defense += value
        elif stat == "health":
            self.sp_health += value
        elif stat == "heal":
            self.sp_heal += value

    def clamp_current_health(self):
        self.current_health = min(self.current_health, self.max_health)

    def fix_breeding_stats(self) -> bool:
        """Repair emotes whose base stats fell below the expected curve.

        Returns True when a correction was applied.
        """
        expected_multiplier = self.TIER_MULTIPLIERS.get(self.tier.strip().upper(), 1.0)
        expected_stats = {
            stat: self._calculate_base_stat(stat, self.level, expected_multiplier)
            for stat in ("attack", "defense", "health", "heal")
        }

        stats_buggy = any(
            getattr(self, f"base_{stat}") < expected * 0.8 for stat, expected in expected_stats.items()
        )
        if not stats_buggy:
            return False

        old_current_health = self._current_health
        old_sp_spent = self.status_points_spent

        # SP upgrades = positive delta above the expected curve
        sp_upgrades = {
            stat: max(0, getattr(self, f"base_{stat}") - expected)
            for stat, expected in expected_stats.items()
        }

        self._update_tier_multipliers()
        self._recalculate_all_base_stats()

        self.base_attack += sp_upgrades["attack"]
        self.base_defense += sp_upgrades["defense"]
        self.base_health += sp_upgrades["health"]
        self.base_heal += sp_upgrades["heal"]

        self.status_points_spent = old_sp_spent
        if old_current_health:
            self._current_health = min(old_current_health, self.max_health)
        else:
            self._current_health = self.max_health
        return True

    @property
    def current_health(self) -> float:
        if self._current_health is None:
            self._current_health = self.max_health
        return min(self._current_health, self.max_health)

    @current_health.setter
    def current_health(self, value: float):
        self._current_health = max(0, value)

    @property
    def attack(self) -> float:
        self._cleanup_buffs()
        self._cleanup_debuffs()
        buff_bonus = sum(b.get("attack", 0) for b in self.buffs.values())
        debuff_penalty = sum(d.get("attack", 0) for d in self.debuffs.values() if isinstance(d, dict))
        berserk_multiplier = 2 if self.berserk else 1
        total_base = self.base_attack + self.sp_attack
        return max(1.0, (total_base * berserk_multiplier) + buff_bonus + debuff_penalty)

    @property
    def defense(self) -> float:
        self._cleanup_buffs()
        self._cleanup_debuffs()
        buff_bonus = sum(b.get("defense", 0) for b in self.buffs.values())
        debuff_penalty = sum(d.get("defense", 0) for d in self.debuffs.values() if isinstance(d, dict))
        return max(1.0, self.base_defense + self.sp_defense + buff_bonus + debuff_penalty)

    @property
    def max_health(self) -> float:
        self._cleanup_buffs()
        self._cleanup_debuffs()
        buff_bonus = sum(b.get("health", 0) for b in self.buffs.values())
        debuff_penalty = sum(d.get("health", 0) for d in self.debuffs.values() if isinstance(d, dict))
        return max(1.0, self.base_health + self.sp_health + buff_bonus + debuff_penalty)

    @property
    def heal(self) -> float:
        self._cleanup_buffs()
        self._cleanup_debuffs()
        buff_bonus = sum(b.get("heal", 0) for b in self.buffs.values())
        debuff_penalty = sum(d.get("heal", 0) for d in self.debuffs.values() if isinstance(d, dict))
        return max(1.0, self.base_heal + self.sp_heal + buff_bonus + debuff_penalty)

    @property
    def crit_rate(self) -> float:
        self._cleanup_buffs()
        base_crit = min(0.5, self.crit_bonus)
        buff_bonus = sum(b.get("crit_rate", 0) for b in self.buffs.values())
        return min(1.0, base_crit + buff_bonus)

    @property
    def ascend_xp_req(self) -> float:
        """XP for the next ascension: 5000, then +5000 each time."""
        return 5000 * (self.ascensions + 1)

    def _migrate_existing_sp_data(self):
        """Split legacy combined base stats into pure base + SP bonuses."""
        tier_multiplier = self.TIER_MULTIPLIERS.get(self.tier.strip().upper(), 1.0)
        pure = {
            stat: self._calculate_base_stat(stat, self.level, tier_multiplier)
            for stat in ("attack", "defense", "health", "heal")
        }

        self.sp_attack = max(0.0, self.base_attack - pure["attack"])
        self.sp_defense = max(0.0, self.base_defense - pure["defense"])
        self.sp_health = max(0.0, self.base_health - pure["health"])
        self.sp_heal = max(0.0, self.base_heal - pure["heal"])

        self.base_attack = pure["attack"]
        self.base_defense = pure["defense"]
        self.base_health = pure["health"]
        self.base_heal = pure["heal"]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["debuffs"] = self.debuffs
        d["buffs"] = {
            name: {**vals, "expires": vals["expires"].isoformat()} for name, vals in self.buffs.items()
        }
        d["current_health"] = self._current_health
        d["nickname"] = self.nickname
        d["held_items"] = dict(self.held_items)
        d["sp_attack"] = self.sp_attack
        d["sp_defense"] = self.sp_defense
        d["sp_health"] = self.sp_health
        d["sp_heal"] = self.sp_heal
        d["ascensions"] = self.ascensions

        # Calculated values (informational only, not loaded back)
        d["real_attack"] = self.attack
        d["real_defense"] = self.defense
        d["real_health"] = self.max_health
        d["real_heal"] = self.heal
        d["real_crit_rate"] = self.crit_rate
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "EmoteStat":
        obj = cls(
            d["emote_id"],
            d["tier"],
            d.get("level", 1),
            d.get("experience", 0),
            d.get("status_points", 0),
            d.get("base_attack", 10.0),
            d.get("base_defense", 5.0),
            d.get("base_health", 100.0),
            d.get("base_heal", 15.0),
        )
        obj.crit_bonus = d.get("crit_bonus", 0.0)
        obj.berserk = d.get("berserk", False)
        obj.wisdom = d.get("wisdom", False)
        obj.sp_attack = d.get("sp_attack", 0.0)
        obj.sp_defense = d.get("sp_defense", 0.0)
        obj.sp_health = d.get("sp_health", 0.0)
        obj.sp_heal = d.get("sp_heal", 0.0)
        if "current_health" in d:
            obj._current_health = d["current_health"]
        else:
            obj._current_health = obj.max_health
        obj.extra_stacks = d.get("extra_stacks", 0)
        obj.ascensions = d.get("ascensions", 0)

        raw_debuffs = d.get("debuffs", {})
        for name, vals in raw_debuffs.items():
            if isinstance(vals, dict) and "expires" in vals:
                try:
                    vals["expires"] = datetime.fromisoformat(vals["expires"])
                except Exception:
                    vals["expires"] = datetime.now()  # safe fallback
        obj.debuffs = raw_debuffs

        obj.nickname = d.get("nickname", "")
        obj.held_items = d.get("held_items", {})
        obj.status_points_spent = d.get("status_points_spent", 0)

        buffs = {}
        for name, vals in d.get("buffs", {}).items():
            expires = datetime.fromisoformat(vals["expires"])
            entry = {k: v for k, v in vals.items() if k != "expires"}
            entry["expires"] = expires
            buffs[name] = entry
        obj.buffs = buffs

        # Migrate legacy saves that predate separate SP tracking
        if obj.sp_attack == 0.0 and obj.sp_defense == 0.0 and obj.sp_health == 0.0 and obj.sp_heal == 0.0:
            obj._migrate_existing_sp_data()

        return obj


@dataclass
class Player:
    username: str
    emotes: List[EmoteStat] = field(default_factory=list)
    dead_emotes: List[str] = field(default_factory=list)
    mvp_count: int = 0
    potion_points: int = 0
    heads: Dict[str, int] = field(default_factory=dict)
    total_battles: int = 0
    battles_won: int = 0
    total_damage_dealt: float = 0.0
    total_damage_taken: float = 0.0
    total_heal_done: float = 0.0
    move_usage: Dict[str, int] = field(
        default_factory=lambda: {"Cumblast": 0, "Strong": 0, "Weak": 0, "Defend": 0, "Parry": 0, "Heal": 0}
    )
    total_ascensions: int = 0
    deaths: int = 0
    skip_spawns: int = 0
    items: Dict[str, int] = field(default_factory=dict)
    backpack_emotes: List[EmoteStat] = field(default_factory=list)
    starter_uses: int = 0
    cumblast_timestamps: Dict[str, str] = field(default_factory=dict)
    pity_counters: Dict[str, int] = field(default_factory=dict)
    pity_coins: Dict[str, int] = field(default_factory=dict)

    def can_use_cumblast(self) -> bool:
        last_used = self.cumblast_timestamps.get("cumblast")
        if not last_used:
            return True
        return datetime.now() > datetime.fromisoformat(last_used) + timedelta(hours=24)

    def mark_cumblast_used(self):
        self.cumblast_timestamps["cumblast"] = datetime.now().isoformat()

    def add_head(self, head_name: str, amount: int = 1):
        """Add or remove heads; removes the key when count <= 0."""
        self.heads[head_name] = self.heads.get(head_name, 0) + amount
        if self.heads[head_name] <= 0:
            del self.heads[head_name]

    def add_item(self, item_name: str, amount: int = 1):
        """Add or remove items; removes the key when count <= 0."""
        self.items[item_name] = self.items.get(item_name, 0) + amount
        if self.items[item_name] <= 0:
            del self.items[item_name]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "username": self.username,
            "emotes": [e.to_dict() for e in self.emotes],
            "dead_emotes": list(self.dead_emotes),
            "mvp_count": self.mvp_count,
            "potion_points": self.potion_points,
            "heads": dict(self.heads),
            "total_battles": self.total_battles,
            "battles_won": self.battles_won,
            "total_damage_dealt": self.total_damage_dealt,
            "total_damage_taken": self.total_damage_taken,
            "total_heal_done": self.total_heal_done,
            "move_usage": dict(self.move_usage),
            "total_ascensions": self.total_ascensions,
            "deaths": self.deaths,
            "skip_spawns": self.skip_spawns,
            "items": dict(self.items),
            "backpack_emotes": [e.to_dict() for e in self.backpack_emotes],
            "starter_uses": self.starter_uses,
            "cumblast_timestamps": dict(self.cumblast_timestamps),
            "pity_counters": dict(self.pity_counters),
            "pity_coins": dict(self.pity_coins),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Player":
        p = cls(d["username"])
        p.emotes = [EmoteStat.from_dict(ed) for ed in d.get("emotes", [])]

        # Backpack entries: new format is a full EmoteStat dict, old format a bare ID
        p.backpack_emotes = []
        for entry in d.get("backpack_emotes", []):
            if isinstance(entry, dict):
                p.backpack_emotes.append(EmoteStat.from_dict(entry))
            elif isinstance(entry, str):
                found = next((e for e in p.emotes if e.emote_id == entry), None)
                if found:
                    p.backpack_emotes.append(found)
                    p.emotes.remove(found)
                else:
                    p.backpack_emotes.append(EmoteStat(entry, tier="Unknown"))

        p.dead_emotes = d.get("dead_emotes", [])
        p.mvp_count = d.get("mvp_count", 0)
        p.potion_points = d.get("potion_points", 0)
        p.heads = d.get("heads", {})
        p.total_battles = d.get("total_battles", 0)
        p.battles_won = d.get("battles_won", 0)
        p.total_damage_dealt = d.get("total_damage_dealt", 0.0)
        p.total_damage_taken = d.get("total_damage_taken", 0.0)
        p.total_heal_done = d.get("total_heal_done", 0.0)
        default_moves = {"Cumblast": 0, "Strong": 0, "Weak": 0, "Defend": 0, "Parry": 0, "Heal": 0}
        p.move_usage = {**default_moves, **d.get("move_usage", {})}
        p.total_ascensions = d.get("total_ascensions", 0)
        p.deaths = d.get("deaths", 0)
        p.skip_spawns = d.get("skip_spawns", 0)
        p.items = d.get("items", {})
        p.starter_uses = d.get("starter_uses", 0)
        p.cumblast_timestamps = d.get("cumblast_timestamps", {})
        p.pity_counters = d.get("pity_counters", {})
        p.pity_coins = d.get("pity_coins", {})
        return p


@dataclass
class Boss:
    boss_id: str
    health: float
    base_attack: float
    base_defense: float
    abilities: List[str]
    current_health: float = field(init=False)
    ability_processed: bool = field(default=False, init=False)
    debuffs: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.current_health = self.health


def process_xp(emote: EmoteStat, xp_gain: float) -> None:
    """Grant XP (with buff/wisdom multipliers) and handle level-ups."""
    emote._cleanup_buffs()
    xp_mult = 1.0
    for b in emote.buffs.values():
        xp_mult *= b.get("xp_multiplier", 1.0)
    total_gain = xp_gain * xp_mult
    if emote.wisdom:
        total_gain *= 2
    emote.experience += total_gain

    while emote.level < MAX_LEVEL and emote.experience >= LEVEL_XP[emote.level]:
        req = LEVEL_XP[emote.level]
        emote.experience -= req
        emote.level += 1
        emote.status_points += EmoteStat.SP_PER_LEVEL
        emote._recalculate_all_base_stats()
        emote._current_health = emote.max_health

    emote.recalculate_stats()
