"""Защита групп, в которые SaveMod отправляет конфиденциальные данные."""
import logging
import os

from config import ADMIN_ID, BOT_TOKEN

logger = logging.getLogger(__name__)

MAIN_BOT_ID = int(BOT_TOKEN.split(":", 1)[0])
_raw_log_id = os.getenv("LOG_CHANNEL_ID", "").strip()
LOG_CHANNEL_ID = int(_raw_log_id) if _raw_log_id else None
if LOG_CHANNEL_ID is not None and LOG_CHANNEL_ID >= 0:
    raise RuntimeError("LOG_CHANNEL_ID должен быть ID закрытой супергруппы")

# Дополнительные доверенные администраторы задаются только на сервере.
LOG_ALLOWED_USER_IDS = {ADMIN_ID} | {
    int(value.strip()) for value in os.getenv("LOG_ALLOWED_USER_IDS", "").split(",")
    if value.strip()
}


class ForumAccessDenied(RuntimeError):
    pass


def is_main_bot(bot) -> bool:
    return bot is not None and bot.id == MAIN_BOT_ID


async def validate_forum_chat(bot, chat_id: int, owner_id: int, scope: str):
    """Возвращает (доступ разрешён, название, безопасное сообщение об ошибке).

    Проверка выполняется через Telegram перед каждой отправкой.
    Любая ошибка проверки означает запрет на отправку.
    """
    if not is_main_bot(bot):
        return False, "", "❌ Настройка доступна только через основного бота."
    if not isinstance(chat_id, int) or chat_id >= 0:
        return False, "", "❌ Укажи ID закрытой супергруппы."
    if scope == "admin":
        if LOG_CHANNEL_ID is None or chat_id != LOG_CHANNEL_ID:
            return False, "", "❌ Служебный архив не настроен."
        allowed_users = LOG_ALLOWED_USER_IDS
    elif scope == "user":
        if chat_id == LOG_CHANNEL_ID:
            return False, "", "❌ Эта группа недоступна для привязки."
        allowed_users = {owner_id}
    else:
        return False, "", "❌ Неизвестный тип архива."

    try:
        chat = await bot.get_chat(chat_id)
        if (
            chat.id != chat_id
            or chat.type != "supergroup"
            or not chat.is_forum
            or chat.username
            or getattr(chat, "active_usernames", None)
            or getattr(chat, "linked_chat_id", None)
        ):
            return False, "", "❌ Нужна закрытая супергруппа с темами, без публичного адреса и связанного канала."

        member = await bot.get_chat_member(chat_id, bot.id)
        if member.status != "administrator" or not member.can_manage_topics:
            return False, "", "❌ Выдай основному боту админку и право управления темами."

        admins = await bot.get_chat_administrators(chat_id, return_bots=True)
        admin_ids = {bot.id}
        creator_id = None
        for admin in admins:
            uid = admin.user.id
            if uid == bot.id:
                continue
            if admin.user.is_bot or uid not in allowed_users:
                return False, "", "❌ В группе есть посторонний администратор или бот."
            admin_ids.add(uid)
            if admin.status == "creator":
                creator_id = uid
        if creator_id not in allowed_users:
            return False, "", "❌ Владелец группы не входит в список разрешённых пользователей."

        # Bot API не перечисляет обычных участников. Сравнение количества
        # с проверенными администраторами запрещает и скрытых участников.
        if await bot.get_chat_member_count(chat_id) != len(admin_ids):
            return False, "", "❌ В группе есть посторонние участники. Удали их перед использованием архива."

        return True, chat.title or str(chat_id), ""
    except Exception:
        # Исключения API могут включать идентификаторы и фрагменты данных.
        logger.warning("Проверка безопасности форума не выполнена")
        return False, "", "❌ Не удалось проверить безопасность группы. Отправка заблокирована."


async def require_forum_chat(bot, chat_id: int, owner_id: int, scope: str):
    ok, _, error = await validate_forum_chat(bot, chat_id, owner_id, scope)
    if not ok:
        logger.warning("Отправка в архив заблокирована: %s", error)
        raise ForumAccessDenied(error)
    if scope == "user":
        # Проверяем актуальную привязку, включая отключение или смену группы.
        from sqlalchemy import select
        from db.session import AsyncSessionLocal
        from db.models import UserSession

        async with AsyncSessionLocal() as session:
            row = (await session.execute(
                select(UserSession).where(UserSession.bot_user_id == owner_id)
            )).scalar_one_or_none()
            if not row or not row.custom_forum_enable or row.custom_forum_chat_id != chat_id:
                raise ForumAccessDenied("Привязка форума отсутствует или изменена")


async def send_protected(bot, owner_id: int, scope: str, method, chat_id: int, **kwargs):
    """Единая точка отправки данных в архив, включая повторные попытки."""
    await require_forum_chat(bot, chat_id, owner_id, scope)
    kwargs["protect_content"] = True
    if method.__name__ == "send_message":
        from aiogram.types import LinkPreviewOptions
        kwargs["link_preview_options"] = LinkPreviewOptions(is_disabled=True)
    return await method(chat_id, **kwargs)


def private_message(message):
    return bool(
        message.from_user and not message.from_user.is_bot and not message.sender_chat
        and message.chat.type == "private" and message.chat.id == message.from_user.id
    )


def private_or_forum_setup(message):
    """Команды и ответы с персональными данными остаются в личном чате."""
    if not message.from_user or message.from_user.is_bot or message.sender_chat:
        return False
    if message.chat.type == "private":
        return private_message(message)
    text = (message.text or "").split()
    return bool(
        message.chat.type == "supergroup"
        and is_main_bot(message.bot)
        and text
        and text[0].split("@", 1)[0] == "/setforum"
        and not message.forward_origin
    )


def private_callback(callback):
    from aiogram.types import Message
    return (
        isinstance(callback.message, Message)
        and callback.message.chat.type == "private"
        and callback.message.chat.id == callback.from_user.id
        and not callback.from_user.is_bot
    )


def install_private_filters(dp, forum_router):
    dp.message.filter(private_or_forum_setup)
    dp.callback_query.filter(private_callback)
    for router in dp.sub_routers:
        if router is not forum_router:
            router.message.filter(private_message)
