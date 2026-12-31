"""Logs without secrets and personal data: a stack trace keeps the message of an error only if it cannot quote them."""

import copy
import logging
import re
import sys
import traceback
from types import TracebackType
from typing import Any

import aiohttp
from aiogram.exceptions import TelegramAPIError

from hub_bot.config import ConfigError

HIDDEN = "<message hidden>"
_TOKEN = re.compile(r"\d{6,}:[\w-]{30,}")  # of a bot, it is in every Telegram URL
_ID = re.compile(r"\d{6,}")


def safe_message(error: BaseException) -> str:
    """What the error says about the failure. Hidden by default: drivers and parsers quote values."""
    error = getattr(error, "orig", None) or error  # SQLAlchemy keeps the error of the driver here
    # Only errors of the SQLite engine have a name. They name tables and columns, not values.
    if hasattr(error, "sqlite_errorname") or isinstance(
        error, ConfigError | OSError | aiohttp.ClientError | TelegramAPIError
    ):
        return _ID.sub("<id>", _TOKEN.sub("<token>", str(error)))  # aiogram names the chat
    return HIDDEN


def format_error(error: BaseException, seen: frozenset[int] = frozenset()) -> str:
    """The stack trace with all causes, like the one of Python but with safe messages."""
    seen |= {id(error)}
    before = ""
    cause = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    if cause and id(cause) not in seen:
        before = f"{format_error(cause, seen)}\n\nThis led to:\n\n"
    stack = "".join(traceback.format_tb(error.__traceback__))
    statement = getattr(error, "statement", None)  # with placeholders instead of values
    sql = f"\n[SQL: {statement}]" if statement else ""
    return f"{before}Traceback (most recent call last):\n{stack}{type(error).__name__}: {safe_message(error)}{sql}"


class SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        record = copy.copy(record)
        record.exc_text = None  # another handler may have stored the full text here
        if isinstance(record.args, tuple):
            record.args = tuple(safe_message(arg) if isinstance(arg, BaseException) else arg for arg in record.args)
        if record.name == "asyncio":  # the next lines are the repr of a task, with its error
            record.msg, record.args = record.getMessage().split("\n", 1)[0], None
        return super().format(record)

    def formatException(self, ei: Any) -> str:
        return format_error(ei[1]) if ei[1] else ""


def print_uncaught(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
    """For sys.excepthook: Python prints the full message."""
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, trace)
    else:
        print(format_error(error), file=sys.stderr)


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(SafeFormatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    sys.excepthook = print_uncaught
