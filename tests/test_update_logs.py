"""The real polling of aiogram: every record has the ID of its update, and none has personal data."""

import asyncio
import io
import logging
import re
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import GetMe, GetUpdates, SendMessage, TelegramMethod
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from hub_bot import logs
from hub_bot.telegram.bot import LoggedDispatcher, create_dispatcher
from hub_bot.telegram.handlers import router

NAME = "Ada-Synth"
USER_ID = 777000777
Records = Callable[[], list[dict[str, Any]]]
log = logging.getLogger("test")
MODES: list[dict[str, Any]] = [{}, {"handle_as_tasks": False}, {"tasks_concurrency_limit": 1}]


def _message(text: str) -> Message:
    user = User(id=USER_ID, is_bot=False, first_name=NAME, last_name=NAME, username=NAME)
    chat = Chat(id=USER_ID, type="private", first_name=NAME)
    return Message(message_id=1, date=datetime.now(UTC), chat=chat, from_user=user, text=text)


class Telegram(BaseSession):
    """Gives the updates once, answers everything else and stops the polling."""

    def __init__(self, dispatcher: Dispatcher, updates: list[Update]) -> None:
        super().__init__()
        self.dispatcher, self.updates, self.sent = dispatcher, updates, 0

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None) -> Any:
        if isinstance(method, GetMe):
            return User(id=1, is_bot=True, first_name="bot", username="bot")
        if isinstance(method, GetUpdates):
            if self.updates:
                updates, self.updates = self.updates, []
                return updates
            while self.dispatcher._handle_update_tasks:
                await asyncio.sleep(0.01)
            log.info("between updates")
            self.stop = asyncio.create_task(self.dispatcher.stop_polling())
            await asyncio.sleep(60)  # cancelled by the stop
        self.sent += 1
        return _message("answer") if isinstance(method, SendMessage) else True

    async def close(self) -> None: ...

    async def stream_content(self, *_: Any, **__: Any) -> AsyncIterator[bytes]:
        yield b""


async def _poll(dispatcher: Dispatcher, updates: list[Update], **mode: Any) -> Telegram:
    session = Telegram(dispatcher, updates)
    bot = Bot("123456:synthetic", session=session)
    async with asyncio.timeout(20):
        await dispatcher.start_polling(bot, handle_signals=False, **mode)
    return session


@pytest.mark.parametrize("mode", MODES, ids=["tasks", "sequential", "limited"])
async def test_every_record_has_the_id_of_its_update(mode: dict[str, Any], records: Records) -> None:
    dispatcher, background, running, most = LoggedDispatcher(), [], 0, 0

    async def later(number: int) -> None:
        await asyncio.sleep(0.03)
        log.info("background n%d", number)

    @dispatcher.message()
    async def handle(message: Message, event_update: Update) -> None:
        nonlocal running, most
        number = event_update.update_id
        log.info("start n%d", number)
        background.append(asyncio.create_task(later(number)))
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1
        if number % 2:
            raise ValueError(NAME)

    await _poll(dispatcher, [Update(update_id=number, message=_message(NAME)) for number in range(100, 106)], **mode)
    await asyncio.gather(*background)

    assert (most > 1) is (mode == {})  # the updates were really handled in parallel, or one by one
    about = [(re.search(r"\bn(\d+)|pdate id=(\d+)", record["message"]), record) for record in records()]
    seen = [(int(found[1] or found[2]), record) for found, record in about if found]
    assert len(seen) == 6 * 3 + 3  # start, background and "is handled"; and three errors
    assert all(record["request_id"] == f"tg-{number}" for number, record in seen)
    assert not [record for found, record in about if not found and "request_id" in record]
    assert "between updates" in [record["message"] for record in records()]
    errors = [record for _, record in seen if "stack" in record]
    assert [record["error_type"] for record in errors] == ["ValueError"] * 3
    assert NAME not in str(records())


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
@pytest.mark.parametrize("mode", MODES, ids=["tasks", "sequential", "limited"])
async def test_the_bot_logs_no_personal_data_at_any_level(
    level: str,
    mode: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    output: io.StringIO,
    records: Records,
    database: None,
) -> None:
    monkeypatch.setenv("LOG_LEVEL", level)
    monkeypatch.setenv("ADMIN_TELEGRAM_ID", str(USER_ID))
    monkeypatch.setattr(router, "_parent_router", None)  # aiogram connects a router only once
    logs.setup_logging(output)
    log.debug("DEBUG is on")
    dispatcher = create_dispatcher()
    # A query, its answer and the errors about them hold the data too.
    query = CallbackQuery(
        id="1", from_user=_message("").from_user, chat_instance="1", message=_message(NAME), data=f"unknown:{NAME}"
    )
    updates = [
        *(Update(update_id=100 + n, message=_message(text)) for n, text in enumerate(["/start", "/stats", NAME])),
        Update(update_id=103, callback_query=query),
        Update(update_id=104, new_kind_of_update={"text": NAME, "from": USER_ID}),  # type: ignore[call-arg]
    ]
    session = await _poll(dispatcher, updates, **mode)

    assert session.sent >= 2  # /start and /stats were answered
    assert ("DEBUG is on" in output.getvalue()) is (level == "DEBUG")
    assert {record["request_id"] for record in records() if "request_id" in record} == {
        f"tg-{n}" for n in range(100, 105)
    }
    assert NAME not in output.getvalue()
    assert str(USER_ID) not in output.getvalue()


@pytest.mark.parametrize(("level", "expected"), [("DEBUG", ["info"]), ("INFO", ["info"]), ("WARNING", [])])
@pytest.mark.parametrize("name", ["event", "dispatcher", "webhook", "scene", "utils.chat_action"])
def test_aiogram_never_writes_at_debug(
    name: str, level: str, expected: list[str], monkeypatch: pytest.MonkeyPatch, output: io.StringIO, records: Records
) -> None:
    monkeypatch.setenv("LOG_LEVEL", level)
    logs.setup_logging(output)
    logging.getLogger(f"aiogram.{name}").debug(NAME)
    logging.getLogger(f"aiogram.{name}").info("info")
    assert [record["message"] for record in records()] == expected
