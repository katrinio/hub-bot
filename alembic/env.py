# Add src to path so we can import hub_bot modules
import sys
from pathlib import Path

from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import Engine

from alembic import context

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from hub_bot.config import get_database_url
from hub_bot.db.models import Base
from hub_bot.logs import setup_logging

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Not to stdout: "alembic current" prints its result there, and the deploy shows it in a public log.
setup_logging(stream=sys.stderr)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    # Use DATABASE_URL from environment, not from alembic.ini
    url = get_database_url()

    # Convert aiosqlite:// to sqlite:// for offline migrations
    if url.startswith("sqlite+aiosqlite://"):
        url = url.replace("sqlite+aiosqlite://", "sqlite://")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    url = get_database_url()

    # Convert aiosqlite:// to sqlite:// for online migrations (Alembic needs sync driver)
    if url.startswith("sqlite+aiosqlite://"):
        url = url.replace("sqlite+aiosqlite://", "sqlite://")

    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = url
    configuration["sqlalchemy.hide_parameters"] = "true"

    connectable: Engine = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.StaticPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
