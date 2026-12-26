from sqlalchemy import text

from db.base import engine, Base
from db.models import UserSession, SavedMessage

from db.social_models import (
    SocialEventHash,
    SocialSettings,
    StreakPair,
    StreakDailyActivity,
    DailyChatStats,
    ProcessedEvent,
    SocialInviteLink,
)


SOCIAL_TABLES = (
    SocialSettings.__tablename__,
    StreakPair.__tablename__,
    StreakDailyActivity.__tablename__,
    DailyChatStats.__tablename__,
    ProcessedEvent.__tablename__,
    SocialEventHash.__tablename__,
    SocialInviteLink.__tablename__,
)


async def init_db():
    async with engine.begin() as conn:

        # Создаём отсутствующие таблицы
        await conn.run_sync(Base.metadata.create_all)

        if conn.dialect.name != "postgresql":
            return

        # Определяем существующие публичные роли
        result = await conn.execute(
            text("""
                SELECT rolname
                FROM pg_roles
                WHERE rolname IN ('anon', 'authenticated')
            """)
        )

        roles = ["PUBLIC"]

        roles.extend(
            f'"{role}"'
            for role in result.scalars().all()
        )

        grantees = ", ".join(roles)

        # Защищаем только таблицы нового модуля
        for table in SOCIAL_TABLES:

            table_ref = f'public."{table}"'

            await conn.execute(
                text(
                    f"ALTER TABLE {table_ref} "
                    "ENABLE ROW LEVEL SECURITY"
                )
            )

            await conn.execute(
                text(
                    f"REVOKE ALL PRIVILEGES ON TABLE "
                    f"{table_ref} FROM {grantees}"
                )
            )
