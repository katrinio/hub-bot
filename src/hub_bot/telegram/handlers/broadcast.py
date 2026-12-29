import asyncio
import logging

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InaccessibleMessage, InlineKeyboardMarkup, Message, User
from sqlalchemy.exc import SQLAlchemyError

from hub_bot.config import get_admin_telegram_id
from hub_bot.db.connection import get_session
from hub_bot.db.repositories import BroadcastRepository, UserRepository
from hub_bot.telegram.callbacks import (
    BroadcastCancelCallback,
    BroadcastConfirmCallback,
    BroadcastSubscriptionCallback,
    LatestNewsCallback,
)
from hub_bot.telegram.keyboards import build_broadcast_confirm_keyboard, build_subscription_keyboard

logger = logging.getLogger(__name__)
router = Router(name=__name__)

SEND_INTERVAL_SECONDS = 0.05  # Telegram allows about 30 messages per second
ANNOUNCEMENTS_TEXT = "📣 Объявления The Hub\n\nНовости и обновления приложений."
_background_tasks: set[asyncio.Task[None]] = set()


def _is_admin(user: User | None) -> bool:
    admin_id = get_admin_telegram_id()
    return bool(admin_id and user and user.id == admin_id)


@router.message(Command("broadcast"))
async def broadcast_command_handler(message: Message) -> None:
    """Ask the admin to confirm sending the replied-to message to all subscribers."""
    if not _is_admin(message.from_user):
        await message.answer("Команда недоступна.")
        return
    source = message.reply_to_message
    if not source:
        await message.answer("Напиши объявление и ответь на него командой /broadcast.")
        return

    try:
        async with get_session() as session:
            recipients = await UserRepository.list_broadcast_recipients(session)
    except SQLAlchemyError as error:
        logger.error("Failed to count broadcast recipients: %s", type(error).__name__, exc_info=True)
        await message.answer("Не получилось получить список подписчиков. Попробуй позже.")
        return

    await source.reply(
        f"Разослать это сообщение? Получателей: {len(recipients)}.",
        reply_markup=build_broadcast_confirm_keyboard(source.message_id),
    )


@router.callback_query(BroadcastConfirmCallback.filter())
async def broadcast_confirm_handler(query: CallbackQuery, callback_data: BroadcastConfirmCallback, bot: Bot) -> None:
    await query.answer()
    if not _is_admin(query.from_user) or not query.message or isinstance(query.message, InaccessibleMessage):
        return

    # Removing the buttons first stops a second tap from starting a second broadcast.
    await query.message.edit_text("Рассылка запущена…")
    task = asyncio.create_task(send_broadcast(bot, query.message.chat.id, callback_data.message_id, query.from_user.id))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


@router.callback_query(BroadcastCancelCallback.filter())
async def broadcast_cancel_handler(query: CallbackQuery) -> None:
    await query.answer()
    if _is_admin(query.from_user) and query.message and not isinstance(query.message, InaccessibleMessage):
        await query.message.edit_text("Рассылка отменена.")


async def send_broadcast(bot: Bot, from_chat_id: int, message_id: int, admin_id: int) -> None:
    """Copy one message to every subscriber, then report the result to the admin."""
    try:
        async with get_session() as session:
            recipients = await UserRepository.list_broadcast_recipients(session)
            await BroadcastRepository.create(session, from_chat_id, message_id)
        keyboard = build_subscription_keyboard(enabled=True)
        sent = 0
        for chat_id in recipients:
            if await _deliver(bot, chat_id, from_chat_id, message_id, keyboard):
                sent += 1
            await asyncio.sleep(SEND_INTERVAL_SECONDS)
        report = f"Рассылка завершена.\nДоставлено: {sent}\nНе доставлено: {len(recipients) - sent}"
    except Exception as error:
        logger.error("Broadcast failed: %s", type(error).__name__, exc_info=True)
        report = "Рассылка прервалась из-за ошибки. Подробности в логах."
    await bot.send_message(admin_id, report)


async def _deliver(bot: Bot, chat_id: int, from_chat_id: int, message_id: int, keyboard: InlineKeyboardMarkup) -> bool:
    for _attempt in range(2):
        try:
            await bot.copy_message(chat_id, from_chat_id, message_id, reply_markup=keyboard)
            return True
        except TelegramRetryAfter as error:
            await asyncio.sleep(error.retry_after)
        except TelegramAPIError as error:
            # Usually the user blocked the bot or deleted their account.
            logger.info("Broadcast not delivered to %s: %s", chat_id, type(error).__name__)
            return False
    return False


@router.callback_query(LatestNewsCallback.filter())
async def latest_news_handler(query: CallbackQuery, bot: Bot) -> None:
    """Show the last announcement, for users who joined after it or lost it."""
    try:
        async with get_session() as session:
            news = await BroadcastRepository.get_latest(session)
    except SQLAlchemyError as error:
        logger.error("Failed to load latest news: %s", type(error).__name__, exc_info=True)
        await query.answer("Не получилось загрузить новость. Попробуй позже.", show_alert=True)
        return
    if not news:
        await query.answer("Новостей пока нет.", show_alert=True)
        return

    await query.answer()
    if not query.message or isinstance(query.message, InaccessibleMessage):
        return
    header = await query.message.answer(f"📣 Последняя новость от {news.created_at:%d.%m.%Y}")
    try:
        await bot.copy_message(query.message.chat.id, news.from_chat_id, news.message_id)
    except TelegramAPIError as error:
        # Usually the admin deleted the original message.
        logger.warning("Latest news not copied: %s", type(error).__name__)
        await header.edit_text("Не получилось показать последнюю новость.")


@router.message(Command("announcements"))
async def announcements_handler(message: Message) -> None:
    """Show the subscription toggle, for users who lost the last announcement."""
    if not message.from_user:
        return
    try:
        async with get_session() as session:
            user = await UserRepository.get_by_telegram_id(session, message.from_user.id)
    except SQLAlchemyError as error:
        logger.error("Failed to load subscription: %s", type(error).__name__, exc_info=True)
        await message.answer("Не получилось загрузить настройки. Попробуй позже.")
        return
    enabled = user.broadcast_enabled if user else True
    await message.answer(ANNOUNCEMENTS_TEXT, reply_markup=build_subscription_keyboard(enabled))


@router.callback_query(BroadcastSubscriptionCallback.filter())
async def subscription_handler(query: CallbackQuery, callback_data: BroadcastSubscriptionCallback) -> None:
    try:
        async with get_session() as session:
            await UserRepository.set_broadcast_enabled(session, query.from_user.id, callback_data.enabled)
    except SQLAlchemyError as error:
        logger.error("Failed to update subscription: %s", type(error).__name__, exc_info=True)
        await query.answer("Не получилось сохранить. Попробуй позже.", show_alert=True)
        return

    await query.answer("Объявления включены" if callback_data.enabled else "Больше не буду присылать объявления")
    if query.message and not isinstance(query.message, InaccessibleMessage):
        await query.message.edit_reply_markup(reply_markup=build_subscription_keyboard(callback_data.enabled))
