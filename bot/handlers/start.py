from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    FSInputFile,
    Message,
    CallbackQuery,
    BusinessConnection,
    ChatMemberUpdated,
    BotCommand,
    BotCommandScopeDefault,
)
from aiogram.methods.base import TelegramMethod
from sqlalchemy import select

from db.models import UserBot, UserSession
from db.session import AsyncSessionLocal
from core import tasks

router = Router()

# Хранилище групп, где состоит бот: chat_id -> title
_bot_groups: dict[int, str] = {}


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


# ─────────────────── ОТСЛЕЖИВАНИЕ ГРУПП БОТА ─────────────────── #

@router.my_chat_member()
async def on_my_chat_member(event: ChatMemberUpdated):
    """Обновляет список групп, в которых состоит бот."""
    chat = event.chat
    if chat.type not in ("group", "supergroup"):
        return

    new_status = event.new_chat_member.status
    if new_status in ("member", "administrator", "creator"):
        _bot_groups[chat.id] = chat.title or f"ID:{chat.id}"
    elif new_status in ("left", "kicked"):
        _bot_groups.pop(chat.id, None)


async def _get_bot_groups_list(bot, user_id: int) -> list[str]:
    """Возвращает актуальный список групп, где сейчас состоит бот."""
    candidate_ids: set[int] = set(_bot_groups.keys())

    async with AsyncSessionLocal() as session:
        res = await session.execute(
            select(UserSession.custom_forum_chat_id).where(
                UserSession.bot_user_id == user_id,
                UserSession.custom_forum_chat_id.is_not(None),
            )
        )
        for cid in res.scalars().all():
            if cid:
                candidate_ids.add(int(cid))

    result_lines: list[str] = []
    for cid in list(candidate_ids)[:30]:
        try:
            member = await bot.get_chat_member(cid, bot.id)
            if getattr(member, "status", None) in ("left", "kicked"):
                _bot_groups.pop(cid, None)
                continue
            chat = await bot.get_chat(cid)
            title = chat.title or _bot_groups.get(cid) or f"ID:{cid}"
            _bot_groups[cid] = title
            result_lines.append(f"• {title}")
        except Exception:
            continue

    return result_lines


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


# ─────────────────────── ПРОФИЛЬ ─────────────────────────── #

def _build_profile_text(
    user_id: int,
    user: UserSession,
