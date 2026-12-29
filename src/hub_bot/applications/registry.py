from dataclasses import dataclass


@dataclass(frozen=True)
class HubApp:
    """An independent application listed in The Hub."""

    slug: str
    title: str
    emoji: str
    url: str
    about: str
    invite_only: bool = False


# A new project is one more entry here: it gets its own row of link + about buttons.
APPS = (
    HubApp(
        slug="postbox",
        title="Postbox",
        emoji="📦",
        url="https://postbox.finpipe.net/",
        about=(
            "Маленький трекер бумажной почты ✉️\n\n"
            "Записываешь письма и открытки, которые отправляешь и получаешь, с датами и комментариями. "
            'Больше никакой путаницы типа "а что было в прошлой открытке?". '
            "Войти можно через Telegram или Google."
        ),
    ),
    HubApp(
        slug="roll",
        title="Roll",
        emoji="🎞️",
        url="https://roll.finpipe.net/",
        about=(
            "Контрольные отпечатки плёнок 🎞️\n\n"
            "Загружаешь сканы, Roll собирает из них контрольный отпечаток и хранит его вместе с данными плёнки: "
            "плёнка, камера, дата. Сами сканы остаются у тебя на компьютере. "
            "Вход через Telegram, по приглашению.\n\n"
            "Нужно приглашение? Напиши через «Обратную связь»."
        ),
        invite_only=True,
    ),
)


def get_app(slug: str) -> HubApp | None:
    """Find a registered application by slug."""
    return next((app for app in APPS if app.slug == slug), None)
