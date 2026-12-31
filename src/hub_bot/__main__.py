import asyncio
import logging
import sys

from hub_bot.config import ConfigError, get_bot_token, validate_admin_telegram_id
from hub_bot.db import close_db, init_db
from hub_bot.db.connection import ensure_db_directory
from hub_bot.dependency_updates import watch_dependency_updates
from hub_bot.logs import setup_logging
from hub_bot.telegram.bot import create_bot, create_dispatcher

setup_logging()
logger = logging.getLogger("hub_bot")  # not __main__


async def main() -> None:
    """Start polling."""
    try:
        # Validate configuration early
        token = get_bot_token()
        validate_admin_telegram_id()

        # Creates only the engine and no file, so a wrong DATABASE_URL leaves no directory behind
        await init_db()

        # Ensure database directory exists before the first connection
        ensure_db_directory()
    except ConfigError as e:
        logger.critical("Wrong configuration", extra={"error": e})
        sys.exit(1)

    bot = await create_bot(token)
    dp = create_dispatcher()

    updates = asyncio.create_task(watch_dependency_updates(bot))

    logger.info("Starting polling")
    try:
        await dp.start_polling(bot)
    except KeyboardInterrupt:
        logger.info("Polling stopped by user")
    finally:
        updates.cancel()
        await bot.session.close()
        await close_db()
        logger.info("Bot session closed")


if __name__ == "__main__":
    asyncio.run(main())
