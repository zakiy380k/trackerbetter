import asyncio
import logging
import time
from sqlalchemy import func
from db.social_models import SocialEventHash
from sqlalchemy import delete

from db.session import AsyncSessionLocal
from db.models import SavedMessage

logger = logging.getLogger(__name__)

# Сообщения хранятся 14 дней
MESSAGE_RETENTION_DAYS = 14

# Проверяем очистку раз в 24 часа
CLEANUP_INTERVAL = 24 * 60 * 60


async def cleanup_old_saved_messages():
    """
    Удаляет сообщения из saved_messages,
    дата которых старше 14 дней.

    Остальные таблицы БД не затрагиваются.
    """

    cutoff_timestamp = int(
        time.time() - MESSAGE_RETENTION_DAYS * 24 * 60 * 60
    )

    async with AsyncSessionLocal() as session:
        try:
            result = await session.execute(
                delete(SavedMessage).where(
                    SavedMessage.date < cutoff_timestamp
                )
            )

            deleted_count = result.rowcount or 0

            await session.commit()

            logger.info(
                "🧹 Очистка saved_messages: удалено %s сообщений старше %s дней",
                deleted_count,
                MESSAGE_RETENTION_DAYS,
            )

        except Exception:
            await session.rollback()
            logger.exception("❌ Ошибка при очистке saved_messages")


async def cleanup_loop():
    """
    Запускает очистку saved_messages каждые 24 часа.
    """

    while True:
        try:
            await cleanup_old_saved_messages()
        except Exception:
            logger.exception("❌ Ошибка cleanup_loop")

        await asyncio.sleep(CLEANUP_INTERVAL)

SOCIAL_CLEANUP_INTERVAL = 300


async def cleanup_social_event_hashes():

    async with AsyncSessionLocal() as session:

        await session.execute(
            delete(SocialEventHash).where(
                SocialEventHash.expires_at <= func.now()
            )
        )

        await session.commit()


async def social_event_cleanup_loop():

    while True:

        try:
            await cleanup_social_event_hashes()

        except Exception as exc:
            logger.warning(
                "[SocialCleanup] Failed: %s",
                type(exc).__name__,
            )

        await asyncio.sleep(SOCIAL_CLEANUP_INTERVAL)