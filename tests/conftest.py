import io
import json
import logging
import sys
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from hub_bot import logs
from hub_bot.db import connection, models


@pytest.fixture
def output(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    """What the bot writes with its real settings."""
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    root = logging.getLogger()
    loggers = [logging.getLogger(name) for name in ("", "aiogram", "aiosqlite")]
    handlers, levels = root.handlers[:], [item.level for item in loggers]
    hooks = sys.excepthook, threading.excepthook
    stream = io.StringIO()
    logs.setup_logging(stream)
    yield stream
    root.handlers[:] = handlers
    for item, level in zip(loggers, levels, strict=True):
        item.setLevel(level)
    sys.excepthook, threading.excepthook = hooks


@pytest.fixture
def records(output: io.StringIO) -> Callable[[], list[dict[str, Any]]]:
    return lambda: [json.loads(line) for line in output.getvalue().splitlines()]


@pytest.fixture
async def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/hub.db")
    await connection.init_db()
    engine = connection._state.async_engine
    assert engine is not None
    async with engine.begin() as open_connection:
        await open_connection.run_sync(models.Base.metadata.create_all)
    yield
    await connection.close_db()
