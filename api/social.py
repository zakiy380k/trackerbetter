import asyncio
import os

from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import TelegramUser, get_current_user
from api.dependencies import get_db
from api.schemas import SettingsUpdate, InvitationCreate, InviteLinkPayload
from db.models import UserSession
from db.social_models import DailyChatStats, SocialInviteLink
from core.social_access import is_social_audience_allowed
from core.activity.settings_repository import SocialSettingsRepository
from core.streaks.repository import StreakRepository
from core.streaks.service import StreakService
from core.streaks.invitations import InvitationService, InvitationResult
from core.streaks.invite_links import InviteLinkRepository, INVITE_TTL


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

    if not is_social_audience_allowed(user.id):
        raise HTTPException(
            status_code=403,
            detail="Social beta unavailable",
        )

    result = await session.execute(
        select(UserSession).where(UserSession.bot_user_id == user.id)
    )

    if result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=403,
            detail="Registration required",
        )

    return user


def get_bot(request: Request) -> Bot:
    return request.app.state.bot


async def get_peer_name(bot: Bot, peer_id: int) -> str | None:
    try:
        chat = await asyncio.wait_for(bot.get_chat(peer_id), timeout=5)
        if chat.id != peer_id or chat.type != "private":
            return None

        if chat.username:
            return chat.username

        full_name = " ".join(
            part
            for part in (chat.first_name, chat.last_name)
            if part
        )
        return full_name or None

    except (TelegramAPIError, asyncio.TimeoutError):
        return None


async def get_peer_names(bot: Bot, peer_ids: list[int]) -> list[str | None]:
    # Limit concurrent Telegram calls for larger friend lists.
    semaphore = asyncio.Semaphore(5)

    async def resolve(peer_id: int) -> str | None:
        async with semaphore:
            return await get_peer_name(bot, peer_id)

    return list(await asyncio.gather(*(resolve(peer_id) for peer_id in peer_ids)))


@router.get("/me")
async def get_me(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):
    result = await session.execute(
        select(UserSession).where(UserSession.bot_user_id == user.id)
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
        "streaks_enabled": settings.streaks_enabled if settings else False,
        "analytics_enabled": settings.analytics_enabled if settings else False,
    }


@router.get("/streaks")
async def get_streaks(
    request: Request,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):
    service = StreakService(session)
    streaks = await service.get_user_streaks(user.id)
    names = await get_peer_names(
        request.app.state.bot,
        [streak.peer_id for streak in streaks],
    )

    return [
        {**asdict(streak), "peer_name": name}
        for streak, name in zip(streaks, names)
    ]


@router.get("/streaks/{pair_id}")
async def get_streak(
    pair_id: int,
    request: Request,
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

    return {
        **asdict(info),
        "peer_name": await get_peer_name(request.app.state.bot, info.peer_id),
    }


@router.get("/invitations")
async def get_invitations(
    request: Request,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
):
    repository = StreakRepository(session)
    pairs = await repository.get_user_pairs(
        user_id=user.id,
        status="pending",
    )

    peer_ids = [
        pair.user_b_id if pair.user_a_id == user.id else pair.user_a_id
        for pair in pairs
    ]
    names = await get_peer_names(request.app.state.bot, peer_ids)

    return [
        {
            "id": pair.id,
            "peer_id": peer_id,
            "peer_name": name,
            "direction": "outgoing" if pair.invited_by == user.id else "incoming",
            "created_at": pair.created_at,
        }
        for pair, peer_id, name in zip(pairs, peer_ids, names)
    ]


@router.post("/invitations")
async def create_invitation(
    payload: InvitationCreate,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):
    service = InvitationService(session=session, bot=bot)
    result, pair_id = await service.create_invitation(
        inviter_id=user.id,
        invited_id=payload.peer_id,
    )

    if result != InvitationResult.CREATED:
        await session.rollback()
        raise HTTPException(status_code=400, detail=result.value)

    await session.commit()
    return {"status": result.value, "pair_id": pair_id}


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
        raise HTTPException(status_code=400, detail=result.value)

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
        raise HTTPException(status_code=400, detail=result.value)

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
        "streaks_enabled": settings.streaks_enabled if settings else False,
        "analytics_enabled": settings.analytics_enabled if settings else False,
        "notifications_enabled": settings.notifications_enabled if settings else True,
        "card_theme": settings.card_theme if settings else "classic",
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
    settings = await SocialSettingsRepository(session).get(user.id)

    today = datetime.now(ZoneInfo("Europe/Kyiv")).date()
    year_start = date(today.year, 1, 1)
    week_start = today - timedelta(days=6)

    enabled = (
        os.getenv("SOCIAL_ANALYTICS_ENABLED", "false").lower() == "true"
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
                stats.activity_date >= min(year_start, week_start),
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
        days.get(day, {"date": day.isoformat(), "sent": 0, "received": 0})
        for day in (week_start + timedelta(days=i) for i in range(7))
    ]

    return summary


# ======================== INVITE LINKS ========================


@router.post("/invite-links")
async def create_invite_link(
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):
    # Serialize issuance for each account to enforce the hourly limit.
    result = await session.execute(
        select(UserSession)
        .where(UserSession.bot_user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    account = result.scalar_one_or_none()

    if (
        account is None
        or account.connection_type != "business"
        or not account.business_connection_id
    ):
        raise HTTPException(status_code=400, detail="business_not_connected")

    settings = SocialSettingsRepository(session)
    if not await settings.is_streaks_enabled(user.id):
        raise HTTPException(status_code=400, detail="streaks_disabled")

    recent_count = await session.scalar(
        select(func.count())
        .select_from(SocialInviteLink)
        .where(
            SocialInviteLink.owner_id == user.id,
            SocialInviteLink.created_at >= datetime.now(timezone.utc) - timedelta(hours=1),
        )
    )
    if recent_count >= 10:
        raise HTTPException(status_code=429, detail="too_many_invite_links")

    try:
        bot_info = await bot.get_me()
    except TelegramAPIError:
        raise HTTPException(status_code=503, detail="telegram_unavailable")

    if not bot_info.username:
        raise HTTPException(status_code=503, detail="bot_username_unavailable")

    repository = InviteLinkRepository(session)
    token = await repository.create(user.id)
    await session.commit()

    return {
        "url": f"https://t.me/{bot_info.username}?startapp=invite_{token}",
        "expires_in": int(INVITE_TTL.total_seconds()),
    }


async def get_valid_invite_link(
    session: AsyncSession,
    token: str,
    user_id: int,
    *,
    for_update: bool = False,
) -> SocialInviteLink:
    repository = InviteLinkRepository(session)
    invite = await repository.get_active(token, for_update=for_update)

    if (
        invite is None
        or invite.expires_at <= datetime.now(timezone.utc)
        or not is_social_audience_allowed(invite.owner_id)
    ):
        raise HTTPException(status_code=404, detail="invite_link_unavailable")

    if invite.owner_id == user_id:
        raise HTTPException(status_code=400, detail="self_invite")

    return invite


@router.post("/invite-links/preview")
async def preview_invite_link(
    payload: InviteLinkPayload,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):
    invite = await get_valid_invite_link(session, payload.token, user.id)

    try:
        chat = await bot.get_chat(invite.owner_id)
    except TelegramAPIError:
        raise HTTPException(status_code=503, detail="telegram_unavailable")

    if chat.id != invite.owner_id or chat.type != "private":
        raise HTTPException(status_code=404, detail="invite_link_unavailable")

    return {
        "first_name": chat.first_name,
        "last_name": chat.last_name,
        "username": chat.username,
        "expires_at": invite.expires_at,
    }


@router.post("/invite-links/redeem")
async def redeem_invite_link(
    payload: InviteLinkPayload,
    user: TelegramUser = Depends(get_registered_user),
    session: AsyncSession = Depends(get_db),
    bot: Bot = Depends(get_bot),
):
    invite = await get_valid_invite_link(
        session, payload.token, user.id, for_update=True
    )

    service = InvitationService(session=session, bot=bot)

    # The recipient requests the pair; the link owner must explicitly accept.
    result, pair_id = await service.create_invitation(
        inviter_id=user.id,
        invited_id=invite.owner_id,
    )

    if result != InvitationResult.CREATED:
        await session.rollback()
        raise HTTPException(status_code=400, detail=result.value)

    now = datetime.now(timezone.utc)
    if invite.expires_at <= now:
        await session.rollback()
        raise HTTPException(status_code=404, detail="invite_link_unavailable")

    invite.used_at = now
    await session.commit()

    return {"status": result.value, "pair_id": pair_id}
