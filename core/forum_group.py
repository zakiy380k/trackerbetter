from aiogram import Router, Bot, F
from html import escape
from core.log_security import is_main_bot, validate_forum_chat, LOG_CHANNEL_ID
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message,
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from sqlalchemy import select

from db.session import AsyncSessionLocal
from db.models import UserSession

forum_router = Router()

# Лёгкий кеш групп, где бот был замечен: user_id -> {chat_id: title}
_KNOWN_FORUM_GROUPS: dict[int, dict[int, str]] = {}


def _remember_group(user_id: int | None, chat_id: int, title: str):
    if not user_id:
        return
    user_groups = _KNOWN_FORUM_GROUPS.setdefault(user_id, {})
    user_groups[int(chat_id)] = title
    if len(user_groups) > 20:
        user_groups.pop(next(iter(user_groups)))


async def _validate_forum_chat(bot: Bot, chat_id: int, owner_id: int) -> tuple[bool, str, str]:
    return await validate_forum_chat(bot, chat_id, owner_id, "user")


async def _bind_forum_to_user(owner_id: int, chat_id: int):
    async with AsyncSessionLocal() as session:
        res = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == owner_id)
        )
        user_session = res.scalar_one_or_none()
        if not user_session:
            user_session = UserSession(
                bot_user_id=owner_id,
                savemod_enabled=False,
                connection_type="business",
                custom_forum_chat_id=chat_id,
                custom_forum_enable=True,
            )
            session.add(user_session)
        else:
            user_session.custom_forum_chat_id = chat_id
            user_session.custom_forum_enable = True

        await session.commit()


async def _collect_candidate_groups(bot: Bot, owner_id: int) -> list[tuple[int, str, bool]]:
    """
    Возвращает список (chat_id, title, is_ready) для доступных пользователю форум-групп.
    Показывает только группы, прошедшие проверку безопасности.
    """
    candidate_ids: list[int] = []

    cached = _KNOWN_FORUM_GROUPS.get(owner_id, {})
    for cid in cached.keys():
        if cid not in candidate_ids:
            candidate_ids.append(int(cid))

    async with AsyncSessionLocal() as session:
        res = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == owner_id)
        )
        user_sess = res.scalar_one_or_none()
        if user_sess and getattr(user_sess, "custom_forum_chat_id", None):
            cid = int(user_sess.custom_forum_chat_id)
            if cid not in candidate_ids:
                candidate_ids.append(cid)

    items: list[tuple[int, str, bool]] = []
    for cid in candidate_ids[:20]:
        ok, title, _ = await _validate_forum_chat(bot, cid, owner_id)
        if ok:
            _remember_group(owner_id, cid, title)
            items.append((cid, title, True))

    return items


def _build_group_picker_keyboard(items: list[tuple[int, str, bool]]) -> InlineKeyboardMarkup:
    buttons: list[list[InlineKeyboardButton]] = []
    for cid, title, is_ready in items:
        prefix = "✅" if is_ready else "⚙️"
        label = f"{prefix} {title}"[:60]
        buttons.append([
            InlineKeyboardButton(text=label, callback_data=f"pick_forum:{cid}")
        ])
    buttons.append([
        InlineKeyboardButton(text="🔄 Обновить список", callback_data="refresh_forum_list")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@forum_router.my_chat_member()
async def on_my_chat_member_forum(event: ChatMemberUpdated, bot: Bot):
    """Запоминает форум-группы, куда пользователь добавил бота."""
    if not is_main_bot(bot) or event.chat.id == LOG_CHANNEL_ID:
        return
    if event.chat.type != "supergroup":
        return
    if not getattr(event.chat, "is_forum", False):
        return

    actor_id = event.from_user.id if event.from_user else None
    new_status = getattr(event.new_chat_member, "status", None)
    if new_status in ("member", "administrator", "creator"):
        title = getattr(event.chat, "title", None) or str(event.chat.id)
        _remember_group(actor_id, event.chat.id, title)


@forum_router.message(Command("setforum"))
async def cmd_set_forum(message: Message, command: CommandObject, bot: Bot):
    owner_id = message.from_user.id if message.from_user else None
    if not owner_id or message.sender_chat or message.from_user.is_bot:
        return
    if not is_main_bot(bot):
        if message.chat.type == "private":
            await message.reply("❌ Привязывай форум через основного бота.")
        return

    target_chat_id: int | None = None

    if message.chat.type in ("group", "supergroup"):
        target_chat_id = message.chat.id
    elif command.args:
        raw_arg = command.args.strip().split()[0]
        try:
            target_chat_id = int(raw_arg)
        except ValueError:
            await message.reply("❌ Укажи числовой ID форум-группы: <code>/setforum -100...</code>", parse_mode="HTML")
            return

    if target_chat_id is not None:
        ok, title, err_text = await _validate_forum_chat(bot, target_chat_id, owner_id)
        if not ok:
            await message.reply(err_text, parse_mode="HTML")
            return

        _remember_group(owner_id, target_chat_id, title)
        await _bind_forum_to_user(owner_id, target_chat_id)
        await message.reply(
            f"✅ Форум-группа привязана!\n"
            f"<b>Группа:</b> {escape(title)}\n"
            f"<b>ID:</b> <code>{target_chat_id}</code>\n\n"
            f"Отдельные темы по собеседникам будут создаваться автоматически при удалении или редактировании сообщений.",
            parse_mode="HTML",
        )
        return

    items = await _collect_candidate_groups(bot, owner_id)
    if items:
        await message.reply(
            "📁 <b>Выбери форум-группу из списка:</b>\n\n"
            "Показаны только закрытые группы, где ты владелец и нет посторонних.\n\n"
            "Если нужной группы нет в списке — добавь бота в неё, напиши там <code>/setforum</code> "
            "или укажи ID: <code>/setforum -100...</code>",
            reply_markup=_build_group_picker_keyboard(items),
            parse_mode="HTML",
        )
    else:
        await message.reply(
            "📌 <b>Список групп пока пуст. Как привязать форум-группу:</b>\n\n"
            "1. Создай группу и включи в ней <b>Темы (Topics)</b>.\n"
            "2. Добавь бота в админы с правом <b>Manage Topics</b>.\n"
            "3. Оставь в закрытой группе только себя (владельца) и основного бота.\n"
            "4. Напиши <code>/setforum</code> прямо в этой группе или укажи ID: <code>/setforum -100...</code>",
            parse_mode="HTML",
        )


@forum_router.callback_query(F.data == "refresh_forum_list")
async def callback_refresh_forum_list(callback: CallbackQuery, bot: Bot):
    if not is_main_bot(bot):
        await callback.answer("Используй основного бота", show_alert=True)
        return
    owner_id = callback.from_user.id
    items = await _collect_candidate_groups(bot, owner_id)
    await callback.answer("Список обновлён")

    if not items:
        await callback.message.edit_text(
            "📌 Подходящих форум-групп пока не найдено.\n"
            "Добавь бота в группу с включёнными <b>Topics</b> и напиши там <code>/setforum</code>.",
            parse_mode="HTML",
        )
        return

    await callback.message.edit_text(
        "📁 <b>Выбери форум-группу из списка:</b>\n\n"
        "Показаны только группы, прошедшие проверку безопасности.",
        reply_markup=_build_group_picker_keyboard(items),
        parse_mode="HTML",
    )


@forum_router.callback_query(F.data.startswith("pick_forum:"))
async def callback_pick_forum(callback: CallbackQuery, bot: Bot):
    if not is_main_bot(bot):
        await callback.answer("Используй основного бота", show_alert=True)
        return
    owner_id = callback.from_user.id
    raw_id = callback.data.split(":", 1)[1]
    try:
        target_chat_id = int(raw_id)
    except ValueError:
        await callback.answer("Некорректный ID группы", show_alert=True)
        return

    ok, title, err_text = await _validate_forum_chat(bot, target_chat_id, owner_id)
    if not ok:
        await callback.answer("Группа не прошла проверку безопасности", show_alert=True)
        await callback.message.answer(err_text, parse_mode="HTML")
        return

    _remember_group(owner_id, target_chat_id, title)
    await _bind_forum_to_user(owner_id, target_chat_id)
    await callback.answer("Форум-группа привязана!")

    await callback.message.edit_text(
        f"✅ Форум-группа привязана!\n"
        f"<b>Группа:</b> {escape(title)}\n"
        f"<b>ID:</b> <code>{target_chat_id}</code>\n\n"
        f"Отдельные темы по собеседникам будут создаваться автоматически при удалении или редактировании сообщений.",
        parse_mode="HTML",
    )


@forum_router.message(Command("unsetforum"))
async def cmd_unset_forum(message: Message):
    owner_id = message.from_user.id if message.from_user else None
    if not owner_id:
        return

    async with AsyncSessionLocal() as session:
        res = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == owner_id)
        )
        user_session = res.scalar_one_or_none()
        if user_session:
            user_session.custom_forum_enable = False
            user_session.custom_forum_chat_id = None
            await session.commit()

    await message.reply("✅ Привязка форум-группы отключена.")
