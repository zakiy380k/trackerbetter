import hashlib
import re
import secrets

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.social_models import SocialInviteLink


INVITE_TTL = timedelta(hours=24)


class InviteLinkRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    async def create(self, owner_id: int) -> str:
        token = secrets.token_urlsafe(32)

        invite = SocialInviteLink(
            token_hash=self.hash_token(token),
            owner_id=owner_id,
            expires_at=datetime.now(timezone.utc) + INVITE_TTL,
        )

        self.session.add(invite)
        await self.session.flush()
        return token

    async def get_active(
        self,
        token: str,
        *,
        for_update: bool = False,
    ) -> SocialInviteLink | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None

        stmt = select(SocialInviteLink).where(
            SocialInviteLink.token_hash == self.hash_token(token),
            SocialInviteLink.used_at.is_(None),
            SocialInviteLink.expires_at > func.now(),
        )

        if for_update:
            stmt = stmt.with_for_update()

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
