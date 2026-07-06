"""Bot bootstrap: auth, chat setup, background tasks and command registration."""

from __future__ import annotations

import asyncio
import logging

from twitchAPI.chat import Chat, ChatEvent
from twitchAPI.oauth import UserAuthenticator
from twitchAPI.twitch import Twitch

from neko.commands import utility
from neko.commands.easter_eggs import on_message_print
from neko.commands.emotemon import state as emotemon_state
from neko.commands.emotemon import world
from neko.commands.emotemon.battle import spawn_boss_loop
from neko.commands.emotemon.spawns import spawn_emote_loop
from neko.commands.gambling import ensure_gamble_table
from neko.commands.registry import commands_to_register
from neko.config import settings
from neko.core.messaging import (
    BannedUserMiddleware,
    LiveSilenceMiddleware,
    commands_allowed_in,
    live_channels,
    patch_send,
)
from neko.db.pool import acquire_conn, close_all_pools, get_db_pool
from neko.db.users import populate_interaction_cache
from neko.events.messages import on_message, on_ready
from neko.tasks.live_status import check_live_status, live_status_loop
from neko.web.oauth_server import (
    OAUTH_REDIRECT_URL,
    TARGET_SCOPES,
    exchange_refresh_token,
    load_refresh_token,
    save_refresh_token,
    start_oauth_server,
)

# Initial privileged users, seeded into the users table at startup
INITIAL_GODS = ["mistycklol"]
INITIAL_ADMINS = [
    "tinyteeth_", "cresss", "je_ek", "moonmoon",
    "lord_richie", "endecc", "cagelight", "verbalsilence",
    "antimattertape", "plead", "wortho", "therealringus",
    "daguava", "kroom",
]

HEARTBEAT_SECONDS = 3600


async def initialize_roles() -> None:
    async with acquire_conn() as conn:
        await conn.executemany(
            "INSERT INTO users (username, is_god, is_admin) VALUES ($1, TRUE, TRUE) "
            "ON CONFLICT (username) DO UPDATE SET "
            "is_god = EXCLUDED.is_god, is_admin = EXCLUDED.is_admin",
            [(user,) for user in INITIAL_GODS],
        )
        await conn.executemany(
            "INSERT INTO users (username, is_admin) VALUES ($1, TRUE) "
            "ON CONFLICT (username) DO UPDATE SET is_admin = EXCLUDED.is_admin",
            [(user,) for user in INITIAL_ADMINS if user not in INITIAL_GODS],
        )


async def _authenticate(twitch: Twitch) -> None:
    """Headless-capable auth: persisted refresh token first, OAuth flow otherwise."""
    persisted_refresh = load_refresh_token()
    if persisted_refresh:
        try:
            access_token, new_refresh = await exchange_refresh_token(persisted_refresh)
            await twitch.set_user_authentication(access_token, TARGET_SCOPES, new_refresh)
            save_refresh_token(new_refresh)
            logging.info("Authenticated using persisted refresh token.")
            return
        except Exception:
            logging.warning("Persisted refresh token failed; falling back to interactive headless flow.")

    user_auth = UserAuthenticator(twitch, TARGET_SCOPES, url=OAUTH_REDIRECT_URL)

    auth_event = asyncio.Event()
    asyncio.create_task(start_oauth_server(user_auth, twitch, auth_event))

    login_url = f"http://{settings.oauth_host}:{settings.oauth_port}/login"
    print("Headless auth server started.")
    print("Point your browser to this URL to authenticate the bot once:")
    print(login_url)
    logging.info("Waiting for user to visit %s and complete authorization...", login_url)

    await auth_event.wait()
    logging.info("User completed OAuth headless flow.")


async def run() -> None:
    chat = None
    twitch = None
    db_pool = None
    try:
        settings.ensure_dirs()

        # Database + caches
        db_pool = await get_db_pool()
        await ensure_gamble_table()
        await utility.ensure_reminders_table_exists()
        await initialize_roles()
        await populate_interaction_cache()

        # Twitch API
        twitch = await Twitch(settings.client_id, settings.client_secret)
        utility.set_twitch(twitch)

        await _authenticate(twitch)

        chat = await Chat(twitch)

        # Install the safe send pipeline (global cooldown + live fail-safe)
        patch_send(chat)

        # Initial live check BEFORE anything can send, avoiding the race where
        # the bot speaks in a channel we haven't yet discovered is live
        for channel in settings.channels:
            ch_lower = channel.lower()
            try:
                live_channels[ch_lower] = await check_live_status(channel, twitch)
                logging.info(
                    f"Initial live state for {channel}: {'LIVE' if live_channels[ch_lower] else 'OFFLINE'}"
                )
            except Exception as e:
                logging.warning(f"Initial live check failed for {channel}: {e}")
                live_channels[ch_lower] = False

        # Live status monitors
        for channel in settings.channels:
            asyncio.create_task(live_status_loop(channel, twitch, chat))

        # Handlers and middlewares
        chat.register_command_middleware(BannedUserMiddleware())
        chat.register_command_middleware(LiveSilenceMiddleware())
        chat.register_event(ChatEvent.READY, on_ready)
        chat.register_event(ChatEvent.MESSAGE, on_message)
        chat.register_event(ChatEvent.MESSAGE, on_message_print)

        # Emotemon world + loops
        emotemon_state.load_state()
        world.load_data()
        asyncio.create_task(spawn_emote_loop(chat))
        asyncio.create_task(spawn_boss_loop(chat))

        utility.load_recent_jokes()

        # Commands
        for command, function in commands_to_register.items():
            try:
                chat.register_command(command, function)
            except Exception as e:
                logging.error(f"Command registration failed for {command}: {e}")

        chat.start()

        # Maintenance heartbeat
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            logging.info("Bot heartbeat: Systems normal")

    except Exception as e:
        logging.critical(f"Fatal error: {e}")
        raise

    finally:
        logging.info("Graceful shutdown initiated")
        if chat:
            chat.stop()
        if twitch:
            await twitch.close()
        if db_pool:
            await close_all_pools()
        logging.info("Shutdown complete")
