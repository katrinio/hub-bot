from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from hub_bot.applications.registry import APPS, HubApp
from hub_bot.telegram.callbacks import (
    AppCallback,
    BroadcastCancelCallback,
    BroadcastConfirmCallback,
    BroadcastSubscriptionCallback,
    FeedbackCallback,
    FeedbackCancelCallback,
    HomeCallback,
    LatestNewsCallback,
    ProjectsCallback,
)


def build_home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Доступные проекты", callback_data=ProjectsCallback().pack())],
            [InlineKeyboardButton(text="📣 Последняя новость", callback_data=LatestNewsCallback().pack())],
        ]
    )


def build_projects_keyboard() -> InlineKeyboardMarkup:
    """One row per project: a link to it and its about screen."""
    rows = [
        [
            InlineKeyboardButton(text=f"{app.emoji} {app.title}{' 🔒' if app.invite_only else ''}", url=app.url),
            InlineKeyboardButton(text="О проекте", callback_data=AppCallback(app=app.slug).pack()),
        ]
        for app in APPS
    ]
    rows.append([InlineKeyboardButton(text="← The Hub", callback_data=HomeCallback().pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_about_keyboard(app: HubApp) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Открыть {app.title} ↗", url=app.url)],
            [InlineKeyboardButton(text="💬 Обратная связь", callback_data=FeedbackCallback(app=app.slug).pack())],
            [InlineKeyboardButton(text="← Проекты", callback_data=ProjectsCallback().pack())],
        ]
    )


def build_feedback_form_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="Отмена", callback_data=FeedbackCancelCallback().pack())
        ]]
    )


def build_subscription_keyboard(enabled: bool) -> InlineKeyboardMarkup:
    """Button that flips the user's announcement subscription."""
    text = "🔕 Не присылать объявления" if enabled else "🔔 Снова получать объявления"
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text=text, callback_data=BroadcastSubscriptionCallback(enabled=not enabled).pack())
        ]]
    )


def build_broadcast_confirm_keyboard(message_id: int) -> InlineKeyboardMarkup:
    confirm = BroadcastConfirmCallback(message_id=message_id).pack()
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="Отправить", callback_data=confirm),
            InlineKeyboardButton(text="Отмена", callback_data=BroadcastCancelCallback().pack()),
        ]]
    )
