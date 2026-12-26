from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from db.social_models import ProcessedEvent


class ActivityRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def register_event(
            self,
            owner_id: int,
            chat_id: int,
            message_id: int,
    ) -> bool:

        stmt = (
            insert(ProcessedEvent)
            .values(
                owner_id=owner_id,
                chat_id=chat_id,
                message_id=message_id,
            )
            .on_conflict_do_nothing(
                constraint="uq_processed_event"
            )
            .returning(ProcessedEvent.id)
        )

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none() is not None

    