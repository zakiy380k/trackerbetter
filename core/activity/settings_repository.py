from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from db.social_models import SocialSettings


class SocialSettingsRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(
        self,
        user_id: int,
    ) -> SocialSettings | None:

        return await self.session.get(
            SocialSettings,
            user_id,
        )

    async def get_or_create(
        self,
        user_id: int,
    ) -> SocialSettings:

        stmt = (
            insert(SocialSettings)
            .values(user_id=user_id)
            .on_conflict_do_nothing(
                index_elements=["user_id"]
            )
        )

        await self.session.execute(stmt)

        result = await self.session.execute(
            select(SocialSettings).where(
                SocialSettings.user_id == user_id
            )
        )

        return result.scalar_one()

    async def set_streaks_enabled(
        self,
        user_id: int,
        enabled: bool,
    ) -> None:

        stmt = (
            insert(SocialSettings)
            .values(
                user_id=user_id,
                streaks_enabled=enabled,
            )
            .on_conflict_do_update(
                index_elements=["user_id"],
                set_={"streaks_enabled": enabled},
            )
        )

        await self.session.execute(stmt)

    async def set_analytics_enabled(
        self,
        user_id: int,
        enabled: bool,
    ) -> None:

        stmt = (
            insert(SocialSettings)
            .values(
                user_id=user_id,
                analytics_enabled=enabled,
            )
            .on_conflict_do_update(
                index_elements=["user_id"],
                set_={"analytics_enabled": enabled},
            )
        )

        await self.session.execute(stmt)

    async def is_streaks_enabled(
        self,
        user_id: int,
    ) -> bool:

        settings = await self.get(user_id)

        return (
            settings is not None
            and settings.streaks_enabled
        )