from hub_bot.applications.registry import APPS, HubApp, get_app
from hub_bot.telegram.callbacks import AppCallback, HomeCallback, LatestNewsCallback, ProjectsCallback
from hub_bot.telegram.keyboards import (
    build_about_keyboard,
    build_feedback_form_keyboard,
    build_home_keyboard,
    build_projects_keyboard,
)


def test_home_keyboard_opens_projects_and_news() -> None:
    [[projects], [news]] = build_home_keyboard().inline_keyboard
    assert projects.text == "Доступные проекты"
    assert projects.callback_data == ProjectsCallback().pack()
    assert news.callback_data == LatestNewsCallback().pack()


def test_projects_keyboard_has_link_and_about_per_project() -> None:
    rows = build_projects_keyboard().inline_keyboard
    assert len(rows) == len(APPS) + 1

    link, about = rows[0]
    assert link.text == "📦 Postbox"
    assert link.url == "https://postbox.finpipe.net/"
    assert about.text == "О проекте"
    assert about.callback_data == AppCallback(app="postbox").pack()

    assert rows[1][0].text == "🎞️ Roll 🔒"

    [back] = rows[-1]
    assert back.callback_data == HomeCallback().pack()


def test_new_project_gets_its_own_row(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    extra = HubApp(slug="next", title="Next", emoji="🧪", url="https://next.example/", about="...")
    monkeypatch.setattr("hub_bot.telegram.keyboards.APPS", (*APPS, extra))

    rows = build_projects_keyboard().inline_keyboard
    link, about = rows[len(APPS)]
    assert link.url == "https://next.example/"
    assert about.callback_data == AppCallback(app="next").pack()


def test_about_keyboard() -> None:
    app = get_app("postbox")
    assert app is not None
    open_row, feedback_row, back_row = build_about_keyboard(app).inline_keyboard
    assert open_row[0].url == app.url
    assert "Обратная связь" in feedback_row[0].text
    assert back_row[0].callback_data == ProjectsCallback().pack()


def test_feedback_form_keyboard_has_cancel() -> None:
    [[button]] = build_feedback_form_keyboard().inline_keyboard
    assert button.text == "Отмена"
