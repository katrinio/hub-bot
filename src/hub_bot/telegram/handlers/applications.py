from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InaccessibleMessage, Message

from hub_bot.applications.registry import APPS, get_app
from hub_bot.telegram.callbacks import AppCallback, HomeCallback, ProjectsCallback
from hub_bot.telegram.keyboards import build_about_keyboard, build_home_keyboard, build_projects_keyboard
from hub_bot.telegram.texts import HOME_TEXT
from hub_bot.telegram.views import render_app_screen, render_projects_screen

router = Router(name=__name__)


@router.message(Command("start"))
async def start_handler(message: Message) -> None:
    await message.answer(HOME_TEXT, reply_markup=build_home_keyboard())


@router.callback_query(HomeCallback.filter(F.action == "home"))
async def home_handler(query: CallbackQuery, callback_data: HomeCallback) -> None:
    await query.answer()
    if query.message and not isinstance(query.message, InaccessibleMessage):
        await query.message.edit_text(HOME_TEXT, reply_markup=build_home_keyboard())


@router.callback_query(ProjectsCallback.filter())
async def projects_handler(query: CallbackQuery) -> None:
    await query.answer()
    if query.message and not isinstance(query.message, InaccessibleMessage):
        await query.message.edit_text(render_projects_screen(), reply_markup=build_projects_keyboard())


# Known slugs only: other one-field "hub:*" callbacks (home, feedback_cancel) also parse as AppCallback.
@router.callback_query(AppCallback.filter(F.app.in_({app.slug for app in APPS})))
async def app_handler(query: CallbackQuery, callback_data: AppCallback) -> None:
    """Show the project's about screen."""
    await query.answer()
    if not query.message or isinstance(query.message, InaccessibleMessage):
        return

    app = get_app(callback_data.app)
    if not app:
        await query.message.edit_text(render_projects_screen(), reply_markup=build_projects_keyboard())
        return
    await query.message.edit_text(render_app_screen(app), reply_markup=build_about_keyboard(app))
