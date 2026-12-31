from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, Update
from hub_kit.logs import request_scope

from hub_bot.telegram.handlers import router
from hub_bot.telegram.middleware import UserTrackingMiddleware


async def create_bot(token: str) -> Bot:
    """Create and configure the Telegram bot client."""
    bot = Bot(token=token)
    await bot.set_my_commands(
        commands=[
            BotCommand(command="start", description="Start the bot"),
            BotCommand(command="devices", description="Отслеживаемое устройство Asahi"),
            BotCommand(command="announcements", description="Подписка на объявления"),
            BotCommand(command="stats", description="Show statistics (admin only)"),
            BotCommand(command="broadcast", description="Разослать объявление (admin only)"),
        ]
    )
    return bot


class LoggedDispatcher(Dispatcher):
    """Every record about an update has its ID, whether updates are handled one by one or in tasks."""

    async def feed_update(self, bot: Bot, update: Update, **kwargs: Any) -> Any:
        # Not a middleware: aiogram writes about the update after all of them.
        with request_scope(f"tg-{update.update_id}"):
            return await super().feed_update(bot, update, **kwargs)


def create_dispatcher() -> Dispatcher:
    """Compose storage, middleware, and feature routers."""
    dispatcher = LoggedDispatcher(storage=MemoryStorage())
    dispatcher.update.middleware(UserTrackingMiddleware())
    dispatcher.include_router(router)
    return dispatcher
