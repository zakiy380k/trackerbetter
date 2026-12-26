from enum import Enum
from sqlalchemy import select

from db.models import UserSession
from sqlalchemy.ext.asyncio import AsyncSession

from core.activity.settings_repository import (
    SocialSettingsRepository,
)
from core.streaks.repository import StreakRepository


class InvitationResult(str, Enum):
    CREATED = "created"
    SELF_INVITE = "self_invite"
    USER_NOT_FOUND = "user_not_found"
    BUSINESS_NOT_CONNECTED = "business_not_connected"
    STREAKS_DISABLED = "streaks_disabled"
    ALREADY_PENDING = "already_pending"
    ALREADY_ACTIVE = "already_active"
    PAIR_EXISTS = "pair_exists"
    ACCEPTED = "accepted"
    INVALID_INVITATION = "invalid_invitation"

class InvitationService:

    def __init__(self, session: AsyncSession):
        self.session = session

        self.streaks = StreakRepository(session)

        self.settings = SocialSettingsRepository(
            session
        )
    async def _get_user(
        self,
        user_id: int,
    ) -> UserSession | None:

        stmt = select(UserSession).where(
            UserSession.bot_user_id == user_id
        )

        result = await self.session.execute(stmt)

        return result.scalar_one_or_none()


    async def _validate_users(
        self,
        inviter_id: int,
        invited_id: int,
    ) -> InvitationResult | None:

        if inviter_id == invited_id:
            return InvitationResult.SELF_INVITE

        inviter = await self._get_user(inviter_id)
        invited = await self._get_user(invited_id)

        if inviter is None or invited is None:
            return InvitationResult.USER_NOT_FOUND

        if not await self.settings.is_streaks_enabled(
            inviter_id
        ):
            return InvitationResult.STREAKS_DISABLED

        if not await self.settings.is_streaks_enabled(
            invited_id
        ):
            return InvitationResult.STREAKS_DISABLED

        return None