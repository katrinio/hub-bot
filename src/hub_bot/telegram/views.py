from hub_bot.applications.registry import HubApp


def render_app_screen(app: HubApp) -> str:
    """Render a project's about screen."""
    return f"{app.emoji} {app.title}\n\n{app.about}"
