from enum import Enum
from sqlalchemy import select

from db.models import UserSession
from sqlalchemy.ext.asyncio import AsyncSession

from core.activity.settings_repository import (
    SocialSettingsRepository,
)
from core.streaks.repository import StreakRepository
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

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
    BUSINESS_CHECK_FAILED = "business_check_failed"
    DECLINED = "declined"

class InvitationService:

    def __init__(
        self,
        session: AsyncSession,
        bot: Bot,
    ):
        self.session = session
        self.bot = bot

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

        for user in (inviter, invited):

            if not await self.settings.is_streaks_enabled(
                user.bot_user_id
            ):
                return InvitationResult.STREAKS_DISABLED

            business_error = await self._validate_business(
                user
            )

            if business_error is not None:
                return business_error

        return None


    async def _validate_business(
        self,
        user: UserSession,
    ) -> InvitationResult | None:

        if user.connection_type != "business":
            return InvitationResult.BUSINESS_NOT_CONNECTED

        if not user.business_connection_id:
            return InvitationResult.BUSINESS_NOT_CONNECTED

        try:
            connection = await self.bot.get_business_connection(
                business_connection_id=user.business_connection_id
            )

        except TelegramAPIError:
            return InvitationResult.BUSINESS_CHECK_FAILED

        if not connection.is_enabled:
            return InvitationResult.BUSINESS_NOT_CONNECTED

        if connection.user.id != user.bot_user_id:
            return InvitationResult.BUSINESS_NOT_CONNECTED

        return None


    async def create_invitation(
        self,
        inviter_id: int,
        invited_id: int,
    ) -> tuple[InvitationResult, int | None]:

        validation_error = await self._validate_users(
            inviter_id,
            invited_id,
        )

        if validation_error is not None:
            return validation_error, None

        existing_pair = await self.streaks.get_pair(
            inviter_id,
            invited_id,
        )

        if existing_pair is not None:

            if existing_pair.status == "active":
                return InvitationResult.ALREADY_ACTIVE, None

            if existing_pair.status == "pending":
                return InvitationResult.ALREADY_PENDING, None

            return InvitationResult.PAIR_EXISTS, None

        pair = await self.streaks.create_pair(
            inviter_id,
            invited_id,
        )

        if pair is None:
            return InvitationResult.PAIR_EXISTS, None

        return InvitationResult.CREATED, pair.id


    async def accept_invitation(
        self,
        pair_id: int,
        user_id: int,
    ) -> InvitationResult:

        pair = await self.streaks.get_pair_by_id(
            pair_id
        )

        if pair is None:
            return InvitationResult.INVALID_INVITATION

        if pair.status != "pending":
            return InvitationResult.INVALID_INVITATION

        if user_id not in (
            pair.user_a_id,
            pair.user_b_id,
        ):
            return InvitationResult.INVALID_INVITATION

        if pair.invited_by == user_id:
            return InvitationResult.INVALID_INVITATION

        validation_error = await self._validate_users(
            pair.user_a_id,
            pair.user_b_id,
        )

        if validation_error is not None:
            return validation_error

        accepted = await self.streaks.accept_pair(
            pair_id,
            user_id,
        )

        if not accepted:
            return InvitationResult.INVALID_INVITATION

        return InvitationResult.ACCEPTED


    async def decline_invitation(
        self,
        pair_id: int,
        user_id: int,
    ) -> InvitationResult:

        declined = await self.streaks.decline_pair(
            pair_id,
            user_id,
        )

        if not declined:
            return InvitationResult.INVALID_INVITATION

        return InvitationResult.DECLINED