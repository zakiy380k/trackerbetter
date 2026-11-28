from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    FSInputFile,
    Message,
    CallbackQuery,
    BusinessConnection,
    BotCommand,
    BotCommandScopeDefault,
)
from aiogram.methods.base import TelegramMethod
from sqlalchemy import select, distinct

from db.models import UserBot, UserSession, UserForumTopic
from db.session import AsyncSessionLocal
from core import tasks

router = Router()


class SendRichMessage(TelegramMethod[Message]):
    """sendRichMessage для Telegram Bot API 10.1+."""
    __returning__ = Message
    __api_method__ = "sendRichMessage"

    chat_id: int
    rich_message: dict


class EditRichMessageText(TelegramMethod[Message]):
    """editMessageText с параметром rich_message."""
    __returning__ = Message
    __api_method__ = "editMessageText"

    chat_id: int
    message_id: int
    rich_message: dict


async def send_rich_message(bot, chat_id: int, html: str, media=None):
    rich_message = {
        "html": html.replace("\n", "<br>")
    }

    if media is not None:
        rich_message["media"] = [{
            "id": "start_cover",
            "media": {"type": "photo", "media": media},
        }]

    return await bot(
        SendRichMessage(
            chat_id=chat_id,
            rich_message=rich_message,
        )
    )


def _rich_button(text: str, *, callback_data=None, url=None,
                 copy_text=None, style=None) -> str:
    import html as html_lib

    attrs = []
    if style:
        attrs.append(f'style="{html_lib.escape(style, quote=True)}"')

    if callback_data is not None:
        attrs.extend([
            'type="callback_data"',
            f'data="{html_lib.escape(callback_data, quote=True)}"',
        ])
    elif url is not None:
        attrs.extend([
            'type="url"',
            f'url="{html_lib.escape(url, quote=True)}"',
        ])
    elif copy_text is not None:
        attrs.extend([
            'type="copy_text"',
            f'text="{html_lib.escape(copy_text, quote=True)}"',
        ])
    else:
        raise ValueError("Для Rich-кнопки нужно указать callback_data, url или copy_text")

    return f"<tg-button {' '.join(attrs)}>{html_lib.escape(text)}</tg-button>"


def _button_row(*buttons: str) -> str:
    return "<tg-button-row>" + "".join(buttons) + "</tg-button-row>"


_session_manager = None
_tracker_service = None
_savemod_service = None
_user_bot_service = None

BOT_USERNAME_TAG = "@TrackerZaki_Bot"

# Подставь сюда реальные custom_emoji_id из своего эмодзи-пака
EMOJI_GUIDE = "5312536423851630001"
EMOJI_CREATE_BOT = "5312536423851630002"
EMOJI_CONNECT = "5312536423851630003"
EMOJI_FULL_CONN = "5312536423851630004"
EMOJI_BIZ_CONN = "5312536423851630005"
EMOJI_BACK = "5312536423851630006"
EMOJI_COPY = "5312536423851630007"
EMOJI_SETTINGS = "5312536423851630008"
EMOJI_CHECK = "5312536423851630009"
EMOJI_ON = "5312536423851630010"
EMOJI_OFF = "5312536423851630011"
EMOJI_STOP = "5312536423851630012"

WELCOME_TEXT = (
    "🔥 <b>TrackerZaki</b> — сервис для сохранения удалённых и отредактированных сообщений.\n\n"
    "<blockquote>"
    "Чтобы сохранить сгорающее сообщение — ответь на него любым сообщением.\n"
    "<i>напр. «Чуть позже гляну»</i>"
    "</blockquote>"
)

CONNECT_TEXT = (
    "🔌 <b>Выбери способ подключения</b>\n\n"
    "<blockquote>"
    "• <b>Business Connection</b> — быстро, безопасно, без входа в аккаунт.\n"
    "• <b>Full Connection</b> — через сессию, с мониторингом активности."
    "</blockquote>"
)

BUSINESS_TEXT = (
    "💼 <b>Business Connection</b>\n\n"
    "<blockquote>"
    "1. Нажми <b>«Скопировать»</b> ниже.\n"
    "2. Открой <b>Настройки → Мой аккаунт → Изменить → Автоматизация чатов</b>.\n"
    "3. Вставь <b>@TrackerZaki_Bot</b> и сохрани."
    "</blockquote>"
)


async def setup_bot_menu_commands(bot):
    """Регистрирует встроенные команды для кнопки меню в Telegram."""
    commands = [
        BotCommand(command="start", description="Открыть профиль или меню"),
        BotCommand(command="setforum", description="Привязать форум-группу"),
        BotCommand(command="auth", description="Войти через аккаунт"),
        BotCommand(command="help", description="Список команд"),
    ]
    await bot.set_my_commands(commands, scope=BotCommandScopeDefault())


def setup_start_handlers(shared_session_manager, tracker_service, savemod_service, user_bot_service):
    global _session_manager, _tracker_service, _savemod_service, _user_bot_service
    _session_manager = shared_session_manager
    _tracker_service = tracker_service
    _savemod_service = savemod_service
    _user_bot_service = user_bot_service


# ─────────────────────── RICH MESSAGE BUTTONS ─────────────────────────── #

def get_welcome_keyboard() -> list[str]:
    return [
        _button_row(
            _rich_button("🔌 Подключить", callback_data="open_connect", style="primary"),
        ),
        _button_row(
            _rich_button("📖 Инструкция", url="https://teletype.in/@zakiiq/yJ1Gx4dEEV5", style="success"),
            _rich_button("🤖 Создать бота", callback_data="create_bot", style="success"),
        ),
    ]


def get_connect_keyboard() -> list[str]:
    return [
        _button_row(_rich_button("🔐 Full Connection", callback_data="agree", style="primary")),
        _button_row(_rich_button("💼 Business Connection", callback_data="mode_business", style="success")),
        _button_row(_rich_button("⬅️ Назад", callback_data="back_welcome")),
    ]


def get_business_keyboard() -> list[str]:
    return [
        _button_row(
            _rich_button("📋 Скопировать", copy_text=BOT_USERNAME_TAG, style="primary"),
            _rich_button("⚙️ Настройки", url="tg://settings/", style="primary"),
        ),
        _button_row(_rich_button("✅ Проверить подключение", callback_data="check_bc", style="success")),
        _button_row(_rich_button("⬅️ Назад", callback_data="open_connect")),
    ]


def get_profile_keyboard(user: UserSession) -> list[str]:
    buttons = []

    if user.savemod_enabled:
        buttons.append(_button_row(
            _rich_button("⏻ Выключить SaveMod", callback_data="toggle_savemod", style="danger")
        ))
    else:
        buttons.append(_button_row(
            _rich_button("✓ Включить SaveMod", callback_data="toggle_savemod", style="success")
        ))

    buttons.append(_button_row(
        _rich_button("🤖 Добавить бота", callback_data="create_bot", style="primary")
    ))

    if getattr(user, "connection_type", "full") == "full" and tasks.is_tracker_running(user.bot_user_id):
        buttons.append(_button_row(
            _rich_button("⏹ Остановить Трекер", callback_data="stop_tracker", style="danger")
        ))

    return buttons


# ─────────────────────── АКТИВНЫЕ ГРУППЫ SAVEMOD ─────────────────────── #

async def _get_active_savemod_groups(bot, user_id: int, user: UserSession) -> list[str]:
    """Возвращает список активных групп SaveMod для пользователя с кликабельными ссылками."""
    import html as html_lib

    if not user or not user.savemod_enabled:
        return []

    group_ids: list[int] = []

    if getattr(user, "custom_forum_enable", False) and getattr(user, "custom_forum_chat_id", None):
        group_ids.append(int(user.custom_forum_chat_id))

    async with AsyncSessionLocal() as session:
        res = await session.execute(
            select(distinct(UserForumTopic.forum_chat_id)).where(
                UserForumTopic.owner_bot_id == user_id,
                UserForumTopic.scope == "user",
                UserForumTopic.forum_chat_id.is_not(None),
            )
        )
        for cid in res.scalars().all():
            if cid and int(cid) not in group_ids:
                group_ids.append(int(cid))

    if not group_ids:
        return []

    lines: list[str] = []
    for cid in group_ids[:20]:
        title = f"ID:{cid}"
        link: str | None = None
        try:
            chat = await bot.get_chat(cid)
            title = chat.title or chat.full_name or f"ID:{cid}"
            if getattr(chat, "username", None):
                link = f"https://t.me/{chat.username}"
            elif getattr(chat, "invite_link", None):
                link = chat.invite_link
            else:
                try:
                    invite = await bot.create_chat_invite_link(cid, member_limit=1)
                    link = invite.invite_link
                except Exception:
                    link = None
        except Exception:
            title = f"ID:{cid}"

        safe_title = html_lib.escape(title)
        if link:
            safe_link = html_lib.escape(link, quote=True)
            lines.append(f'• <a href="{safe_link}">{safe_title}</a> (<code>{cid}</code>)')
        else:
            lines.append(f"• {safe_title} (<code>{cid}</code>)")

    return lines


# ─────────────────────── ПРОФИЛЬ ─────────────────────────── #

def _build_profile_text(
    user_id: int,
    user: UserSession,
    user_bots: list,
    active_savemod_groups: list[str] | None = None,
) -> str:
    sm_status = "🟢 Включен" if user.savemod_enabled else "🔴 Выключен"

    bots_list_text = (
        "\n".join([f"• @{b.username}" for b in user_bots])
        if user_bots
        else "<i>Нет созданных ботов</i>"
    )

    groups = active_savemod_groups or []
    groups_list_text = (
        "\n".join(groups)
        if groups
        else "<i>Нет активных групп SaveMod</i>"
    )

    if getattr(user, "connection_type", "full") == "business":
        bc_status = "✅ Активно" if user.business_connection_id else "❌ Неактивно"

        connection_info = (
            "💼 <b>Режим:</b> Business Connection\n"
            f"🔗 <b>Подключение:</b> {bc_status}\n"
            f"💾 <b>SaveMod:</b> {sm_status}"
        )
    else:
        tr_status = "🟢 Запущен" if tasks.is_tracker_running(user_id) else "🔴 Остановлен"

        connection_info = (
            "🔐 <b>Режим:</b> Полный доступ\n"
            f"💾 <b>SaveMod:</b> {sm_status}\n"
            f"📡 <b>Tracker:</b> {tr_status}"
        )

    return (
        "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n\n"
        f"{connection_info}\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📁 <b>АКТИВНЫЕ ГРУППЫ SAVEMOD ({len(groups)})</b>\n\n"
        f"{groups_list_text}\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🤖 <b>ТВОИ БОТЫ ({len(user_bots)})</b>\n\n"
        f"{bots_list_text}\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>@TrackerZaki_Bot</b>"
    )


async def safe_edit(message: Message, text: str, buttons=None, media=None):
    """Обновляет Rich Message, включая текст, кнопки и медиа."""
    html = text

    if buttons:
        html += "".join(buttons)

    rich_message = {
        "html": html.replace("\n", "<br>")
    }

    if media is not None:
        rich_message["media"] = [{
            "id": "start_cover",
            "media": {
                "type": "photo",
                "media": media,
            },
        }]

    try:
        await message.bot(EditRichMessageText(
            chat_id=message.chat.id,
            message_id=message.message_id,
            rich_message=rich_message,
        ))
    except Exception as e:
        if "message is not modified" not in str(e).lower():
            print(f"[start] safe_edit error: {e}")


# ─────────────────────── /start ─────────────────────────── #

@router.message(Command("start"))
async def start_command_handler(message: Message):
    user_id = message.from_user.id

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

        result_bot = await session.execute(
            select(UserBot).where(UserBot.owner_id == user_id)
        )
        my_bots = result_bot.scalars().all()

    if user and (user.business_connection_id or user.session_string):
        active_groups = await _get_active_savemod_groups(message.bot, user_id, user)
        await send_rich_message(
            message.bot,
            message.chat.id,
            _build_profile_text(user_id, user, my_bots, active_groups)
            + "".join(get_profile_keyboard(user)),
        )
        return

    photo = FSInputFile("Png/starttutor.png")
    welcome_html = (
        '<img src="tg://photo?id=start_cover"/>'
        + WELCOME_TEXT
        + "".join(get_welcome_keyboard())
    )
    await send_rich_message(message.bot, message.chat.id, welcome_html, media=photo)


@router.message(Command("help"))
async def help_command_handler(message: Message):
    await message.answer(
        "📌 <b>Список команд</b>\n\n"
        "• /start — открыть профиль или главное меню\n"
        "• /setforum — привязать форум-группу для удалённых сообщений\n"
        "• /auth — авторизовать аккаунт через сессию\n"
        "• /help — показать этот список",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "back_welcome")
async def callback_back_welcome(callback: CallbackQuery):
    await callback.answer()

    photo = FSInputFile("Png/starttutor.png")

    welcome_html = (
        '<img src="tg://photo?id=start_cover"/>'
        + WELCOME_TEXT
    )

    await safe_edit(
        callback.message,
        welcome_html,
        get_welcome_keyboard(),
        media=photo,
    )


@router.callback_query(F.data == "open_connect")
async def callback_open_connect(callback: CallbackQuery):
    await callback.answer()
    await safe_edit(
        callback.message,
        CONNECT_TEXT,
        get_connect_keyboard(),
    )


@router.callback_query(F.data == "mode_business")
async def callback_mode_business(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            user = UserSession(
                bot_user_id=user_id,
                savemod_enabled=True,
                connection_type="business",
            )
            session.add(user)
        else:
            user.connection_type = "business"
        await session.commit()

    await safe_edit(
        callback.message,
        BUSINESS_TEXT,
        get_business_keyboard(),
    )


@router.callback_query(F.data == "check_bc")
async def callback_check_bc(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

    if user and user.business_connection_id:
        await safe_edit(
            callback.message,
            "✅ <b>Business Connection активен!</b>\n\n"
            "SaveMod работает — удалённые сообщения из бизнес-чатов "
            "будут восстанавливаться и отправляться тебе.\n\n"
            "Напиши /start чтобы открыть профиль.",
        )
    else:
        await safe_edit(
            callback.message,
            "❌ <b>Подключение не найдено</b>\n\n"
            "Убедись что добавил бота в:\n"
            "<b>Настройки → Telegram для бизнеса → Чат-боты</b>\n\n"
            "После добавления нажми кнопку снова.",
            get_business_keyboard(),
        )


# ─────────────────── BUSINESS CONNECTION EVENT ──────────────────── #

@router.business_connection()
async def on_business_connection(bc: BusinessConnection):
    """Срабатывает когда юзер подключает/отключает бота как бизнес-бота."""
    from core.business_savemod_service import get_service

    user_id = bc.user.id

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if bc.is_enabled:
            if not user:
                user = UserSession(
                    bot_user_id=user_id,
                    savemod_enabled=True,
                    connection_type="business",
                    business_connection_id=bc.id,
                )
                session.add(user)
            else:
                user.connection_type = "business"
                user.business_connection_id = bc.id
                user.savemod_enabled = True
            await session.commit()

            try:
                get_service().register_connection(bc.id, user_id)
            except Exception as e:
                print(f"[BC] register_connection error: {e}")

            try:
                await bc.bot.send_message(
                    user_id,
                    "✅ <b>Business Connection подключён!</b>\n\n"
                    "SaveMod активирован — удалённые сообщения из бизнес-чатов "
                    "будут восстанавливаться и отправляться тебе.\n\n"
                    "Напиши /start для управления.",
                    parse_mode="HTML",
                )
            except Exception as e:
                print(f"[BC] Уведомление не доставлено {user_id}: {e}")
        else:
            if user:
                user.business_connection_id = None
                await session.commit()
            try:
                await bc.bot.send_message(
                    user_id,
                    "❌ Business Connection отключён. SaveMod деактивирован.",
                )
            except Exception:
                pass


# ─────────────────── ДИСКЛЕЙМЕР ──────────────────── #

@router.callback_query(F.data == "disclamer")
async def callback_disclamer(callback: CallbackQuery):
    await callback.answer()
    await safe_edit(
        callback.message,
        "⚠️ <b>Дисклеймер</b>\n\n"
        "Бота сделал Я, Данечек. Мне все равно на вас, на ваш акк, "
        "если хотите юзайте, если нет — не юзайте. "
        "Я не храню ваши данные, не взламываю аккаунты. "
        "Если есть баги, предложения — пишите мне.",
    )


# ─────────────────── ПРОФИЛЬ CALLBACKS ──────────────────── #

@router.callback_query(F.data == "toggle_savemod")
async def callback_toggle_savemod(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            return

        conn_type = getattr(user, "connection_type", "full")

        if conn_type == "full" and _savemod_service:
            if user.savemod_enabled:
                await _savemod_service.disable(user_id)
            else:
                await _savemod_service.enable(user_id)
            await session.refresh(user)
        else:
            user.savemod_enabled = not user.savemod_enabled
            await session.commit()

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

        result_bot = await session.execute(
            select(UserBot).where(UserBot.owner_id == user_id)
        )
        my_bots = result_bot.scalars().all()

    if user:
        active_groups = await _get_active_savemod_groups(callback.message.bot, user_id, user)
        await safe_edit(
            callback.message,
            _build_profile_text(user_id, user, my_bots, active_groups),
            get_profile_keyboard(user),
        )


@router.callback_query(F.data == "stop_tracker")
async def callback_stop_tracker(callback: CallbackQuery):
    user_id = callback.from_user.id
    try:
        await _tracker_service.stop(user_id)
        await callback.answer("Трекер остановлен")

        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserSession).where(UserSession.bot_user_id == user_id)
            )
            user = result.scalar_one_or_none()

            result_bot = await session.execute(
                select(UserBot).where(UserBot.owner_id == user_id)
            )
            my_bots = result_bot.scalars().all()

        if user:
            active_groups = await _get_active_savemod_groups(callback.message.bot, user_id, user)
            await safe_edit(
                callback.message,
                _build_profile_text(user_id, user, my_bots, active_groups),
                get_profile_keyboard(user),
            )
    except Exception as e:
        await callback.answer(f"Ошибка: {e}", show_alert=True)
