"""Logging setup safe for Windows file locking and non-ASCII consoles."""

from __future__ import annotations

import logging
import time
from logging.handlers import RotatingFileHandler

LOG_FILE = "bot.log"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5


class ConsoleSafeHandler(logging.StreamHandler):
    """Console handler that strips characters the terminal can't encode."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self.stream.write(msg.encode("ascii", "ignore").decode("ascii") + self.terminator)
            self.flush()
        except Exception:
            pass


class SafeRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler that retries rollover on Windows PermissionError.

    If another process holds the log file open, rotation is skipped instead of
    crashing the logging system; it is retried on the next size threshold.
    """

    def rotate(self, source: str, dest: str) -> None:
        try:
            super().rotate(source, dest)
        except PermissionError:
            for attempt in range(4):
                time.sleep(0.15 * (attempt + 1))
                try:
                    super().rotate(source, dest)
                    return
                except PermissionError:
                    continue
            try:
                logging.getLogger(__name__).warning(
                    "Skipping log rotation due to PermissionError (file locked)."
                )
            except Exception:
                pass


def setup_logging() -> None:
    """Configure root logging: rotating file + console.

    Prefers concurrent-log-handler (multi-process safe on Windows) when
    installed, falling back to SafeRotatingFileHandler.
    """
    handlers: list[logging.Handler] = []

    file_handler: logging.Handler | None = None
    try:
        from concurrent_log_handler import ConcurrentRotatingFileHandler

        file_handler = ConcurrentRotatingFileHandler(
            filename=LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
    except Exception:
        file_handler = None

    if file_handler is None:
        # delay=True defers file open until first write (less startup contention)
        file_handler = SafeRotatingFileHandler(
            LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8", delay=True
        )
    handlers.append(file_handler)
    handlers.append(ConsoleSafeHandler())

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=handlers,
    )

    # Reduce noisy third-party logs
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
