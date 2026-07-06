"""Emote spawning: hourly spawn loop, capture window and swap handling."""

from __future__ import annotations

import asyncio
import logging
import random
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Set

from twitchAPI.chat import Chat, ChatCommand

from neko.commands.emotemon import state, world
from neko.commands.emotemon.data import (
    ALL_SPAWNABLE,
    EMOTE_SPAWN_POOL_GEN1,
    EMOTE_SPAWN_POOL_GEN2,
    EMOTE_SPAWN_POOL_GEN3,
)
from neko.commands.emotemon.helpers import emote_display_name, find_emote_by_id_or_nick
from neko.commands.emotemon.models import MAX_LEVEL, EMOTE_WINDOW, SWAP_WINDOW, EmoteStat, Player
from neko.config import settings
from neko.core.chat_filter import ban_wrapper
from neko.db.users import is_user_role

SPAWN_MINUTE = 30
SWAP_PUNISH_SPAWNS = 24

# ── Spawn synchronization state ──────────────────────────────────────────

current_spawn: Optional[Dict[str, Any]] = None
active_spawn_id: Optional[str] = None
# spawn_id -> normalized usernames who entered that specific spawn
spawn_entries: Dict[str, Set[str]] = {}
# spawn_id -> metadata (end_time, generation, emote_id, ...)
spawn_meta: Dict[str, Dict[str, Any]] = {}
spawn_lock = asyncio.Lock()

pending_swaps: Dict[str, EmoteStat] = {}


def _spawn_channel() -> str:
    """The channel where spawns happen (last configured channel = main one)."""
    return settings.channels[1] if len(settings.channels) > 1 else settings.channels[0]


async def do_spawn(chat, room_name, forced_emote: Optional[str] = None):
    """Run one spawn cycle: announce, collect entries, resolve capture/swap."""
    global current_spawn, active_spawn_id

    if not state.is_enabled():
        logging.info(f"[EmoteSpawner] skipped spawn because Emotemon disabled (room={room_name})")
        return

    spawn_id = str(uuid.uuid4())
    try:
        if forced_emote:
            match = next((e for e in ALL_SPAWNABLE if e["emote_id"].lower() == forced_emote.lower()), None)
            if not match:
                return await chat.send_message(room_name, f"No emote found named {forced_emote}.")
            current_spawn = match.copy()
            if match in EMOTE_SPAWN_POOL_GEN3:
                gen_label = "Gen3"
            elif match in EMOTE_SPAWN_POOL_GEN2:
                gen_label = "Gen2"
            else:
                gen_label = "Gen1"
        else:
            gen_choice = random.randint(1, 3)
            if gen_choice == 1:
                pool = EMOTE_SPAWN_POOL_GEN1
                gen_label = "Gen1"
            elif gen_choice == 2:
                pool = EMOTE_SPAWN_POOL_GEN2[1:]
                gen_label = "Gen2"
            else:
                pool = EMOTE_SPAWN_POOL_GEN3
                gen_label = "Gen3"
            current_spawn = random.choice(pool).copy()

        current_spawn["generation"] = gen_label

        start_time = datetime.now()
        end_time = start_time + timedelta(seconds=EMOTE_WINDOW)

        async with spawn_lock:
            active_spawn_id = spawn_id
            spawn_entries[spawn_id] = set()
            spawn_meta[spawn_id] = {
                "start_time": start_time,
                "end_time": end_time,
                "emote_id": current_spawn["emote_id"],
                "tier": current_spawn.get("tier"),
                "generation": gen_label,
            }

        logging.info(
            f"[EmoteSpawner] spawn_id={spawn_id} Spawning {gen_label} emote {current_spawn['emote_id']} "
            f"(Tier {current_spawn['tier']}); window {start_time.isoformat()} -> {end_time.isoformat()}"
        )
        await chat.send_message(
            room_name,
            f"/me {gen_label} Emote {current_spawn['emote_id']} YIPEE00 of Rank {current_spawn['tier']} appeared! "
            f"!capture within {EMOTE_WINDOW}s PauseChamp Use !emotecoms for all commands.",
        )

        # Capture window (no lock held while sleeping so !capture can register)
        await asyncio.sleep(EMOTE_WINDOW)

        async with spawn_lock:
            entries = spawn_entries.pop(spawn_id, set())
            spawn_meta.pop(spawn_id, {})
            if active_spawn_id == spawn_id:
                active_spawn_id = None

        entries_list = list(entries)
        logging.info(f"[EmoteSpawner] spawn_id={spawn_id} window closed. Collected entries={entries_list}")

        for user_lower in entries_list:
            if user_lower not in world.players:
                world.players[user_lower] = Player(user_lower)

        # Skip players currently punished for missing a swap
        filtered = [u for u in entries_list if world.players[u].skip_spawns == 0]

        if filtered:
            logging.info(f"[EmoteSpawner] spawn_id={spawn_id} Capture entries (after punish filter): {filtered}")
            winner_lower = random.choice(filtered)
            p = world.players[winner_lower]
            new_emote = EmoteStat(current_spawn["emote_id"], current_spawn["tier"])
            backpack_ids = {e.emote_id for e in p.backpack_emotes}
            active_emotes = [e for e in p.emotes if e.emote_id not in backpack_ids]

            # 1) already own -> ascend stack or potion points
            if any(e.emote_id == new_emote.emote_id for e in p.emotes + p.backpack_emotes):
                em = next(e for e in (p.emotes + p.backpack_emotes) if e.emote_id == new_emote.emote_id)
                if em.level >= MAX_LEVEL:
                    em.extra_stacks += 1
                    world.save_data()
                    return await chat.send_message(
                        room_name,
                        f"{winner_lower}, stacked 1/3 for {em.emote_id} ! {em.extra_stacks}/3 to ascend.",
                    )
                p.potion_points += 5
                world.save_data()
                await chat.send_message(
                    room_name,
                    f"{winner_lower}, you already own {new_emote.emote_id} You gain 5 PP! Now have {p.potion_points} PP.",
                )

            # 2) free slot -> capture
            elif len(active_emotes) < 3:
                p.emotes.append(new_emote)
                world.save_data()
                await chat.send_message(room_name, f"{winner_lower} captured {new_emote.emote_id} ! EASY")

            # 3) slots full -> offer swap
            else:
                pending_swaps[winner_lower] = new_emote
                emote_list = ", ".join(f"{e.emote_id} (Lv{e.level}, {e.tier})" for e in active_emotes)
                world.save_data()
                await chat.send_message(
                    room_name,
                    f"{winner_lower}, your slots are full: {emote_list}. Use !swap <emote> within {SWAP_WINDOW}s "
                    "to replace. Swap: Noun. An act of exchanging one thing for another.",
                )

                async def swap_timeout(user_lower, emote_obj):
                    await asyncio.sleep(SWAP_WINDOW)
                    if pending_swaps.get(user_lower) is emote_obj:
                        world.players[user_lower].skip_spawns = SWAP_PUNISH_SPAWNS
                        world.save_data()
                        pending_swaps.pop(user_lower, None)
                        await chat.send_message(
                            room_name,
                            f"{user_lower}, swap window closed: {emote_obj.emote_id} disappeared. "
                            f"You are barred from capturing the next {SWAP_PUNISH_SPAWNS} emotes fricc",
                        )

                asyncio.create_task(swap_timeout(winner_lower, new_emote))

        else:
            logging.info(f"[EmoteSpawner] spawn_id={spawn_id} No captures.")
            await chat.send_message(room_name, "No one captured the emote. :(")

    finally:
        for p in world.players.values():
            if p.skip_spawns > 0:
                p.skip_spawns -= 1
        world.save_data()

        async with spawn_lock:
            spawn_entries.pop(spawn_id, None)
            spawn_meta.pop(spawn_id, None)
            if active_spawn_id == spawn_id:
                active_spawn_id = None

        current_spawn = None


async def spawn_emote_loop(chat: Chat):
    """Spawn at minute :30 of every hour (sleeps while disabled)."""
    while True:
        if not state.is_enabled():
            logging.info("[EmoteLoop] Emotemon disabled - sleeping 3600s")
            await asyncio.sleep(3600)
            continue

        now = datetime.now()
        next_spawn = now.replace(second=0, microsecond=0)
        if now.minute < SPAWN_MINUTE:
            next_spawn = next_spawn.replace(minute=SPAWN_MINUTE)
        else:
            next_spawn = (next_spawn + timedelta(hours=1)).replace(minute=SPAWN_MINUTE)
        wait = (next_spawn - now).total_seconds()
        logging.info(f"[EmoteLoop] Sleeping {wait:.0f}s until {next_spawn.time()}")
        await asyncio.sleep(wait)
        await do_spawn(chat, _spawn_channel())


async def spawnemote_command(cmd: ChatCommand):
    """!spawnemote [emote] — manual spawn (god only)."""
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        return
    param = cmd.parameter.strip()
    await do_spawn(cmd.chat, cmd.room.name, forced_emote=param if param else None)


async def capture_command(cmd: ChatCommand):
    """!capture — enter the currently active spawn (within its window)."""
    if not state.is_enabled():
        return

    user = cmd.user.name.strip().lower()

    async with spawn_lock:
        sid = active_spawn_id
        meta = spawn_meta.get(sid) if sid else None

    if sid is None or meta is None:
        logging.debug(f"[capture] No active spawn. user={cmd.user.name}")
        return await cmd.chat.send_message(cmd.room.name, "No emote to capture now. Next at xx:30h FeelsLateMan ")

    now = datetime.now()
    end_time = meta.get("end_time")
    if end_time is None or now > end_time:
        logging.debug(f"[capture] Late capture ignored. user={cmd.user.name} spawn_id={sid}")
        return

    async with spawn_lock:
        entries = spawn_entries.get(sid)
        if entries is None:
            # race: spawn ended in the meantime
            logging.debug(f"[capture] race: no entries set for spawn_id={sid} user={cmd.user.name}")
            return await cmd.chat.send_message(cmd.room.name, "No emote to capture now. Next at xx:30h FeelsLateMan ")
        if user in entries:
            return await cmd.chat.send_message(cmd.room.name, "Already entered.")
        entries.add(user)
        logging.info(f"[capture] spawn_id={sid} entry added user={cmd.user.name}")


@ban_wrapper
async def swap_command(cmd: ChatCommand):
    """!swap <emote> — resolve a pending swap after capturing with a full roster."""
    user = cmd.user.name
    if user not in pending_swaps:
        return await cmd.chat.send_message(cmd.room.name, "No pending swap.")

    parts = cmd.parameter.strip().split()
    if not parts:
        return await cmd.chat.send_message(cmd.room.name, "Specify the emote to discard.")

    discard = parts[0]
    p = world.players.get(user)
    em = find_emote_by_id_or_nick(p, discard)
    if not p or not em or em not in p.emotes:
        return await cmd.chat.send_message(cmd.room.name, "You do not own that emote.")

    new_emote = pending_swaps.pop(user)
    p.emotes = [new_emote if e == em else e for e in p.emotes]
    world.save_data()
    return await cmd.chat.send_message(
        cmd.room.name, f"{user} swapped {emote_display_name(em)} for {new_emote.emote_id} !"
    )
