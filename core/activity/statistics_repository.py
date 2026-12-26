from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from db.social_models import DailyChatStats
from core.activity.events import MessageActivityEvent


class StatisticsRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def record_message(
        self,
        event: MessageActivityEvent,
        activity_date: date,
    ) -> None:

        outgoing = event.is_outgoing

        counters = {
            "messages_sent": int(outgoing),
            "messages_received": int(not outgoing),

            "photos_sent": int(
                outgoing and event.content_type == "photo"
            ),

            "videos_sent": int(
                outgoing and event.content_type == "video"
            ),

            "stickers_sent": int(
                outgoing and event.content_type == "sticker"
            ),

            "voice_messages_sent": int(
                outgoing and event.content_type == "voice"
            ),

            "video_notes_sent": int(
                outgoing and event.content_type == "video_note"
            ),

            "documents_sent": int(
                outgoing and event.content_type == "document"
            ),

            "voice_duration_seconds": (
                max(0, event.voice_duration)
                if outgoing and event.content_type == "voice"
                else 0
            ),
        }

        stmt = insert(DailyChatStats).values(
            owner_id=event.owner_id,
            peer_id=event.peer_id,
            activity_date=activity_date,
            **counters,
        )

        stmt = stmt.on_conflict_do_update(
            constraint="uq_daily_chat_stats",
            set_={
                name: getattr(DailyChatStats, name)
                + getattr(stmt.excluded, name)

                for name in counters
            },
        )

        await self.session.execute(stmt)