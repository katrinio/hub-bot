from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message
from aiogram.types import User as TelegramUser

from hub_bot.telegram.callbacks import AppCallback, HomeCallback, ProjectsCallback
from hub_bot.telegram.handlers.applications import app_handler, projects_handler, router, start_handler
from hub_bot.telegram.texts import HOME_TEXT
from hub_bot.telegram.views import render_projects_screen


async def test_start_shows_home_with_projects_button() -> None:
    message = AsyncMock()
    await start_handler(message)

    text = message.answer.call_args.args[0]
    [[button], _news] = message.answer.call_args.kwargs["reply_markup"].inline_keyboard
    assert text == HOME_TEXT
    assert button.callback_data == ProjectsCallback().pack()


async def test_projects_handler_shows_project_list() -> None:
    query = AsyncMock()
    await projects_handler(query)

    query.answer.assert_awaited_once()
    assert query.message.edit_text.call_args.args[0] == render_projects_screen()


async def test_about_screen_for_postbox() -> None:
    query = AsyncMock()
    await app_handler(query, AppCallback(app="postbox"))

    text = query.message.edit_text.call_args.args[0]
    assert text.startswith("📦 Postbox")
    assert "открытки" in text


async def test_unknown_app_falls_back_to_projects() -> None:  # direct call; the router filter skips unknown slugs
    query = AsyncMock()
    await app_handler(query, AppCallback(app="unknown"))

    assert query.message.edit_text.call_args.args[0] == render_projects_screen()


def _callback(data: str, bot: Bot) -> CallbackQuery:
    user = TelegramUser(id=1, is_bot=False, first_name="Test")
    message = Message(message_id=1, date=0, chat=Chat(id=1, type="private"), from_user=user, text="x").as_(bot)
    return CallbackQuery(id="1", from_user=user, chat_instance="1", data=data, message=message).as_(bot)


async def test_home_button_routes_to_home_not_about() -> None:
    """ "hub:home" also parses as AppCallback(app="home"); the router must pick the home handler."""
    bot = Bot(token="123456789:TEST_TOKEN")
    query = _callback(HomeCallback().pack(), bot)
    try:
        with patch.object(Bot, "__call__", new=AsyncMock(return_value=True)) as call:
            await router.propagate_event(update_type="callback_query", event=query, bot=bot)
    finally:
        await bot.session.close()
    texts = [getattr(c.args[0], "text", None) for c in call.await_args_list]
    assert HOME_TEXT in texts


async def test_feedback_cancel_button_reaches_feedback_handler() -> None:
    """ "hub:feedback_cancel" also parses as AppCallback(app="feedback_cancel")."""
    from hub_bot.telegram.callbacks import FeedbackCancelCallback
    from hub_bot.telegram.handlers import router as root_router

    bot = Bot(token="123456789:TEST_TOKEN")
    query = _callback(FeedbackCancelCallback().pack(), bot)
    state = AsyncMock()
    state.get_data.return_value = {"app_slug": "postbox"}
    try:
        with patch.object(Bot, "__call__", new=AsyncMock(return_value=True)):
            await root_router.propagate_event(update_type="callback_query", event=query, bot=bot, state=state)
    finally:
        await bot.session.close()
    state.clear.assert_awaited_once()
