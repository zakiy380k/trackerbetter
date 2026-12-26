import logging
import os

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import UserSession
from db.social_models import SocialSettings

from core.activity.events import MessageActivityEvent

from core.activity.deduplication import (
    EventDeduplicator,
    EVENT_TTL,
)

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


logger = logging.getLogger(__name__)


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

        self.settings = SocialSettingsRepository(
            session
        )

        self.statistics = StatisticsRepository(
            session
        )

        self.streaks = StreakService(
            session
        )

    # ==================== VALIDATION ====================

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

    # ==================== BUSINESS ====================

    async def _peer_business_is_active(
        self,
        bot: Bot,
        peer_id: int,
    ) -> bool:

        result = await self.session.execute(
            select(UserSession.business_connection_id)
            .where(
                UserSession.bot_user_id == peer_id,
                UserSession.connection_type == "business",
            )
        )

        connection_id = result.scalar_one_or_none()

        if not connection_id:
            return False

        try:

            connection = await bot.get_business_connection(
                business_connection_id=connection_id
            )

            return (
                connection.is_enabled
                and connection.user.id == peer_id
            )

        except TelegramAPIError:
            return False

    # ==================== STATISTICS ====================

    async def _record_statistics(
        self,
        event: MessageActivityEvent,
        *,
        analytics_allowed: bool,
    ) -> tuple[bool, bool]:

        if not analytics_allowed:
            return False, False

        if os.getenv(
            "SOCIAL_ANALYTICS_ENABLED", "false"
        ).lower() != "true":
            return False, False

        secret = os.getenv(
            "SOCIAL_EVENT_HASH_KEY", ""
        )

        if not secret:
            return False, False

        try:

            start_at = datetime.fromisoformat(
                os.getenv(
                    "SOCIAL_ANALYTICS_START_AT", ""
                )
            )

            if start_at.utcoffset() is None:
                return False, False

            if event.message_date < start_at:
                return False, False

        except ValueError:
            return False, False

        if (
            event.message_date + EVENT_TTL
            <= datetime.now(timezone.utc)
        ):
            return False, False

        try:

            async with self.session.begin_nested():

                deduplicator = EventDeduplicator(
                    self.session,
                    secret,
                )

                registered = await deduplicator.register_event(
                    event
                )

                if not registered:
                    return False, True

                activity_date = event.message_date.astimezone(
                    STREAK_TIMEZONE
                ).date()

                # Статистика отправителя

                await self.statistics.record_message(
                    event=event,
                    activity_date=activity_date,
                )

                # Статистика получателя

                received_event = replace(
                    event,
                    owner_id=event.peer_id,
                    peer_id=event.owner_id,
                    chat_id=event.owner_id,
                )

                await self.statistics.record_message(
                    event=received_event,
                    activity_date=activity_date,
                )

                return True, False

        except Exception as exc:

            logger.warning(
                "[SocialAnalytics] Failed: %s",
                type(exc).__name__,
            )

            return False, False

    # ==================== MESSAGE PROCESSING ====================

    async def process_message(
        self,
        event: MessageActivityEvent,
        *,
        bot: Bot,
    ) -> ActivityResult:

        if not self._validate_event(event):
            return ActivityResult()

        # Обрабатываем только исходящие сообщения
        # владельца Business-подключения.

        if event.sender_id != event.owner_id:
            return ActivityResult()

        # Ограничиваем сбор участниками бета-версии.

        beta_ids = {
            value.strip()
            for value in os.getenv(
                "SOCIAL_BETA_USER_IDS", ""
            ).split(",")
            if value.strip()
        }

        if (
            str(event.owner_id) not in beta_ids
            or str(event.peer_id) not in beta_ids
        ):
            return ActivityResult()

        async with self.session.begin():

            pair = await self.streaks.repository.get_pair(
                event.owner_id,
                event.peer_id,
            )

            if pair is None:
                return ActivityResult()

            if pair.status != "active":
                return ActivityResult()

            if pair.accepted_at is None:
                return ActivityResult()

            if event.message_date < pair.accepted_at:
                return ActivityResult()

            # Предварительная проверка согласия.

            if not await self.settings.is_streaks_enabled(
                event.owner_id
            ):
                return ActivityResult()

            if not await self.settings.is_streaks_enabled(
                event.peer_id
            ):
                return ActivityResult()

            # Проверяем Business-подключение друга.

            if not await self._peer_business_is_active(
                bot,
                event.peer_id,
            ):
                return ActivityResult()

            # Блокируем пару на время изменения данных.

            pair = (
                await self.streaks.repository.get_pair_for_update(
                    event.owner_id,
                    event.peer_id,
                )
            )

            if pair is None or pair.status != "active":
                return ActivityResult()

            if pair.accepted_at is None:
                return ActivityResult()

            if event.message_date < pair.accepted_at:
                return ActivityResult()

            # Повторно получаем актуальные настройки.
            # Блокировка защищает от одновременного
            # изменения согласия во время записи.

            result = await self.session.execute(
                select(SocialSettings)
                .where(
                    SocialSettings.user_id.in_(
                        [
                            event.owner_id,
                            event.peer_id,
                        ]
                    )
                )
                .order_by(SocialSettings.user_id)
                .with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

            settings = result.scalars().all()

            if len(settings) != 2:
                return ActivityResult()

            if not all(
                item.streaks_enabled
                for item in settings
            ):
                return ActivityResult()

            analytics_allowed = all(
                item.analytics_enabled
                for item in settings
            )

            # ==================== STREAK ====================

            recorded = await self.streaks.process_message(
                owner_id=event.owner_id,
                peer_id=event.peer_id,
                sender_id=event.sender_id,
                message_date=event.message_date,
            )

            # ==================== ANALYTICS ====================

            statistics_recorded = False
            duplicate = False

            if recorded:

                statistics_recorded, duplicate = (
                    await self._record_statistics(
                        event,
                        analytics_allowed=analytics_allowed,
                    )
                )

            return ActivityResult(
                processed=recorded,
                streak_recorded=recorded,
                statistics_recorded=statistics_recorded,
                duplicate=duplicate,
            )