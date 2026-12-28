from hub_bot.applications.registry import HubApp
from hub_bot.telegram.views import render_app_screen


def test_about_screen_shows_title_and_about() -> None:
    app = HubApp(slug="test", title="Test App", emoji="🧪", url="https://example.com/", about="Просто тест.")
    assert render_app_screen(app) == "🧪 Test App\n\nПросто тест."
