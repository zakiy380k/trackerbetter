from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from core.activity.events import MessageActivityEvent
from core.activity.repository import ActivityRepository

from core.activity.settings_repository import (
    SocialSettingsRepository,
)

from core.activity.statistics_repository import (
    StatisticsRepository,
)

from core.streaks.service import (
    StreakService,
    STREAK_TIMEZONE,
)

@dataclass(frozen=True)
class ActivityResult:
    processed: bool = False
    duplicate: bool = False
    streak_recorded: bool = False
    statistics_recorded: bool = False

ALLOWED_CONTENT_TYPES = frozenset({
    "text",
    "photo",
    "video",
    "voice",
    "video_note",
    "sticker",
    "document",
    "audio",
    "animation",
    "contact",
    "location",
    "venue",
    "dice",
})

class ActivityService:

    def __init__(self, session: AsyncSession):
        self.session = session

        self.events = ActivityRepository(session)

        self.settings = SocialSettingsRepository(
            session
        )

        self.statistics = StatisticsRepository(
            session
        )

        self.streaks = StreakService(session)

    @staticmethod
    def _validate_event(
        event: MessageActivityEvent,
    ) -> bool:

        if event.owner_id <= 0:
            return False

        if event.peer_id <= 0:
            return False

        if event.owner_id == event.peer_id:
            return False

        if event.chat_id != event.peer_id:
            return False

        if event.message_id <= 0:
            return False

        if event.sender_id not in (
            event.owner_id,
            event.peer_id,
        ):
            return False

        if event.content_type not in ALLOWED_CONTENT_TYPES:
            return False

        if event.message_date.utcoffset() is None:
            return False

        if event.message_date > datetime.now(timezone.utc):
            return False

        return True

    async def process_message(
        self,
        event: MessageActivityEvent,
    ) -> ActivityResult:

        if not self._validate_event(event):
            return ActivityResult()

        async with self.session.begin():

            settings = await self.settings.get(
                event.owner_id
            )

            if settings is None:
                return ActivityResult()

            if not (
                settings.streaks_enabled
                or settings.analytics_enabled
            ):
                return ActivityResult()

            registered = await self.events.register_event(
                owner_id=event.owner_id,
                chat_id=event.chat_id,
                message_id=event.message_id,
            )

            if not registered:
                return ActivityResult(
                    duplicate=True
                )

            streak_recorded = False
            statistics_recorded = False

            activity_date = event.message_date.astimezone(
                STREAK_TIMEZONE
            ).date()

            if settings.streaks_enabled:

                streak_recorded = (
                    await self.streaks.process_message(
                        owner_id=event.owner_id,
                        peer_id=event.peer_id,
                        sender_id=event.sender_id,
                        message_date=event.message_date,
                    )
                )

            if settings.analytics_enabled:

                await self.statistics.record_message(
                    event=event,
                    activity_date=activity_date,
                )

                statistics_recorded = True

            return ActivityResult(
                processed=True,
                duplicate=False,
                streak_recorded=streak_recorded,
                statistics_recorded=statistics_recorded,
            )