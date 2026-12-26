from datetime import date, datetime, timezone

from sqlalchemy import select, update, or_, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from db.social_models import (
    StreakPair,
    StreakDailyActivity,
)


class StreakRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_pair(self,
                       first_user_id: int,
                       second_user_id: int) -> StreakPair | None:

        user_a_id, user_b_id = sorted(
            (first_user_id, second_user_id)
        )
        stmt = select(StreakPair).where(
            StreakPair.user_a_id == user_a_id,
            StreakPair.user_b_id == user_b_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_pair_by_id(
            self,
            pair_id: int,
    ) -> StreakPair | None:
        return await self.session.get(StreakPair, pair_id)

    async def create_pair(
        self,
        inviter_id: int,
        invited_id: int,
    ) -> StreakPair | None:

        if inviter_id == invited_id:
            raise ValueError(
                "Cannot create a streak with yourself"
            )

        user_a_id, user_b_id = sorted(
            (inviter_id, invited_id)
        )

        stmt = (
            insert(StreakPair)
            .values(
                user_a_id=user_a_id,
                user_b_id=user_b_id,
                invited_by=inviter_id,
                status="pending",
            )
            .on_conflict_do_nothing(
               index_elements=["user_a_id", "user_b_id"]
            )
            .returning(StreakPair)
        )

        result = await self.session.execute(stmt)

        return result.scalar_one_or_none()


    async def get_user_pairs(self, user_id:int, status:str = "active") -> list[StreakPair]:
        stmt = (
            select(StreakPair)
            .where(
                or_(
                    StreakPair.user_a_id == user_id,
                    StreakPair.user_b_id == user_id,
                ),
                StreakPair.status == status
            )
            .order_by(StreakPair.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def accept_pair(self, pair_id: int, user_id: int) -> bool:
        stmt = (
            update(StreakPair)
            .where(
                StreakPair.id == pair_id,
                StreakPair.status == "pending",
                StreakPair.invited_by != user_id,
                or_(
                    StreakPair.user_a_id == user_id,
                    StreakPair.user_b_id == user_id,
                ),
            )
            .values(status="active", accepted_at=func.now(),
                    )
            .returning(StreakPair.id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none() is not None


    async def mark_activity(
        self,
        pair: StreakPair,
        sender_id: int,
        activity_date: date,
    ) -> None:

        if pair.status != "active":
            return

        if sender_id not in (
            pair.user_a_id,
            pair.user_b_id,
        ):
            raise ValueError("Sender is not a pair member")

        a_active = sender_id == pair.user_a_id
        b_active = sender_id == pair.user_b_id

        stmt = insert(StreakDailyActivity).values(
            pair_id=pair.id,
            activity_date=activity_date,
            a_active=a_active,
            b_active=b_active,
        )

        stmt = stmt.on_conflict_do_update(
            constraint="uq_streak_daily_activity",
            set_={
                "a_active": or_(
                    StreakDailyActivity.a_active,
                    stmt.excluded.a_active,
                ),
                "b_active": or_(
                    StreakDailyActivity.b_active,
                    stmt.excluded.b_active,
                ),
            },
        )

        await self.session.execute(stmt)

        complete_stmt = (
            update(StreakDailyActivity)
            .where(
                StreakDailyActivity.pair_id == pair.id,
                StreakDailyActivity.activity_date == activity_date,
                StreakDailyActivity.a_active.is_(True),
                StreakDailyActivity.b_active.is_(True),
                StreakDailyActivity.completed_at.is_(None),
            )
            .values(completed_at=func.now())
        )

        await self.session.execute(complete_stmt)


    async def get_completed_days(
        self,
        pair_id: int,
    ) -> list[date]:

        stmt = select(
            StreakDailyActivity.activity_date
        ).where(
            StreakDailyActivity.pair_id == pair_id,
            StreakDailyActivity.a_active.is_(True),
            StreakDailyActivity.b_active.is_(True),
        )

        result = await self.session.execute(stmt)

        return list(result.scalars().all())


    async def get_daily_activity(
        self,
        pair_id: int,
        activity_date: date,
    ) -> StreakDailyActivity | None:

        stmt = select(StreakDailyActivity).where(
            StreakDailyActivity.pair_id == pair_id,
            StreakDailyActivity.activity_date == activity_date,
        )

        result = await self.session.execute(stmt)

        return result.scalar_one_or_none()

    


    async def decline_pair(
        self,
        pair_id: int,
        user_id: int,
    ) -> bool:

        stmt = (
            update(StreakPair)
            .where(
                StreakPair.id == pair_id,
                StreakPair.status == "pending",
                StreakPair.invited_by != user_id,
                or_(
                    StreakPair.user_a_id == user_id,
                    StreakPair.user_b_id == user_id,
                ),
            )
            .values(status="declined")
            .returning(StreakPair.id)
        )

        result = await self.session.execute(stmt)

        return result.scalar_one_or_none() is not None

    async def get_pair_for_update(
        self,
        first_user_id: int,
        second_user_id: int,
    ) -> StreakPair | None:

        user_a_id, user_b_id = sorted(
            (first_user_id, second_user_id)
        )

        stmt = (
            select(StreakPair)
            .where(
                StreakPair.user_a_id == user_a_id,
                StreakPair.user_b_id == user_b_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        result = await self.session.execute(stmt)

        return result.scalar_one_or_none()