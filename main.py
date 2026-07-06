"""NekomancerMeow entrypoint. Run with: python main.py"""

import asyncio

from neko.core.logging import setup_logging

setup_logging()

from neko.bot import run  # noqa: E402 (import after logging is configured)

if __name__ == "__main__":
    asyncio.run(run())
