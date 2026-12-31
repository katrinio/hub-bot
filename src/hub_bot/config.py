import os
from contextlib import suppress

from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

load_dotenv()


class ConfigError(ValueError):
    """A wrong setting. The message goes to the log, so it must not quote the value."""


def get_bot_token() -> str:
    """Read Telegram bot token from environment."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        msg = (
            "TELEGRAM_BOT_TOKEN not found. Add it to .env file or set as environment variable:\n"
            "  export TELEGRAM_BOT_TOKEN=your_bot_token_here\n"
            "  poetry run python -m hub_bot"
        )
        raise ConfigError(msg)
    return token


def get_github_token() -> str:
    """Return the read-only GitHub token, or an empty string when dependency updates are off."""
    return os.environ.get("GITHUB_PR_TOKEN", "").strip()


def get_admin_telegram_id() -> int | None:
    """Return the configured administrator ID, or None when unavailable."""
    admin_id = os.environ.get("ADMIN_TELEGRAM_ID", "").strip()
    if not admin_id:
        return None
    try:
        return int(admin_id)
    except ValueError:
        return None


def get_database_url() -> str:
    """Read and check the SQLAlchemy database URL."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        msg = (
            "DATABASE_URL not found. Add it to .env file:\n"
            "  export DATABASE_URL='sqlite+aiosqlite:///./data/hub.db'\n"
            "  poetry run python -m hub_bot"
        )
        raise ConfigError(msg)
    with suppress(ArgumentError, ValueError):
        parsed = make_url(url)
        # With two slashes instead of three a part of the path becomes the host.
        if parsed.get_backend_name() != "sqlite" or not (parsed.host or parsed.username or parsed.password):
            return url
    # Raised out here, so that the error of the parser is not in its context: it may quote a part of the password.
    raise ConfigError("DATABASE_URL is not a valid database URL")


def get_app_timezone() -> str:
    """Return the timezone used for calendar-based statistics."""
    return os.environ.get("APP_TIMEZONE", "Europe/Belgrade").strip() or "Europe/Belgrade"


def validate_admin_telegram_id() -> None:
    """Validate an optional administrator ID during startup."""
    admin_id = os.environ.get("ADMIN_TELEGRAM_ID", "").strip()
    if not admin_id:
        return
    try:
        int(admin_id)
    except ValueError:
        raise ConfigError("Invalid ADMIN_TELEGRAM_ID: must be a number") from None
