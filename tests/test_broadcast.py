"""Tests for announcement broadcast and subscription toggle."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from hub_bot.db.models import Base
from hub_bot.db.repositories import UserRepository
from hub_bot.telegram.callbacks import BroadcastSubscriptionCallback
from hub_bot.telegram.handlers import broadcast
from hub_bot.telegram.keyboards import build_subscription_keyboard


@pytest.fixture
async def session_factory(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def get_session() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    monkeypatch.setattr(broadcast, "get_session", get_session)
    monkeypatch.setattr(broadcast, "SEND_INTERVAL_SECONDS", 0)
    yield factory
    await engine.dispose()


async def test_recipients_skip_unsubscribed(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await UserRepository.upsert(session, telegram_id=1)
        await UserRepository.upsert(session, telegram_id=2)
        await UserRepository.set_broadcast_enabled(session, 2, False)
        assert await UserRepository.list_broadcast_recipients(session) == [1]
        await UserRepository.set_broadcast_enabled(session, 2, True)
        assert sorted(await UserRepository.list_broadcast_recipients(session)) == [1, 2]


async def test_send_broadcast_counts_failures_and_retries(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        for telegram_id in (1, 2, 3):
            await UserRepository.upsert(session, telegram_id=telegram_id)

    method = MagicMock()
    bot = AsyncMock()
    bot.copy_message.side_effect = [
        None,  # user 1
        TelegramRetryAfter(method=method, message="slow down", retry_after=0),  # user 2, then retried
        None,
        TelegramForbiddenError(method=method, message="bot was blocked"),  # user 3
    ]

    await broadcast.send_broadcast(bot, from_chat_id=99, message_id=7, admin_id=99)

    assert bot.copy_message.await_count == 4
    assert bot.copy_message.await_args.kwargs["reply_markup"] == build_subscription_keyboard(enabled=True)
    report = bot.send_message.await_args.args[1]
    assert "Доставлено: 2" in report and "Не доставлено: 1" in report


async def test_broadcast_rejects_non_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_TELEGRAM_ID", "999")
    message = AsyncMock()
    message.from_user.id = 111

    await broadcast.broadcast_command_handler(message)

    assert "недоступна" in message.answer.await_args.args[0]
    message.reply_to_message.reply.assert_not_awaited()


async def test_subscription_toggle_updates_db_and_button(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await UserRepository.upsert(session, telegram_id=5)

    query = AsyncMock()
    query.from_user.id = 5
    await broadcast.subscription_handler(query, BroadcastSubscriptionCallback(enabled=False))

    async with session_factory() as session:
        assert await UserRepository.list_broadcast_recipients(session) == []
    query.message.edit_reply_markup.assert_awaited_once_with(reply_markup=build_subscription_keyboard(False))


def test_subscription_callback_round_trip() -> None:
    packed = BroadcastSubscriptionCallback(enabled=False).pack()
    assert BroadcastSubscriptionCallback.unpack(packed).enabled is False


async def test_latest_news_shows_last_broadcast(session_factory: async_sessionmaker[AsyncSession]) -> None:
    bot = AsyncMock()
    for message_id in (7, 8):
        await broadcast.send_broadcast(bot, from_chat_id=99, message_id=message_id, admin_id=99)

    query = AsyncMock()
    query.message.chat.id = 5
    await broadcast.latest_news_handler(query, bot)

    assert "Последняя новость от" in query.message.answer.await_args.args[0]
    bot.copy_message.assert_awaited_once_with(5, 99, 8)


async def test_latest_news_when_nothing_was_sent(session_factory: async_sessionmaker[AsyncSession]) -> None:
    query, bot = AsyncMock(), AsyncMock()
    await broadcast.latest_news_handler(query, bot)

    query.answer.assert_awaited_once_with("Новостей пока нет.", show_alert=True)
    bot.copy_message.assert_not_awaited()


async def test_latest_news_when_original_was_deleted(session_factory: async_sessionmaker[AsyncSession]) -> None:
    query, bot = AsyncMock(), AsyncMock()
    await broadcast.send_broadcast(bot, from_chat_id=99, message_id=7, admin_id=99)
    bot.copy_message.side_effect = TelegramBadRequest(method=MagicMock(), message="message to copy not found")

    await broadcast.latest_news_handler(query, bot)

    query.message.answer.return_value.edit_text.assert_awaited_once()
