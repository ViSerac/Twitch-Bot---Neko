"""Headless Twitch OAuth: refresh-token persistence + one-time auth server."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Optional, Tuple

from aiohttp import web
from twitchAPI.oauth import UserAuthenticator, refresh_access_token
from twitchAPI.twitch import Twitch
from twitchAPI.type import AuthScope

from neko.config import settings

REDIRECT_PATH = "/login/confirm"
OAUTH_REDIRECT_URL = f"http://{settings.oauth_host}:{settings.oauth_port}{REDIRECT_PATH}"
TARGET_SCOPES = [AuthScope.CHAT_READ, AuthScope.CHAT_EDIT, AuthScope.MODERATOR_READ_CHATTERS]


def save_refresh_token(refresh_token: str) -> None:
    try:
        settings.refresh_token_file.parent.mkdir(parents=True, exist_ok=True)
        settings.refresh_token_file.write_text(
            json.dumps({"refresh_token": refresh_token}), encoding="utf-8"
        )
    except Exception:
        logging.exception("Failed to save refresh token")


def load_refresh_token() -> Optional[str]:
    try:
        if not settings.refresh_token_file.is_file():
            return None
        data = json.loads(settings.refresh_token_file.read_text(encoding="utf-8"))
        return data.get("refresh_token")
    except Exception:
        logging.exception("Failed to load refresh token")
        return None


async def exchange_refresh_token(refresh_token: str) -> Tuple[str, str]:
    """Exchange the refresh token for a fresh access + refresh token pair."""
    try:
        maybe_coro = refresh_access_token(refresh_token, settings.client_id, settings.client_secret)
        if asyncio.iscoroutine(maybe_coro):
            access_token, new_refresh = await maybe_coro
        else:
            access_token, new_refresh = maybe_coro
        return access_token, new_refresh
    except Exception:
        logging.exception("refresh token exchange failed")
        raise


async def start_oauth_server(user_auth: UserAuthenticator, twitch: Twitch, auth_event: asyncio.Event):
    """One-time auth server: GET /login redirects to Twitch; /login/confirm
    receives the code, sets user authentication and persists the refresh token.

    Returns after auth completes (auth_event set) and the server is torn down.
    """
    app = web.Application()

    async def handle_login(request):
        return web.HTTPFound(user_auth.return_auth_url())

    async def handle_confirm(request):
        state = request.query.get("state")
        code = request.query.get("code")
        if state is None or state != user_auth.state:
            return web.Response(text="Bad state", status=401)
        if code is None:
            return web.Response(text="Missing code", status=400)
        try:
            token, refresh = await user_auth.authenticate(user_token=code)
            await twitch.set_user_authentication(token, TARGET_SCOPES, refresh)
            save_refresh_token(refresh)
            auth_event.set()
            return web.Response(text="Successfully authenticated! You can close this page.")
        except Exception:
            logging.exception("Failed headless auth confirm")
            return web.Response(text="Failed to generate auth token", status=400)

    app.router.add_get("/login", handle_login)
    app.router.add_get(REDIRECT_PATH, handle_confirm)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, settings.oauth_host, settings.oauth_port)
    await site.start()
    logging.info(
        "OAuth headless server started at http://%s:%s (login -> /login)",
        settings.oauth_host,
        settings.oauth_port,
    )

    await auth_event.wait()

    logging.info("OAuth headless auth complete; shutting auth server.")
    try:
        await runner.cleanup()
    except Exception:
        logging.exception("Error cleaning up OAuth server")
