from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from core.streaks.repository import StreakRepository

from core.streaks.calculator import (
    calculate_streak,
    calculate_best_streak,
)

from core.activity.settings_repository import (
    SocialSettingsRepository,
)


STREAK_TIMEZONE = ZoneInfo("Europe/Kyiv")
MIN_VISIBLE_STREAK = 3

@dataclass(frozen=True)
class StreakInfo:
    pair_id: int
    peer_id: int

    current_streak: int
    best_streak: int

    my_activity_today: bool
    peer_activity_today: bool

    today_completed: bool
    flame_visible: bool

class StreakService:

    def __init__(self, session: AsyncSession):
        self.session = session

        self.repository = StreakRepository(
            session
        )

        self.settings = SocialSettingsRepository(
            session
        )

    async def process_message(
        self,
        owner_id: int,
        peer_id: int,
        sender_id: int,
        message_date: datetime,
    ) -> bool:

        if owner_id == peer_id:
            return False

        if sender_id not in (owner_id, peer_id):
            return False

        if message_date.utcoffset() is None:
            raise ValueError(
                "Message date must be timezone-aware"
            )

        if message_date > datetime.now(timezone.utc):
            return False

        pair = await self.repository.get_pair_for_update(
            owner_id,
            peer_id,
        )

        if pair is None:
            return False

        if pair.status != "active":
            return False

        if pair.accepted_at is None:
            return False

        if message_date < pair.accepted_at:
            return False

        if not await self.settings.is_streaks_enabled(
            owner_id
        ):
            return False

        if not await self.settings.is_streaks_enabled(
            peer_id
        ):
            return False

        activity_date = message_date.astimezone(
            STREAK_TIMEZONE
        ).date()

        await self.repository.mark_activity(
            pair=pair,
            sender_id=sender_id,
            activity_date=activity_date,
        )

        return True

    async def get_streak_info(
        self,
        pair_id: int,
        user_id: int,
    ) -> StreakInfo | None:

        pair = await self.repository.get_pair_by_id(
            pair_id
        )

        if pair is None:
            return None

        if user_id not in (
            pair.user_a_id,
            pair.user_b_id,
        ):
            return None

        if pair.status != "active":
            return None

        is_user_a = user_id == pair.user_a_id

        peer_id = (
            pair.user_b_id
            if is_user_a
            else pair.user_a_id
        )

        if not await self.settings.is_streaks_enabled(
            user_id
        ):
            return None

        if not await self.settings.is_streaks_enabled(
            peer_id
        ):
            return None

        today = datetime.now(
            STREAK_TIMEZONE
        ).date()

        completed_days = (
            await self.repository.get_completed_days(
                pair_id
            )
        )

        completed_days = [
            day for day in completed_days
            if day <= today
        ]

        current = calculate_streak(
            completed_days,
            today,
        )

        best = calculate_best_streak(
            completed_days
        )

        activity = (
            await self.repository.get_daily_activity(
                pair_id,
                today,
            )
        )

        a_active = (
            bool(activity.a_active)
            if activity is not None
            else False
        )

        b_active = (
            bool(activity.b_active)
            if activity is not None
            else False
        )

        return StreakInfo(
            pair_id=pair.id,
            peer_id=peer_id,

            current_streak=current,
            best_streak=best,

            my_activity_today=(
                a_active if is_user_a else b_active
            ),

            peer_activity_today=(
                b_active if is_user_a else a_active
            ),

            today_completed=a_active and b_active,

            flame_visible=(
                current >= MIN_VISIBLE_STREAK
            ),
        )

    async def get_user_streaks(
        self,
        user_id: int,
    ) -> list[StreakInfo]:

        pairs = await self.repository.get_user_pairs(
            user_id,
            status="active",
        )

        streaks = []

        for pair in pairs:

            info = await self.get_streak_info(
                pair.id,
                user_id,
            )

            if info is not None:
                streaks.append(info)

        streaks.sort(
            key=lambda item: item.current_streak,
            reverse=True,
        )

        return streaks