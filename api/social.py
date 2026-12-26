from dataclasses import asdict
from datetime import datetime
from zoneinfo import ZoneInfo
from aiogram import Bot
import os
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)

from datetime import date, timedelta
from sqlalchemy import func
from db.social_models import DailyChatStats

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import TelegramUser, get_current_user
from api.dependencies import get_db

from api.schemas import (
    SettingsUpdate,
    InvitationCreate,
)

from db.models import UserSession

from core.activity.settings_repository import (
    SocialSettingsRepository,
)

from core.streaks.repository import StreakRepository
from core.streaks.service import StreakService

from core.streaks.invitations import (
    InvitationService,
    InvitationResult,
)


router = APIRouter(
    prefix="/api/social",
    tags=["Social"],
)

async def get_registered_user(
    user: TelegramUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> TelegramUser:
    if os.getenv("SOCIAL_API_ENABLED", "false").lower() != "true":
        raise HTTPException(
            status_code=503,
            detail="Social API disabled",
        )

    beta_ids = {
        value.strip()
        for value in os.getenv(
            "SOCIAL_BETA_USER_IDS", ""
        ).split(",")
        if value.strip()
    }

    if str(user.id) not in beta_ids:
        raise HTTPException(
            status_code=403,
            detail="Social beta unavailable",
        )
    result = await session.execute(
        select(UserSession).where(
            UserSession.bot_user_id == user.id
        )
    )

    if result.scalar_one_or_none() is None:

        raise HTTPException(
            status_code=403,
            detail="Registration required",
        )

    return user

@router.get("/me")
async def get_me(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    result = await session.execute(
        select(UserSession).where(
            UserSession.bot_user_id == user.id
        )
    )

    account = result.scalar_one()

    repository = SocialSettingsRepository(session)

    settings = await repository.get(user.id)

    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "username": user.username,
        "photo_url": user.photo_url,

        "business_configured": (
            account.connection_type == "business"
            and bool(account.business_connection_id)
        ),

        "streaks_enabled": (
            settings.streaks_enabled
            if settings else False
        ),

        "analytics_enabled": (
            settings.analytics_enabled
            if settings else False
        ),
    }

@router.get("/streaks")
async def get_streaks(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    service = StreakService(session)

    streaks = await service.get_user_streaks(
        user.id
    )

    return [
        asdict(streak)
        for streak in streaks
    ]

@router.get("/streaks/{pair_id}")
async def get_streak(
    pair_id: int,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    service = StreakService(session)

    info = await service.get_streak_info(
        pair_id=pair_id,
        user_id=user.id,
    )

    if info is None:

        raise HTTPException(
            status_code=404,
            detail="Streak not found",
        )

    return asdict(info)
@router.get("/invitations")
async def get_invitations(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    repository = StreakRepository(session)

    pairs = await repository.get_user_pairs(
        user_id=user.id,
        status="pending",
    )

    return [
        {
            "id": pair.id,

            "peer_id": (
                pair.user_b_id
                if pair.user_a_id == user.id
                else pair.user_a_id
            ),

            "direction": (
                "outgoing"
                if pair.invited_by == user.id
                else "incoming"
            ),

            "created_at": pair.created_at,
        }

        for pair in pairs
    ]

def get_bot(request: Request) -> Bot:
    return request.app.state.bot


@router.post("/invitations")
async def create_invitation(
    payload: InvitationCreate,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):

    service = InvitationService(
        session=session,
        bot=bot,
    )

    result, pair_id = await service.create_invitation(
        inviter_id=user.id,
        invited_id=payload.peer_id,
    )

    if result != InvitationResult.CREATED:

        await session.rollback()

        raise HTTPException(
            status_code=400,
            detail=result.value,
        )

    await session.commit()

    return {
        "status": result.value,
        "pair_id": pair_id,
    }

@router.post("/invitations/{pair_id}/accept")
async def accept_invitation(
    pair_id: int,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):

    service = InvitationService(session, bot)

    result = await service.accept_invitation(
        pair_id=pair_id,
        user_id=user.id,
    )

    if result != InvitationResult.ACCEPTED:

        await session.rollback()

        raise HTTPException(
            status_code=400,
            detail=result.value,
        )

    await session.commit()

    return {"status": result.value}

@router.post("/invitations/{pair_id}/decline")
async def decline_invitation(
    pair_id: int,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):

    service = InvitationService(session, bot)

    result = await service.decline_invitation(
        pair_id=pair_id,
        user_id=user.id,
    )

    if result != InvitationResult.DECLINED:

        await session.rollback()

        raise HTTPException(
            status_code=400,
            detail=result.value,
        )

    await session.commit()

    return {"status": result.value}


@router.get("/settings")
async def get_settings(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    repository = SocialSettingsRepository(session)

    settings = await repository.get(user.id)

    return {
        "streaks_enabled": (
            settings.streaks_enabled
            if settings else False
        ),

        "analytics_enabled": (
            settings.analytics_enabled
            if settings else False
        ),

        "notifications_enabled": (
            settings.notifications_enabled
            if settings else True
        ),

        "card_theme": (
            settings.card_theme
            if settings else "classic"
        ),
    }

@router.patch("/settings")
async def update_settings(
    payload: SettingsUpdate,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    repository = SocialSettingsRepository(session)

    if payload.streaks_enabled is not None:

        await repository.set_streaks_enabled(
            user_id=user.id,
            enabled=payload.streaks_enabled,
        )

    if payload.analytics_enabled is not None:

        await repository.set_analytics_enabled(
            user_id=user.id,
            enabled=payload.analytics_enabled,
        )

    await session.commit()

    return {"status": "updated"}
@router.get("/statistics")
async def get_statistics(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):

    settings = await SocialSettingsRepository(session).get(
        user.id
    )

    today = datetime.now(
        ZoneInfo("Europe/Kyiv")
    ).date()

    year_start = date(today.year, 1, 1)
    week_start = today - timedelta(days=6)

    enabled = (
        os.getenv(
            "SOCIAL_ANALYTICS_ENABLED", "false"
        ).lower() == "true"
        and bool(settings and settings.analytics_enabled)
    )

    summary = {
        "enabled": enabled,
        "year": today.year,
        "sent": 0,
        "received": 0,
        "photos": 0,
        "voice_messages": 0,
        "voice_seconds": 0,
        "active_days": 0,
        "first_activity": None,
    }

    days = {}

    if enabled:

        stats = DailyChatStats

        stmt = (
            select(
                stats.activity_date,
                func.sum(stats.messages_sent),
                func.sum(stats.messages_received),
                func.sum(stats.photos_sent),
                func.sum(stats.voice_messages_sent),
                func.sum(stats.voice_duration_seconds),
            )
            .where(
                stats.owner_id == user.id,
                stats.activity_date >= min(
                    year_start, week_start
                ),
                stats.activity_date <= today,
            )
            .group_by(stats.activity_date)
            .order_by(stats.activity_date)
        )

        result = await session.execute(stmt)

        for day, sent, received, photos, voice, seconds in result:

            sent = int(sent or 0)
            received = int(received or 0)

            days[day] = {
                "date": day.isoformat(),
                "sent": sent,
                "received": received,
            }

            if day >= year_start:

                summary["sent"] += sent
                summary["received"] += received
                summary["photos"] += int(photos or 0)
                summary["voice_messages"] += int(voice or 0)
                summary["voice_seconds"] += int(seconds or 0)

                if sent + received > 0:

                    summary["active_days"] += 1

                    if summary["first_activity"] is None:
                        summary["first_activity"] = day.isoformat()

    summary["week"] = [
        days.get(
            day,
            {
                "date": day.isoformat(),
                "sent": 0,
                "received": 0,
            }
        )
        for day in (
            week_start + timedelta(days=i)
            for i in range(7)
        )
    ]

    return summary