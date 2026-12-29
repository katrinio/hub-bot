from hub_bot.applications.registry import APPS, HubApp


def render_projects_screen() -> str:
    """Render the project list with who can sign up for each one."""
    lines = [
        f"{app.emoji} {app.title}: {'по приглашению' if app.invite_only else 'открыт для всех, пока есть места'}"
        for app in APPS
    ]
    return "\n".join(["Доступные проекты", "", *lines])


def render_app_screen(app: HubApp) -> str:
    """Render a project's about screen."""
    invite = " · по приглашению" if app.invite_only else ""
    return f"{app.emoji} {app.title}{invite}\n\n{app.about}"
