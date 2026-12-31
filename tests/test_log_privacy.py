"""Nothing secret or personal in the logs of the bot and of Alembic. All values are synthetic."""

import asyncio
import errno
import io
import logging
import os
import socket
import sqlite3
import ssl
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import Chat, Message, Update, User
from sqlalchemy import insert, select, text

from hub_bot import logs
from hub_bot.config import ConfigError, get_database_url, validate_admin_telegram_id
from hub_bot.db import connection, models
from hub_bot.db.repositories import FeedbackRepository
from hub_bot.telegram.handlers import broadcast
from hub_bot.telegram.middleware import UserTrackingMiddleware

ROOT = Path(__file__).parents[1]
SECRET = "SynthPassw0rd"
USER_ID = 777000777
PERSONAL = "SynthFeedbackText"
NAME = "Ada-Synth"  # has no format that a mask could find
TOKEN = "SynthTokenSynthTokenSynthToken12345"
TELEGRAM_URL = f"https://api.telegram.org/bot1234567890:{TOKEN}/sendMessage"
WRONG_URLS = [
    SECRET,
    f"postgresql+asyncpg://synthuser:pw@synthhost:{SECRET}/synthdb",
    f"sqlite+aiosqlite://./{SECRET}/hub.db",
    f"sqlite+aiosqlite://synthuser:{SECRET}@/data/hub.db",
]


@pytest.fixture
def output() -> Iterator[io.StringIO]:
    """What the real handler of the bot writes."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logs.SafeFormatter("%(name)s - %(message)s"))
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield stream
    root.removeHandler(handler)
    root.setLevel(level)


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


def _run(directory: Path, url: str, *command: str) -> subprocess.CompletedProcess[str]:
    environment = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(ROOT / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DATABASE_URL": url,
        "TELEGRAM_BOT_TOKEN": "synthetic",
        "ADMIN_TELEGRAM_ID": "",
    }
    return subprocess.run(
        [sys.executable, "-m", *command], cwd=directory, env=environment, capture_output=True, text=True, check=False
    )


def _alembic(directory: Path, url: str) -> subprocess.CompletedProcess[str]:
    return _run(directory, url, "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", "head")


# --- The address


@pytest.mark.parametrize("url", WRONG_URLS)
def test_error_about_the_address_holds_nothing_of_it(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ConfigError) as caught:
        get_database_url()
    assert str(caught.value) == "DATABASE_URL is not a valid database URL"
    # Also hidden from code that walks the chain and ignores "from None".
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def _start_all(directory: Path, urls: list[str]) -> list[subprocess.CompletedProcess[str]]:
    """The bot and Alembic with every address, at the same time: each start takes seconds."""
    with ThreadPoolExecutor(4) as pool:
        bots = [pool.submit(_run, directory, url, "hub_bot") for url in urls]
        migrations = [pool.submit(_alembic, directory, url) for url in urls]
        return [started.result() for started in bots + migrations]


def test_wrong_address_stops_the_start_without_a_trace_of_it(tmp_path: Path) -> None:
    for result in _start_all(tmp_path, WRONG_URLS):
        assert result.returncode != 0
        assert "DATABASE_URL is not a valid database URL" in result.stderr
        for part in (SECRET, "synthuser", "synthhost", "synthdb"):
            assert part not in result.stdout + result.stderr
    assert list(tmp_path.iterdir()) == []


def test_other_database_shows_only_the_kind_of_error(tmp_path: Path) -> None:
    unknown = f"synthetic://synthuser:sqlite{SECRET}@synthhost/data/hub.db"
    no_driver = f"postgresql+asyncpg://synthuser:sqlite{SECRET}@synthhost/data/hub.db"
    wrong_driver = "sqlite+synthetic:///./data/hub.db"
    results = _start_all(tmp_path, [unknown, no_driver, wrong_driver])
    kinds = ["NoSuchModuleError", "ModuleNotFoundError", "NoSuchModuleError"]
    for result, kind in zip(results, kinds * 2, strict=True):
        assert result.returncode != 0
        assert f"{kind}: {logs.HIDDEN}" in result.stderr  # nobody catches this error
        assert SECRET not in result.stdout + result.stderr
        assert "synthuser" not in result.stdout + result.stderr
    assert list(tmp_path.iterdir()) == []


async def test_start_does_not_log_the_address(output: io.StringIO, database: None, tmp_path: Path) -> None:
    connection.ensure_db_directory()
    assert "Database engine initialized" in output.getvalue()
    assert "aiosqlite" not in output.getvalue()
    assert "hub.db" not in output.getvalue()


def test_sqlite_directory_is_still_created(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/new/data/hub.db")
    connection.ensure_db_directory()
    assert (tmp_path / "new" / "data").is_dir()


def test_the_word_sqlite_in_a_password_creates_no_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", f"postgresql+asyncpg://synthuser:sqlite{SECRET}@synthhost/data/hub.db")
    connection.ensure_db_directory()
    assert list(tmp_path.iterdir()) == []


def test_wrong_admin_id_is_not_quoted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_TELEGRAM_ID", SECRET)
    with pytest.raises(ConfigError) as caught:
        validate_admin_telegram_id()
    assert SECRET not in str(caught.value)


# --- Values of queries


async def _log_failure(action) -> None:  # type: ignore[no-untyped-def]
    try:
        async with connection.get_session() as session:
            await action(session)
    except Exception:
        logging.getLogger("test").exception("Failed")
    else:
        pytest.fail("the query was expected to fail")


async def test_failed_feedback_shows_the_reason_and_no_values(output: io.StringIO, database: None) -> None:
    await _log_failure(lambda session: FeedbackRepository.create(session, USER_ID, "postbox", PERSONAL))

    written = output.getvalue()
    assert PERSONAL not in written
    assert str(USER_ID) not in written
    # Enough to find the cause:
    assert "IntegrityError: SQLITE_CONSTRAINT_FOREIGNKEY: FOREIGN KEY constraint failed" in written
    assert "repositories.py" in written


async def test_driver_message_with_a_stored_value_is_hidden(output: io.StringIO, database: None) -> None:
    async def read_broken_text(session) -> None:  # type: ignore[no-untyped-def]
        await session.execute(insert(models.User).values(telegram_id=1))
        await session.execute(
            text("UPDATE users SET first_name = CAST(:value AS TEXT)"), {"value": PERSONAL.encode() + b"\xff"}
        )
        await session.execute(select(models.User))

    # hide_parameters does not help here: sqlite3 itself quotes the text.
    await _log_failure(read_broken_text)

    assert PERSONAL not in output.getvalue()
    assert f"OperationalError: sqlite3: {logs.HIDDEN}" in output.getvalue()


async def test_parameters_are_hidden_without_the_formatter_too(database: None) -> None:
    with pytest.raises(Exception, match="FOREIGN KEY") as caught:
        async with connection.get_session() as session:
            await FeedbackRepository.create(session, USER_ID, "postbox", PERSONAL)
    assert PERSONAL not in str(caught.value)


async def test_missing_table_is_reported(output: io.StringIO, database: None) -> None:
    await _log_failure(lambda session: session.execute(text("SELECT * FROM synthetic_table")))
    assert "SQLITE_ERROR: no such table" in output.getvalue()


def test_alembic_hides_the_values_of_a_failed_migration(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path}/hub.db"
    assert _alembic(tmp_path, url).returncode == 0
    script = f"""
import sys
from alembic.config import main
from alembic.runtime.environment import EnvironmentContext
from sqlalchemy import text

def migrate(self, **_):
    self.get_context().connection.execute(
        text("INSERT INTO feedback (id, telegram_id, message) VALUES (1, :user, :message)"),
        {{"user": int(sys.argv[1]), "message": sys.argv[2]}},
    )

EnvironmentContext.run_migrations = migrate
try:
    main(["-c", "{ROOT / "alembic.ini"}", "upgrade", "head"])
except Exception as error:
    print("plain text:", error)  # hide_parameters has to work without our formatter too
    raise
"""
    (tmp_path / "failing.py").write_text(script)
    result = _run(tmp_path, url, "failing", str(USER_ID), PERSONAL)  # not in the script: a trace shows its lines

    assert result.returncode != 0
    assert "NOT NULL constraint failed: feedback." in result.stderr
    assert "plain text:" in result.stdout
    assert PERSONAL not in result.stdout + result.stderr
    assert str(USER_ID) not in result.stdout + result.stderr


def test_alembic_says_why_it_cannot_open_the_database(tmp_path: Path) -> None:
    result = _alembic(tmp_path, f"sqlite+aiosqlite:///{tmp_path}/missing/hub.db")
    assert result.returncode != 0
    assert "OperationalError: SQLITE_CANTOPEN: unable to open database file" in result.stderr
    assert list(tmp_path.iterdir()) == []


# --- Errors of others


SEND = SendMessage(chat_id=USER_ID, text=PERSONAL)
CONNECTION = SimpleNamespace(host=NAME, port=443, ssl=True, is_ssl=True)
RESPONSE = SimpleNamespace(real_url=TELEGRAM_URL)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        # What helps to find the cause stays.
        (ConfigError("DATABASE_URL not found"), "DATABASE_URL not found"),
        (ConnectionRefusedError(errno.ECONNREFUSED, NAME), "ECONNREFUSED: Connection refused"),
        (FileNotFoundError(errno.ENOENT, NAME, f"/data/{NAME}"), "ENOENT: No such file or directory"),
        (socket.gaierror(8, NAME), "host name not found"),
        (ssl.SSLError(1, NAME), "TLS failed"),
        (
            aiohttp.ClientConnectorError(CONNECTION, OSError(errno.ECONNRESET, NAME)),
            "ECONNRESET: Connection reset by peer",
        ),  # type: ignore[arg-type]
        (aiohttp.ClientConnectorError(CONNECTION, socket.gaierror(8, NAME)), "host name not found"),  # type: ignore[arg-type]
        (aiohttp.ClientResponseError(RESPONSE, (), status=403, message=NAME), "HTTP status 403"),  # type: ignore[arg-type]
        (TelegramRetryAfter(SEND, NAME, 5), "SendMessage: retry after 5 seconds"),
        (
            TelegramForbiddenError(SEND, f"{NAME} bot was blocked by the user"),
            "SendMessage: bot was blocked by the user",
        ),
        (TelegramBadRequest(SEND, f"can't parse entities: tag {NAME}"), "SendMessage: can't parse entities"),
        (TelegramNetworkError(SEND, "Request timeout error"), "SendMessage: Request timeout error"),
        # Any other text does not.
        (OSError(NAME), logs.HIDDEN),
        (OSError(99999, NAME), logs.HIDDEN),
        (TelegramBadRequest(SEND, NAME), f"SendMessage: {logs.HIDDEN}"),
        (TelegramNetworkError(SEND, f"InvalidURL: {TELEGRAM_URL}"), f"SendMessage: {logs.HIDDEN}"),
        (aiohttp.InvalidURL(TELEGRAM_URL), logs.HIDDEN),
        (aiohttp.ClientPayloadError(NAME), logs.HIDDEN),
        (sqlite3.OperationalError(NAME), f"sqlite3: {logs.HIDDEN}"),
        (sqlite3.IntegrityError(f"UNIQUE constraint failed: users.name = {NAME}"), f"sqlite3: {logs.HIDDEN}"),
        (ValueError(NAME), logs.HIDDEN),
        (KeyError(USER_ID), logs.HIDDEN),
    ],
)
def test_an_error_shows_facts_and_not_its_text(error: Exception, expected: str) -> None:
    error.add_note(NAME)
    assert logs.safe_message(error) == expected
    written = logs.format_error(error)
    for value in (NAME, PERSONAL, TOKEN, str(USER_ID)):
        assert value not in written


@pytest.mark.parametrize(
    ("query", "parameters", "expected"),
    [
        ("SELECT json_extract('{}', :value)", {"value": NAME}, logs.HIDDEN),  # the engine quotes the parameter
        (f'SELECT "{NAME}" FROM users WHERE [{NAME}] = 1', {}, "no such column"),
        (f"SELECT 1 '{NAME}' '{NAME}'", {}, "syntax error"),
        (f"INSERT INTO nowhere VALUES ('{NAME}', {USER_ID}) /* {NAME} */", {}, "no such table"),
        (f"INSERT INTO users (telegram_id) SELECT '{NAME}'", {}, "NOT NULL constraint failed: users.created_at"),
    ],
)
async def test_values_written_in_the_sql_are_hidden(
    query: str, parameters: dict[str, str], expected: str, output: io.StringIO, database: None
) -> None:
    await _log_failure(lambda session: session.execute(text(query), parameters))
    assert NAME not in output.getvalue()
    assert str(USER_ID) not in output.getvalue()
    assert expected in output.getvalue()


def test_every_error_of_a_chain_is_safe(output: io.StringIO) -> None:
    def fail() -> None:
        try:
            try:
                raise ValueError(f"first {SECRET}")
            except ValueError as error:
                raise KeyError(f"second {SECRET}") from error
        except KeyError:
            raise OSError(errno.ENOSPC, SECRET)

    try:
        fail()
    except OSError as error:
        logging.getLogger("test").error("Failed: %s", error, exc_info=True)

    written = output.getvalue()
    assert SECRET not in written
    assert [name in written for name in ("ValueError", "KeyError", "OSError: ENOSPC")] == [True] * 3


def test_error_as_an_argument_is_safe(output: io.StringIO) -> None:
    # aiogram does this for every unhandled error.
    logging.getLogger("aiogram.event").error("Cause exception\n%s: %s", "ValueError", ValueError(PERSONAL))
    logging.getLogger("test").error(ValueError(PERSONAL))
    assert PERSONAL not in output.getvalue()


def test_text_cached_by_another_handler_is_not_reused(output: io.StringIO) -> None:
    try:
        raise ValueError(PERSONAL)
    except ValueError:
        record = logging.getLogger("test").makeRecord("test", logging.ERROR, "", 0, "Failed", (), sys.exc_info())
    logging.Formatter().format(record)
    assert PERSONAL in (record.exc_text or "")
    assert PERSONAL not in logs.SafeFormatter().format(record)


async def test_lost_task_is_safe(output: io.StringIO) -> None:
    async def fail() -> None:
        raise ValueError(PERSONAL)

    task = asyncio.create_task(fail())
    await asyncio.wait([task])
    del task
    await asyncio.sleep(0)

    assert "Task exception was never retrieved" in output.getvalue()
    assert "ValueError" in output.getvalue()
    assert PERSONAL not in output.getvalue()


async def test_logs_do_not_name_users(output: io.StringIO, monkeypatch: pytest.MonkeyPatch) -> None:
    user = User(id=USER_ID, is_bot=False, first_name=PERSONAL)
    message = Message.model_construct(message_id=1, chat=Chat(id=USER_ID, type="private"), from_user=user)
    update = Update.model_construct(update_id=1, message=message, callback_query=None)
    monkeypatch.setattr("hub_bot.telegram.middleware.get_session", Mock(side_effect=RuntimeError(PERSONAL)))
    await UserTrackingMiddleware._track_user(update)

    forbidden = TelegramForbiddenError(SendMessage(chat_id=USER_ID, text="x"), "bot was blocked by the user")
    bot = SimpleNamespace(copy_message=AsyncMock(side_effect=forbidden))
    assert not await broadcast._deliver(bot, USER_ID, 1, 1, None)  # type: ignore[arg-type]

    written = output.getvalue()
    assert "tracking user" in written
    assert "Broadcast not delivered: TelegramForbiddenError" in written
    assert str(USER_ID) not in written
    assert PERSONAL not in written
