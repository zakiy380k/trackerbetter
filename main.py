import os
import hmac
import asyncio
import logging
from fastapi import FastAPI, Request
from api.social import router as social_router
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis
from bot.handlers import streaks
from config import BOT_TOKEN, WEBHOOK_URL, WEBHOOK_PATH
from aiogram.types import Update
from bot.handlers import start, terms, auth, tracker
from core.user_bot_service import UserBotService
from core.session_manager import SessionManager
from core.tracker_service import TrackerService
from core.auth_service import AuthService
from core.savemod_service import SaveModService
from core.business_savemod_service import init_business_savemod, router as business_router
from bot.handlers import start, terms, auth, tracker, admin, voice
from db.models import UserSession
from db.session import AsyncSessionLocal
from sqlalchemy import select
from db.init_db import init_db   # ← Добавили импорт
from db.cleanup import cleanup_loop
from core.forum_group import forum_router
from core.log_security import install_private_filters
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from api.social import router as social_router
from db.cleanup import social_event_cleanup_loop

# ====================== REDIS STORAGE ======================
redis_url = os.getenv("REDIS_URL")
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
if not WEBHOOK_SECRET:
    raise RuntimeError("WEBHOOK_SECRET должен быть задан")

if redis_url:
    try:
        redis = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_timeout=30,
            socket_connect_timeout=30
        )
        storage = RedisStorage(redis=redis)
        print("✅ RedisStorage успешно подключён")
    except Exception as e:
        print("⚠️ Ошибка Redis")
        from aiogram.fsm.storage.memory import MemoryStorage
        storage = MemoryStorage()
else:
    from aiogram.fsm.storage.memory import MemoryStorage
    storage = MemoryStorage()
    print("⚠️ Используется MemoryStorage")

# ====================== BOT ======================
bot = Bot(BOT_TOKEN)
dp = Dispatcher(storage=storage)

# ====================== СЕРВИСЫ ======================
session_manager = SessionManager()
tracker_service = TrackerService(bot, session_manager)
auth_service = AuthService()
savemod_service = SaveModService(bot, session_manager)
business_service = init_business_savemod(bot)
user_bot_service = UserBotService(savemod_service=savemod_service, session_manager=session_manager, dp=dp)  # Инициализируем позже

# Контекст
dp["user_bot_service"] = user_bot_service
dp["tracker_service"] = tracker_service
dp["savemod_service"] = savemod_service
dp["auth_service"] = auth_service
dp["session_manager"] = session_manager
dp["business_savemod_service"] = business_service


# Настройка хендлеров
tracker.setup_tracker_handlers(tracker_service, savemod_service)
auth.setup_auth_handlers(auth_service)
start.setup_start_handlers(session_manager, tracker_service, savemod_service, user_bot_service)

# ====================== РОУТЕРЫ ======================
dp.include_router(business_router)
dp.include_router(voice.router)
dp.include_router(start.router)
dp.include_router(terms.router)
dp.include_router(auth.router)
dp.include_router(tracker.router)
dp.include_router(admin.router)
dp.include_router(forum_router)
dp.include_router(streaks.router)  # Новый
install_private_filters(dp, forum_router)



# ====================== FASTAPI ======================
app = FastAPI(title="TrackerZaki Bot")

app.state.bot = bot

app.include_router(social_router)

frontend_dist = (
    Path(__file__).resolve().parent
    / "frontend"
    / "dist"
)

if (frontend_dist / "index.html").is_file():
    app.mount(
        "/social",
        StaticFiles(
            directory=frontend_dist,
            html=True,
        ),
        name="social-miniapp",
    )

@app.on_event("startup")
async def on_startup():
    await init_db()
    asyncio.create_task(cleanup_loop())
    asyncio.create_task(social_event_cleanup_loop())

    await user_bot_service.load_all_bots()

    # Webhook
    await bot.set_webhook(
        url=WEBHOOK_URL + WEBHOOK_PATH,
        allowed_updates=[
            "message", "callback_query", "business_connection",
            "business_message", "edited_business_message", "deleted_business_messages", "my_chat_member"
        ],
        secret_token=WEBHOOK_SECRET
    )

    await business_service.load_registry()
    await session_manager.restore_all_sessions()

    # Восстановление SaveMod
    for user_id, client in session_manager.clients.items():
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                select(UserSession.savemod_enabled)
                .where(UserSession.bot_user_id == user_id)
            )
            if res.scalar():
                savemod_service._attach_handlers(client, user_id)
                savemod_service._attached_clients.add(user_id)

    me = await bot.get_me()
    print(f"✅ @{me.username} запущен на Render (Redis: {'ON' if redis_url else 'OFF'})")


@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):
    secret_header = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )
    if not secret_header or not hmac.compare_digest(secret_header.encode(), WEBHOOK_SECRET.encode()):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Access denied: invalid secret token")
    update_data = await request.json()
    await dp.feed_raw_update(bot, update_data)
    return {"ok": True}



@app.get("/health")
@app.head("/health")
async def health():
    return {"status": "ok", "user_bots": len(user_bot_service.running_bots)}



@app.on_event("shutdown")
async def on_shutdown():
    for bot_id in list(user_bot_service.running_bots.keys()):
        await user_bot_service.stop_bot(bot_id)
    await bot.session.close()


@dp.update.outer_middleware()
async def widget_query_middleware(handler, event: Update, data: dict):
    if getattr(event, "widget_query", None) is not None:
        from bot.handlers.start import _handle_widget_query
        await _handle_widget_query(event, data["bot"])
        return
    return await handler(event, data)

@app.get("/")
async def root():
    return {"status": "alive"}
