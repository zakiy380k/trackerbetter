import hashlib
import hmac

from datetime import datetime, timezone, timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from core.activity.events import MessageActivityEvent
from db.social_models import SocialEventHash


EVENT_TTL = timedelta(hours=48)


class EventDeduplicator:

    def __init__(
        self,
        session: AsyncSession,
        secret: str,
    ):
        if not secret:
            raise ValueError("Missing event hash secret")

        self.session = session
        self.secret = secret.encode("utf-8")

    def make_hash(
        self,
        event: MessageActivityEvent,
    ) -> str:

        payload = (
            f"trackerbetter:analytics:v1:"
            f"{event.owner_id}:"
            f"{event.chat_id}:"
            f"{event.message_id}"
        )

        return hmac.new(
            self.secret,
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    async def register_event(
        self,
        event: MessageActivityEvent,
    ) -> bool:

        if event.message_date.utcoffset() is None:
            return False

        now = datetime.now(timezone.utc)

        expires_at = event.message_date + EVENT_TTL

        if event.message_date > now:
            return False

        if expires_at <= now:
            return False

        stmt = (
            insert(SocialEventHash)
            .values(
                event_hash=self.make_hash(event),
                expires_at=expires_at,
            )
            .on_conflict_do_nothing(
                index_elements=["event_hash"]
            )
            .returning(SocialEventHash.event_hash)
        )

        result = await self.session.execute(stmt)

        return result.scalar_one_or_none() is not None