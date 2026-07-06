"""Per-channel live-status polling and the offline spawn sequence."""

from __future__ import annotations

import asyncio
import logging

from twitchAPI.twitch import Twitch
from twitchAPI.type import AuthScope

from neko.commands.emotemon import state as emotemon_state
from neko.config import settings
from neko.core.messaging import live_channels

LIVE_POLL_SECONDS = 10


async def check_live_status(channel: str, twitch: Twitch) -> bool:
    try:
        await twitch.authenticate_app(
            [AuthScope.CHAT_READ, AuthScope.CHAT_EDIT, AuthScope.MODERATOR_READ_CHATTERS]
        )
        async for _stream in twitch.get_streams(user_login=[channel.lower()], first=1):
            return True
        return False
    except Exception as e:
        logging.error(f"Live check error for {channel}: {str(e)[:100]}")
        return False


async def offline_spawn_sequence(chat):
    """When the main channel goes offline: forced emote spawn, then a boss."""
    from neko.commands.emotemon.battle import process_boss_battle
    from neko.commands.emotemon.spawns import do_spawn

    target = settings.channels[1] if len(settings.channels) > 1 else settings.channels[0]

    # Initial delay to let the stream status settle
    await asyncio.sleep(20)

    if not emotemon_state.is_enabled():
        return

    try:
        await do_spawn(chat, target)
    except Exception:
        logging.exception("[OfflineSpawn] do_spawn failed")

    await asyncio.sleep(30)

    # Re-check: the toggle can flip mid-sequence
    if not emotemon_state.is_enabled():
        return

    try:
        await process_boss_battle(chat, target)
    except Exception:
        logging.exception("[OfflineSpawn] process_boss_battle failed")


async def live_status_loop(channel: str, twitch: Twitch, chat):
    """Poll live status; trigger the offline sequence once per LIVE->OFFLINE."""
    last_status = None
    off_sequence_scheduled = False
    ch = channel.lower()
    live_channels.setdefault(ch, False)

    while True:
        try:
            current_live = await check_live_status(channel, twitch)

            if current_live != last_status:
                logging.info(f"Channel {channel} is {'LIVE' if current_live else 'OFFLINE'}")
                live_channels[ch] = current_live

                if last_status and not current_live and not off_sequence_scheduled:
                    if emotemon_state.is_enabled():
                        off_sequence_scheduled = True
                        asyncio.create_task(offline_spawn_sequence(chat))
                    else:
                        logging.info(
                            f"[LiveStatus] Emotemon disabled — not scheduling offline sequence for {channel}"
                        )

                if current_live:
                    off_sequence_scheduled = False

                last_status = current_live

            await asyncio.sleep(LIVE_POLL_SECONDS)

        except Exception as e:
            logging.error(f"Status loop error for {channel}: {str(e)[:200]}")
            await asyncio.sleep(LIVE_POLL_SECONDS)
