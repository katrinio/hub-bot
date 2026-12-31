"""JSON logs of Hub Kit, without the text of errors: it may quote settings, messages and stored values.

What this does not cover is in docs/deployment.md.
"""

import logging
import os
import traceback
from pathlib import Path
from typing import TextIO

import aiohttp
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from hub_kit import logs

from hub_bot.config import ConfigError

_ROOT = f"{Path(__file__).parents[2]}/"
_TELEGRAM = (
    "bot was blocked by the user",
    "bot was kicked",
    "user is deactivated",
    "chat not found",
    "message is not modified",
    "message to edit not found",
    "message to copy not found",
    "query is too old",
    "can't parse entities",
    "terminated by other getUpdates request",
    "Unauthorized",
    "Bad Gateway",
    "Gateway Timeout",
    "Internal Server Error",
    "Request timeout error",
    "ClientConnectorDNSError",
    "ClientConnectorError",
    "ClientOSError",
    "ServerDisconnectedError",
)


def error_text(error: BaseException) -> str:
    """The facts about an error. Never its text, except for our own settings."""
    if isinstance(error, ConfigError):
        return str(error)
    if isinstance(error, TelegramRetryAfter):
        return f"{type(error.method).__name__}: retry after {int(error.retry_after)} seconds"
    if isinstance(error, TelegramAPIError):
        known = next((phrase for phrase in _TELEGRAM if phrase in str(error)), logs.HIDDEN)
        return f"{type(error.method).__name__}: {known}"
    if isinstance(error, aiohttp.ClientResponseError):
        return f"HTTP status {int(error.status)}"
    if isinstance(error, aiohttp.ClientConnectorError):
        return logs.safe_error(error.os_error)
    return logs.safe_error(error)


def _add_where(record: logging.LogRecord) -> bool:
    """The last line of our code in the stack: a long stack is cut in the middle, and SQLAlchemy makes long ones."""
    error = record.exc_info[1] if record.exc_info else None
    for frame, line in traceback.walk_tb(error.__traceback__ if error else None):
        path = frame.f_code.co_filename
        if path.startswith(_ROOT) and "site-packages" not in path:
            record.where = f"{path.removeprefix(_ROOT)}:{line} {frame.f_code.co_name}"
    return True


def setup_logging(stream: TextIO | None = None) -> None:
    """``stream`` replaces stdout, for commands whose stdout is their result."""
    logs.setup("hub-bot", os.environ.get("APP_VERSION", ""), error_text=error_text, stream=stream)
    logging.getLogger().handlers[0].addFilter(_add_where)
    # At DEBUG aiogram writes whole updates, chat IDs and the state of dialogs.
    logging.getLogger("aiogram").setLevel(max(logging.INFO, logging.getLogger().level))
