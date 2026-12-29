from hub_bot.applications.registry import HubApp
from hub_bot.telegram.views import render_app_screen, render_projects_screen


def test_about_screen_shows_title_and_about() -> None:
    app = HubApp(slug="test", title="Test App", emoji="🧪", url="https://example.com/", about="Просто тест.")
    assert render_app_screen(app) == "🧪 Test App\n\nПросто тест."


def test_projects_screen_shows_who_can_sign_up() -> None:
    lines = render_projects_screen().splitlines()
    assert "📦 Postbox: открыт для всех, пока есть места" in lines
    assert "🎞️ Roll: по приглашению" in lines


def test_about_screen_marks_invite_only_project() -> None:
    app = HubApp(
        slug="test", title="Test App", emoji="🧪", url="https://example.com/", about="Просто тест.", invite_only=True
    )

    assert render_app_screen(app) == "🧪 Test App · по приглашению\n\nПросто тест."
