import html as html_lib
import json
from aiogram import Router, F
from aiogram.filters import Command, CommandObject
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    FSInputFile,
    Message,
    CallbackQuery,
    BusinessConnection,
    BotCommand,
    BotCommandScopeDefault,
    Update,
)
from aiogram.methods.base import TelegramMethod
from sqlalchemy import select, distinct

from db.models import UserBot, UserSession, UserForumTopic
from db.session import AsyncSessionLocal
from core import tasks

try:
    from aiogram.methods.send_widget import SendWidget
except ImportError:
    class SendWidget(TelegramMethod[Message]):
        """sendWidget для Telegram Bot API 10.4+."""
        __returning__ = Message
        __api_method__ = "sendWidget"

        chat_id: int
        html: str
        data: str | None = None
        business_connection_id: str | None = None


class AnswerWidgetQuery(TelegramMethod[bool]):
    """answerWidgetQuery для Telegram Bot API 10.4+."""
    __returning__ = bool
    __api_method__ = "answerWidgetQuery"

    widget_query_id: str
    data: str | None = None
    text: str | None = None
    show_alert: bool = False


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

WELCOME_TEXT = (
    "🔥 <b>TrackerZaki</b> — сохраняет удалённые и отредактированные сообщения в Telegram.\n\n"
    "<blockquote>"
    "Чтобы сохранить сгорающее медиа — ответь на него любым сообщением.\n"
    "<i>Например: «Чуть позже гляну»</i>"
    "</blockquote>"
)

CONNECT_TEXT = (
    "🔌 <b>Быстрое подключение</b>\n\n"
    "<blockquote>"
    "• <b>Business Connection (рекомендуем)</b> — подключается за 30 секунд без входа в аккаунт.\n"
    "• <b>Full Connection (расширенный)</b> — через сессию, с мониторингом активности."
    "</blockquote>"
)

BUSINESS_TEXT = (
    "💼 <b>Business Connection (3 шага)</b>\n\n"
    "<blockquote>"
    "1. Нажми <b>«Скопировать»</b> ниже.\n"
    "2. Открой <b>Настройки → Бизнес / Чат-боты</b>.\n"
    "3. Вставь <b>@TrackerZaki_Bot</b> и нажми <b>«Проверить подключение»</b>."
    "</blockquote>"
)


async def setup_bot_menu_commands(bot):
    """Регистрирует встроенные команды для кнопки меню в Telegram."""
    commands = [
        BotCommand(command="start", description="Открыть профиль или меню"),
        BotCommand(command="setforum", description="Привязать форум-группу"),
        BotCommand(command="unsetforum", description="Отвязать форум-группу"),
        BotCommand(command="auth", description="Расширенный вход через аккаунт"),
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
        _button_row(_rich_button("💼 Business Connection (быстро)", callback_data="mode_business", style="success")),
        _button_row(_rich_button("🔐 Full Connection (расширенный)", callback_data="agree", style="primary")),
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


def _get_profile_fallback_keyboard(user: UserSession) -> list[str]:
    rows = []
    if user.savemod_enabled:
        rows.append(_button_row(
            _rich_button("⏻ Выключить SaveMod", callback_data="toggle_savemod", style="danger")
        ))
    else:
        rows.append(_button_row(
            _rich_button("✓ Включить SaveMod", callback_data="toggle_savemod", style="success")
        ))

    if getattr(user, "custom_forum_enable", False) and getattr(user, "custom_forum_chat_id", None):
        rows.append(_button_row(
            _rich_button("🗑 Отвязать форум", callback_data="unlink_forum")
        ))

    if getattr(user, "connection_type", "full") != "business" and tasks.is_tracker_running(user.bot_user_id):
        rows.append(_button_row(
            _rich_button("⏹ Остановить Трекер", callback_data="stop_tracker", style="danger")
        ))

    rows.append(_button_row(
        _rich_button("🔌 Подключить", callback_data="open_connect", style="primary"),
        _rich_button("🤖 Добавить бота", callback_data="create_bot", style="success"),
    ))
    return rows


# ─────────────────────── АКТИВНЫЕ ГРУППЫ SAVEMOD ─────────────────────── #

async def _get_active_savemod_groups(bot, user_id: int, user: UserSession) -> list[str]:
    """Возвращает список активных групп SaveMod для пользователя с кликабельными ссылками."""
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
    for cid in group_ids[:15]:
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
            lines.append(f'<a href="{safe_link}">{safe_title}</a> <code>({cid})</code>')
        else:
            lines.append(f"{safe_title} <code>({cid})</code>")

    return lines


# ─────────────────────── WIDGET ПРОФИЛЯ ─────────────────────────── #

def build_profile_widget(
    user_id: int,
    full_name: str,
    user: UserSession,
    user_bots: list,
    active_savemod_groups: list[str] | None = None,
) -> str:
    """Собирает HTML-разметку виджета профиля."""
    safe_name = html_lib.escape(full_name or f"User {user_id}")
    sm_enabled = bool(getattr(user, "savemod_enabled", False))
    sm_status = "🟢 Включен" if sm_enabled else "🔴 Выключен"
    conn_type = getattr(user, "connection_type", "full")
    has_forum = bool(getattr(user, "custom_forum_enable", False) and getattr(user, "custom_forum_chat_id", None))

    tracker_running = bool(conn_type != "business" and tasks.is_tracker_running(user_id))

    if conn_type == "business":
        bc_status = "✅ Активно" if getattr(user, "business_connection_id", None) else "❌ Неактивно"
        conn_block = (
            "<div>💼 <b>Режим:</b> Business Connection</div>"
            f"<div>🔗 <b>Подключение:</b> {bc_status}</div>"
            f"<div>💾 <b>SaveMod:</b> {sm_status}</div>"
        )
    else:
        tr_status = "🟢 Запущен" if tracker_running else "🔴 Остановлен"
        conn_block = (
            "<div>🔐 <b>Режим:</b> Полный доступ</div>"
            f"<div>💾 <b>SaveMod:</b> {sm_status}</div>"
            f"<div>📡 <b>Tracker:</b> {tr_status}</div>"
        )

    groups = active_savemod_groups or []
    groups_html = (
        "".join(f"<div class='row'>• {g}</div>" for g in groups[:15])
        if groups
        else "<div class='muted'>Нет активных групп SaveMod (/setforum)</div>"
    )

    bots_html = (
        "".join(
            f"<div class='row'>• @{html_lib.escape(str(b.username))}</div>"
            for b in (user_bots or [])[:15]
        )
        if user_bots
        else "<div class='muted'>Нет созданных ботов</div>"
    )

    toggle_label = "⏻ Выключить SaveMod" if sm_enabled else "✓ Включить SaveMod"
    toggle_cls = "btn danger" if sm_enabled else "btn ok"

    unlink_forum_html = (
        "<button class='btn sec' onclick=\"sendAction('unlink_forum')\">🗑 Отвязать форум</button>"
        if has_forum
        else ""
    )

    stop_tracker_html = (
        "<button class='btn danger' onclick=\"sendAction('stop_tracker')\">⏹ Остановить Трекер</button>"
        if tracker_running
        else ""
    )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 8px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13px;
    color: var(--tg-theme-text-color, #ffffff);
    background: transparent;
  }}
  .card {{
    border-radius: 14px;
    padding: 12px;
    background: var(--tg-theme-secondary-bg-color, rgba(255, 255, 255, 0.06));
  }}
  .head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    padding-bottom: 8px;
    border-bottom: 1px solid rgba(128, 128, 128, 0.22);
  }}
  .name {{ font-size: 15px; font-weight: 700; word-break: break-word; }}
  .uid {{ font-size: 11px; opacity: 0.7; font-family: monospace; white-space: nowrap; }}
  .block {{
    padding: 8px 0;
    border-bottom: 1px solid rgba(128, 128, 128, 0.22);
    line-height: 1.45;
  }}
  .title {{ font-size: 12px; font-weight: 700; margin-bottom: 4px; }}
  .row {{ font-size: 12px; padding: 2px 0; word-break: break-word; }}
  .row a {{ color: var(--tg-theme-link-color, #6ab7ff); text-decoration: none; }}
  code {{ font-family: monospace; font-size: 11px; opacity: 0.85; }}
  .muted {{ font-size: 12px; opacity: 0.65; font-style: italic; }}
  .actions {{ display: flex; flex-direction: column; gap: 6px; padding-top: 10px; }}
  .row-btns {{ display: flex; gap: 6px; }}
  .btn {{
    width: 100%;
    border: 0;
    border-radius: 10px;
    padding: 8px 10px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    color: #fff;
    background: var(--tg-theme-button-color, #3390ec);
  }}
  .btn.ok {{ background: #2ea043; }}
  .btn.danger {{ background: #cf222e; }}
  .btn.sec {{ background: rgba(128, 128, 128, 0.25); color: var(--tg-theme-text-color, #fff); }}
</style>
</head>
<body>
  <div class="card">
    <div class="head">
      <span class="name">👤 {safe_name}</span>
      <span class="uid">ID: <code>{user_id}</code></span>
    </div>
    <div class="block">{conn_block}</div>
    <div class="block">
      <div class="title">📁 АКТИВНЫЕ ГРУППЫ SAVEMOD ({len(groups)})</div>
      {groups_html}
    </div>
    <div class="block">
      <div class="title">🤖 ТВОИ БОТЫ ({len(user_bots or [])})</div>
      {bots_html}
    </div>
    <div class="actions">
      <button class="{toggle_cls}" onclick="sendAction('toggle_savemod')">{toggle_label}</button>
      {unlink_forum_html}
      {stop_tracker_html}
      <div class="row-btns">
        <button class="btn" onclick="sendAction('open_connect')">🔌 Подключить</button>
        <button class="btn ok" onclick="sendAction('create_bot')">🤖 Добавить бота</button>
      </div>
      <button class="btn sec" onclick="sendAction('refresh')">🔄 Обновить</button>
    </div>
  </div>
  <script>
    async function sendAction(action) {{
      if (!window.TelegramWidget || !TelegramWidget.request) return;
      const raw = await TelegramWidget.request(JSON.stringify({{ a: action }}));
      if (!raw) return;
      try {{
        const res = JSON.parse(raw);
        if (res.reload) location.reload();
      }} catch (_) {{}}
    }}
  </script>
</body>
</html>"""


def _build_profile_fallback_text(
    user_id: int,
    full_name: str,
    user: UserSession,
    user_bots: list,
    active_savemod_groups: list[str] | None = None,
) -> str:
    safe_name = html_lib.escape(full_name or f"User {user_id}")
    sm_status = "🟢 Включен" if user.savemod_enabled else "🔴 Выключен"
    conn_type = getattr(user, "connection_type", "full")

    if conn_type == "business":
        bc_status = "✅ Активно" if user.business_connection_id else "❌ Неактивно"
        conn_info = (
            "💼 <b>Режим:</b> Business Connection\n"
            f"🔗 <b>Подключение:</b> {bc_status}\n"
            f"💾 <b>SaveMod:</b> {sm_status}"
        )
    else:
        tr_status = "🟢 Запущен" if tasks.is_tracker_running(user_id) else "🔴 Остановлен"
        conn_info = (
            "🔐 <b>Режим:</b> Полный доступ\n"
            f"💾 <b>SaveMod:</b> {sm_status}\n"
            f"📡 <b>Tracker:</b> {tr_status}"
        )

    bots_text = (
        "\n".join(f"• @{html_lib.escape(str(b.username))}" for b in user_bots)
        if user_bots
        else "<i>Нет созданных ботов</i>"
    )
    groups = active_savemod_groups or []
    groups_text = "\n".join(groups) if groups else "<i>Нет активных групп SaveMod (/setforum)</i>"

    return (
        f"👤 <b>{safe_name}</b> (<code>{user_id}</code>)\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"{conn_info}\n\n"
        f"📁 <b>Группы SaveMod ({len(groups)})</b>\n{groups_text}\n\n"
        f"🤖 <b>Боты ({len(user_bots)})</b>\n{bots_text}"
    )


async def send_profile_widget(bot, chat_id: int, user_id: int, full_name: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

        result_bot = await session.execute(
            select(UserBot).where(UserBot.owner_id == user_id)
        )
        my_bots = result_bot.scalars().all()

    if not user:
        return None

    active_groups = await _get_active_savemod_groups(bot, user_id, user)
    widget_html = build_profile_widget(
        user_id=user_id,
        full_name=full_name,
        user=user,
        user_bots=my_bots,
        active_savemod_groups=active_groups,
    )

    try:
        return await bot(SendWidget(chat_id=chat_id, html=widget_html))
    except TelegramBadRequest as e:
        print(f"[start] SendWidget fallback ({e}): using rich message")
        fallback_html = (
            _build_profile_fallback_text(user_id, full_name, user, my_bots, active_groups)
            + "".join(_get_profile_fallback_keyboard(user))
        )
        return await send_rich_message(bot, chat_id, fallback_html)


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
async def start_command_handler(message: Message, command: CommandObject | None = None):
    user_id = message.from_user.id
    full_name = message.from_user.full_name or message.from_user.first_name or f"User {user_id}"
    start_arg = (command.args or "").strip()[:128] if command else ""

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if start_arg and user and hasattr(user, "start_payload") and not getattr(user, "start_payload", None):
            user.start_payload = start_arg
            await session.commit()

    if user and (user.business_connection_id or user.session_string):
        await send_profile_widget(message.bot, message.chat.id, user_id, full_name)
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
        "• /setforum — привязать форум-группу по темам\n"
        "• /unsetforum — отвязать форум-группу\n"
        "• /auth — расширенный вход через аккаунт\n"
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
            "SaveMod работает — удалённые и изменённые сообщения из бизнес-чатов "
            "будут восстанавливаться и отправляться тебе.\n\n"
            "Напиши /start чтобы открыть профиль.",
        )
    else:
        await safe_edit(
            callback.message,
            "❌ <b>Подключение не найдено</b>\n\n"
            "Убедись, что добавил бота в:\n"
            "<b>Настройки → Бизнес / Чат-боты</b>\n\n"
            "После добавления нажми кнопку снова.",
            get_business_keyboard(),
        )


@router.callback_query(F.data == "unlink_forum")
async def callback_unlink_forum(callback: CallbackQuery):
    user_id = callback.from_user.id
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.bot_user_id == user_id)
        )
        user = result.scalar_one_or_none()
        if user:
            user.custom_forum_enable = False
            user.custom_forum_chat_id = None
            await session.commit()

    await callback.answer("Форум отвязан")
    await safe_edit(
        callback.message,
        "✅ Привязка форум-группы отключена. Напиши /start, чтобы открыть профиль.",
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
                    "SaveMod активирован — удалённые и изменённые сообщения из бизнес-чатов "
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


# ─────────────────── WIDGET QUERIES (ПРОФИЛЬ) ──────────────────── #

async def _handle_widget_query(update: Update, bot):
    """Обрабатывает клики внутри виджета профиля."""
    wq = getattr(update, "widget_query", None)
    if not wq:
        return

    user_id = wq.from_user.id

    action = None
    try:
        parsed = json.loads(wq.query or "{}")
        action = parsed.get("a")
    except Exception:
        action = wq.query

    if action == "toggle_savemod":
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserSession).where(UserSession.bot_user_id == user_id)
            )
            user = result.scalar_one_or_none()
            if not user:
                await bot(AnswerWidgetQuery(widget_query_id=wq.id, text="Профиль не найден"))
                return

            conn_type = getattr(user, "connection_type", "full")
            if conn_type == "full" and _savemod_service:
                if user.savemod_enabled:
                    await _savemod_service.disable(user_id)
                else:
                    await _savemod_service.enable(user_id)
            else:
                user.savemod_enabled = not user.savemod_enabled
                await session.commit()

        await bot(AnswerWidgetQuery(
            widget_query_id=wq.id,
            data=json.dumps({"reload": True}),
        ))
        return

    if action == "unlink_forum":
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserSession).where(UserSession.bot_user_id == user_id)
            )
            user = result.scalar_one_or_none()
            if user:
                user.custom_forum_enable = False
                user.custom_forum_chat_id = None
                await session.commit()

        await bot(AnswerWidgetQuery(
            widget_query_id=wq.id,
            text="Форум отвязан",
            data=json.dumps({"reload": True}),
        ))
        return

    if action == "stop_tracker":
        try:
            if _tracker_service:
                await _tracker_service.stop(user_id)
            await bot(AnswerWidgetQuery(
                widget_query_id=wq.id,
                text="Трекер остановлен",
                data=json.dumps({"reload": True}),
            ))
        except Exception as e:
            await bot(AnswerWidgetQuery(
                widget_query_id=wq.id,
                text=f"Ошибка: {e}",
                show_alert=True,
            ))
        return

    if action == "refresh":
        await bot(AnswerWidgetQuery(
            widget_query_id=wq.id,
            data=json.dumps({"reload": True}),
        ))
        return

    if action == "open_connect":
        await bot(AnswerWidgetQuery(widget_query_id=wq.id))
        await send_rich_message(
            bot,
            user_id,
            CONNECT_TEXT + "".join(get_connect_keyboard()),
        )
        return

    if action == "create_bot":
        await bot(AnswerWidgetQuery(widget_query_id=wq.id))
        create_btn = _button_row(
            _rich_button("🤖 Создать бота", callback_data="create_bot", style="success")
        )
        await send_rich_message(
            bot,
            user_id,
            "🤖 <b>Создание бота</b>\n\nНажми кнопку ниже, чтобы продолжить." + create_btn,
        )
        return

    await bot(AnswerWidgetQuery(widget_query_id=wq.id))


if "update" in router.observers:
    @router.observers["update"].filter(F.widget_query)
    async def _on_widget_query_observer(event: Update, bot):
        await _handle_widget_query(event, bot)