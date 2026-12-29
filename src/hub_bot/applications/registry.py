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
            "Записывай, какие письма и открытки отправляешь и получаешь. "
            "Добавляй даты и заметки, чтобы потом вспомнить, что было в прошлой открытке.\n\n"
            "Вход через Telegram или Google."
        ),
    ),
    HubApp(
        slug="roll",
        title="Roll",
        emoji="🎞️",
        url="https://roll.finpipe.net/",
        about=(
            "Загрузи сканы, и Roll соберёт из них контрольный отпечаток. "
            "Рядом можно сохранить название плёнки, камеру и дату съёмки. "
            "Сами сканы останутся у тебя на компьютере.\n\n"
            "Вход через Telegram. За приглашением напиши через «Обратную связь»."
        ),
        invite_only=True,
    ),
    HubApp(
        slug="look",
        title="Look at Me",
        emoji="👕",
        url="https://look.finpipe.net/",
        about=(
            "Преврати фото своих вещей в аккуратные рисунки — на них сразу видно фасон и силуэт. "
            "На вкладке «Гид» найдёшь готовый промпт для нейросети и советы по съёмке.\n\n"
            "Ищи вещи по категории и цвету, собирай образы на полотне и сохраняй любимые сочетания. "
            "Твой гардероб и образы видишь только ты.\n\n"
            "Вход через Telegram. За приглашением напиши через «Обратную связь»."
        ),
        invite_only=True,
    ),
)


def get_app(slug: str) -> HubApp | None:
    """Find a registered application by slug."""
    return next((app for app in APPS if app.slug == slug), None)
