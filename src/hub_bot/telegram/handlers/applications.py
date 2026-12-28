import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InaccessibleMessage, Message
from hub_bot.applications.registry import get_app
from hub_bot.config import get_postbox_url
from hub_bot.telegram.callbacks import AppCallback, HomeCallback
from hub_bot.telegram.keyboards import (
    build_app_keyboard,
    build_app_menu,
    build_back_to_hub,
)
from hub_bot.telegram.texts import HOME_TEXT
from hub_bot.telegram.views import render_app_screen

logger = logging.getLogger(__name__)
router = Router(name=__name__)

@router.message(Command("start"))
async def start_handler(message: Message) -> None:
    await message.answer(HOME_TEXT, reply_markup=build_app_menu())


@router.callback_query(AppCallback.filter())
async def app_handler(query: CallbackQuery, callback_data: AppCallback) -> None:
    await query.answer()
    if not query.message or isinstance(query.message, InaccessibleMessage):
        return

    app = get_app(callback_data.app)
    if not app:
        await query.message.edit_text(HOME_TEXT, reply_markup=build_app_menu())
        return

    if not app.entry_path:
        screen = render_app_screen(app)
        await query.message.edit_text(
            f"{screen}\n\nИнтеграция будет подключена в следующем обновлении.",
            reply_markup=build_app_keyboard(app),
        )
        return

    postbox_url = get_postbox_url()
    if not postbox_url:
        logger.error("POSTBOX_URL not configured")
        await query.message.edit_text(
            "Приложение сейчас недоступно.\n\nПопробуй немного позже.",
            reply_markup=build_back_to_hub(),
        )
        return

    screen = render_app_screen(app)
    await query.message.edit_text(
        f"{screen}\n\nВойди в приложение через Google или Telegram.",
        reply_markup=build_app_keyboard(app, f"{postbox_url}/{app.entry_path}"),
    )


@router.callback_query(HomeCallback.filter())
async def home_handler(query: CallbackQuery, callback_data: HomeCallback) -> None:
    await query.answer()
    if query.message and not isinstance(query.message, InaccessibleMessage):
        await query.message.edit_text(HOME_TEXT, reply_markup=build_app_menu())
