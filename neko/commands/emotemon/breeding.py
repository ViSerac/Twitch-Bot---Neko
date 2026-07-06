"""Emotemon breeding: recipes combining emotes + drops into rare emotes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from neko.commands.emotemon.data import BREED_ONLY
from neko.commands.emotemon.models import EmoteStat, Player


@dataclass
class BreedingRecipe:
    inputs: List[str]
    output: str
    drops_required: List[str] = field(default_factory=list)
    condition: Optional[Callable[[], bool]] = None


class BreedingSystem:
    def __init__(self):
        self.permit_drop = "Breeding Permit"
        self.special_drops: Dict[str, List[str]] = {
            "MarioS": ["Balding Tear"],
            "PawgChamp": ["Believer Tear"],
            "ELPERMASSACRE": ["Divorce Tear"],
            "NESSIES": ["Nessie Scale"],
        }
        self.recipes: Dict[frozenset, BreedingRecipe] = {}
        self._load_recipes()

    def _load_recipes(self):
        p = self.permit_drop
        self.add_recipe(["sonicW", "marioRun"], "MarioS", [p] + self.special_drops["MarioS"])
        self.add_recipe(["sonicW", "Pussy"], "MarioS", [p] + self.special_drops["MarioS"])
        self.add_recipe(["sonicW", "knucklesW"], "PawgChamp", [p] + self.special_drops["PawgChamp"])
        self.add_recipe(["DIEEE", "StartedBlasting"], "ELPERMASSACRE", [p] + self.special_drops["ELPERMASSACRE"])
        self.add_recipe(["NESSIE"], "NESSIES", [p] + ["Nessie Scale"] * 4)
        cat_emotes = [
            "eddieSpin", "OIIAOIIA", "catKISS", "MEOW", ":b", "SCAReD", "awoo", "Bro", "MYAAA",
            "HesRightBehindMeIsntHe",
        ]
        self.add_recipe(cat_emotes, "moon2E", [p], condition=self._during_moonmoon_ow)

    def add_recipe(
        self,
        inputs: List[str],
        output: str,
        drops_required: List[str] | None = None,
        condition: Optional[Callable[[], bool]] = None,
    ):
        self.recipes[frozenset(inputs)] = BreedingRecipe(inputs, output, drops_required or [], condition)

    def _during_moonmoon_ow(self) -> bool:
        # moon2E can only be bred while the MoonMoon_OW boss join window is open
        from neko.commands.emotemon import battle

        return battle.BOSS_JOIN_OPEN and battle.ACTIVE_BOSS == "MoonMoon_OW"

    def can_breed(
        self, inputs: List[str], user_items: Dict[str, int], user_emotes: List[str]
    ) -> Tuple[Optional[BreedingRecipe], str]:
        recipe = self.recipes.get(frozenset(inputs))
        if not recipe:
            return None, f"Unknown recipe: {inputs}"

        user_emote_counts = Counter(user_emotes)
        for emote, qty in Counter(recipe.inputs).items():
            if user_emote_counts[emote] < qty:
                return recipe, f"Missing emote: {emote} x{qty}"

        for item, qty in Counter(recipe.drops_required).items():
            if user_items.get(item, 0) < qty:
                return recipe, f"Missing item: {item} x{qty}"

        if recipe.condition and not recipe.condition():
            return recipe, "Not the right moment to breed this, maybe wait until the full moon... lookUp"

        return recipe, ""

    def perform_breed(self, user: Player, recipe: BreedingRecipe) -> None:
        # Consume input emotes (from active roster or backpack)
        for emote_id in recipe.inputs:
            for emote_list in [user.emotes, user.backpack_emotes]:
                found = next((e for e in emote_list if e.emote_id == emote_id), None)
                if found:
                    emote_list.remove(found)
                    break

        # Consume drops
        for item, qty in Counter(recipe.drops_required).items():
            user.items[item] -= qty
            if user.items[item] <= 0:
                del user.items[item]

        # Add the bred emote (stats derive from tier automatically)
        tier = next((e["tier"] for e in BREED_ONLY if e["emote_id"] == recipe.output), "SSS")
        new_emote = EmoteStat(recipe.output, tier=tier)

        if len(user.emotes) >= 3:
            user.backpack_emotes.append(new_emote)
        else:
            user.emotes.append(new_emote)


breeding_system = BreedingSystem()
