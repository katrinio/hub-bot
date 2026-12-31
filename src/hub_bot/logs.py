"""Logs without the text of errors: it may quote settings, messages and stored values.

An error is shown as its type, the stack, and facts that cannot hold such data: codes and phrases from the lists below.
Not covered: text that is passed to the logger ready-made, an error inside a list or a dict, and values written in the
source code, because a stack trace shows its lines.
"""

import copy
import errno
import logging
import os
import re
import socket
import sqlite3
import ssl
import sys
import traceback
from types import TracebackType
from typing import Any

import aiohttp
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter

from hub_bot.config import ConfigError

HIDDEN = "<message hidden>"
# The engine takes these names from the schema, not from the query.
_CONSTRAINT = re.compile(r"(?:UNIQUE|NOT NULL|CHECK|FOREIGN KEY) constraint failed(?:: \w+(?:\.\w+)?(?:, \w+\.\w+)*)?")
_SQLITE = (
    "no such table",
    "no such column",
    "has no column named",
    "already exists",
    "syntax error",
    "database is locked",
    "unable to open database file",
    "readonly database",
    "disk I/O error",
    "disk is full",
    "malformed",
)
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


def _known(error: BaseException, phrases: tuple[str, ...]) -> str:
    return next((phrase for phrase in phrases if phrase in str(error)), HIDDEN)


def safe_message(error: BaseException) -> str:
    """The facts about an error. Never its text, except for our own settings."""
    error = getattr(error, "orig", None) or error  # SQLAlchemy keeps the error of the driver here
    if isinstance(error, ConfigError):
        return str(error)
    if isinstance(error, sqlite3.Error):
        constraint = _CONSTRAINT.fullmatch(str(error))
        reason = constraint[0] if constraint else _known(error, _SQLITE)
        return f"{getattr(error, 'sqlite_errorname', 'sqlite3')}: {reason}"
    if isinstance(error, TelegramRetryAfter):
        return f"{type(error.method).__name__}: retry after {int(error.retry_after)} seconds"
    if isinstance(error, TelegramAPIError):
        return f"{type(error.method).__name__}: {_known(error, _TELEGRAM)}"
    if isinstance(error, aiohttp.ClientResponseError):
        return f"HTTP status {int(error.status)}"
    if isinstance(error, OSError):
        return _system_error(error)
    return HIDDEN


def _system_error(error: OSError) -> str:
    cause: Any = getattr(error, "os_error", error)  # aiohttp keeps the real error here
    # These two have numbers of their own.
    if isinstance(cause, socket.gaierror):
        return "host name not found"
    if isinstance(cause, ssl.SSLError):
        return "TLS failed"
    # The text of the system for this number, not the one in the error.
    number = cause.errno
    return f"{errno.errorcode[number]}: {os.strerror(number)}" if number in errno.errorcode else HIDDEN


def format_error(error: BaseException, seen: frozenset[int] = frozenset()) -> str:
    """The stack trace with all causes, like the one of Python but without the text of errors and SQL."""
    seen |= {id(error)}
    before = ""
    cause = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    if cause and id(cause) not in seen:
        before = f"{format_error(cause, seen)}\n\nThis led to:\n\n"
    stack = "".join(traceback.format_tb(error.__traceback__))
    return f"{before}Traceback (most recent call last):\n{stack}{type(error).__name__}: {safe_message(error)}"


class SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        record = copy.copy(record)
        record.exc_text = None  # another handler may have stored the full text here
        if isinstance(record.msg, BaseException):
            record.msg, record.args = safe_message(record.msg), None
        if isinstance(record.args, tuple):
            record.args = tuple(safe_message(arg) if isinstance(arg, BaseException) else arg for arg in record.args)
        if record.name == "asyncio":  # the next lines are the repr of a task, with its error
            record.msg, record.args = record.getMessage().split("\n", 1)[0], None
        return super().format(record)

    def formatException(self, ei: Any) -> str:
        return format_error(ei[1]) if ei[1] else ""


def print_uncaught(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
    """For sys.excepthook: Python prints the text of the error."""
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, trace)
    else:
        print(format_error(error), file=sys.stderr)


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(SafeFormatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    sys.excepthook = print_uncaught
