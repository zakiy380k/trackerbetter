# core/forum_topics.py
import asyncio
import logging
from html import escape
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramAPIError
from sqlalchemy import select, delete

from db.session import AsyncSessionLocal
from db.models import UserForumTopic
from core.log_security import require_forum_chat, send_protected

logger = logging.getLogger(__name__)


class ForumTopicManager:
    def __init__(self, bot: Bot):
        self.bot = bot
        # Для scope="admin": (owner_bot_id, "admin", 0) -> (forum_chat_id, message_thread_id)
        # Для scope="user":  (owner_bot_id, "user", target_user_id) -> (forum_chat_id, message_thread_id)
        self._cache: dict[tuple[int, str, int], tuple[int, int]] = {}
        self._locks: dict[tuple[int, str, int], asyncio.Lock] = {}

    @staticmethod
    def _make_key(owner_bot_id: int, scope: str, target_user_id: int | None = None) -> tuple[int, str, int]:
        if scope == "admin":
            return (owner_bot_id, "admin", 0)
        resolved_target = target_user_id if target_user_id else owner_bot_id
        return (owner_bot_id, scope, resolved_target)

    def _get_lock(self, key: tuple[int, str, int]) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    @staticmethod
    def build_topic_name(user_name: str, entity_id: int) -> str:
        clean = (user_name or "").replace("\n", " ").strip()
        id_part = f"ID: {entity_id}"
        if not clean or clean == f"ID:{entity_id}":
            return id_part[:128]
        if str(entity_id) in clean:
            return clean[:128]
        suffix = f" | {id_part}"
        return f"{clean[: 128 - len(suffix)]}{suffix}"

    @staticmethod
    def build_user_card(user_name: str, entity_id: int) -> str:
        safe_name = escape((user_name or "").strip() or f"ID:{entity_id}")
        return (
            f"👥 <b>Карточка Пользователя</b>\n\n"
            f"<blockquote>"
            f"<b>Имя:</b> <a href=\"tg://user?id={entity_id}\">{safe_name}</a>\n"
            f"<b>ID:</b> <code>{entity_id}</code>"
            f"</blockquote>"
        )

    async def _get_from_db(self, key: tuple[int, str, int]) -> tuple[int, int] | None:
        owner_bot_id, scope, db_target_id = key
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                select(UserForumTopic).where(
                    UserForumTopic.owner_bot_id == owner_bot_id,
                    UserForumTopic.scope == scope,
                    UserForumTopic.target_user_id == db_target_id,
                )
            )
            row = res.scalars().first()
            if row:
                return (row.forum_chat_id, row.message_thread_id)
        return None

    async def _save_to_db(
        self,
        key: tuple[int, str, int],
        forum_chat_id: int,
        thread_id: int,
    ):
        owner_bot_id, scope, db_target_id = key
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                select(UserForumTopic).where(
                    UserForumTopic.owner_bot_id == owner_bot_id,
                    UserForumTopic.scope == scope,
                    UserForumTopic.target_user_id == db_target_id,
                )
            )
            rows = res.scalars().all()
            if rows:
                primary = rows[0]
                primary.forum_chat_id = forum_chat_id
                primary.message_thread_id = thread_id
                for extra in rows[1:]:
                    await session.delete(extra)
            else:
                session.add(
                    UserForumTopic(
                        owner_bot_id=owner_bot_id,
                        scope=scope,
                        forum_chat_id=forum_chat_id,
                        target_user_id=db_target_id,
                        message_thread_id=thread_id,
                    )
                )
            await session.commit()

    async def _delete_from_db(self, key: tuple[int, str, int]):
        owner_bot_id, scope, db_target_id = key
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(UserForumTopic).where(
                    UserForumTopic.owner_bot_id == owner_bot_id,
                    UserForumTopic.scope == scope,
                    UserForumTopic.target_user_id == db_target_id,
                )
            )
            await session.commit()

    async def _create_topic_with_card(
        self,
        key: tuple[int, str, int],
        forum_chat_id: int,
        user_name: str,
    ) -> int:
        owner_bot_id, scope, db_target_id = key
        card_entity_id = owner_bot_id if scope == "admin" else db_target_id

        await require_forum_chat(self.bot, forum_chat_id, owner_bot_id, scope)
        topic_name = self.build_topic_name(user_name, card_entity_id)
        topic = await self.bot.create_forum_topic(
            chat_id=forum_chat_id,
            name=topic_name,
        )
        thread_id = topic.message_thread_id

        # Карточка отправляется и закрепляется ровно один раз при создании топика.
        try:
            card_msg = await send_protected(
                self.bot, owner_bot_id, scope, self.bot.send_message, forum_chat_id,
                message_thread_id=thread_id,
                text=self.build_user_card(user_name, card_entity_id),
                parse_mode="HTML",
            )
            try:
                await self.bot.pin_chat_message(
                    chat_id=forum_chat_id,
                    message_id=card_msg.message_id,
                    disable_notification=True,
                )
            except TelegramAPIError as e:
                logger.warning("[ForumTopicManager] Не удалось закрепить карточку")
        except TelegramAPIError as e:
            logger.warning("[ForumTopicManager] Не удалось отправить карточку")

        self._cache[key] = (forum_chat_id, thread_id)
        await self._save_to_db(key, forum_chat_id, thread_id)
        return thread_id

    async def get_or_create_thread(
        self,
        owner_bot_id: int,
        scope: str,
        forum_chat_id: int,
        user_name: str,
        target_user_id: int | None = None,
    ) -> int:
        await require_forum_chat(self.bot, forum_chat_id, owner_bot_id, scope)
        key = self._make_key(owner_bot_id, scope, target_user_id)
        cached = self._cache.get(key)
        if cached and cached[0] == forum_chat_id:
            return cached[1]

        async with self._get_lock(key):
            cached = self._cache.get(key)
            if cached and cached[0] == forum_chat_id:
                return cached[1]

            db_val = await self._get_from_db(key)
            if db_val and db_val[0] == forum_chat_id:
                self._cache[key] = db_val
                return db_val[1]

            return await self._create_topic_with_card(
                key=key,
                forum_chat_id=forum_chat_id,
                user_name=user_name,
            )

    @staticmethod
    def _is_topic_missing_error(exc: TelegramBadRequest) -> bool:
        msg = exc.message.lower()
        return any(
            token in msg
            for token in ("thread not found", "topic_deleted", "topic deleted", "message thread")
        )

    async def send_to_topic(
        self,
        owner_bot_id: int,
        scope: str,
        forum_chat_id: int,
        user_name: str,
        send_fn,
        target_user_id: int | None = None,
    ):
        """
        Отправляет сообщение/медиа в топик:
        - при scope="admin": единый топик пользователя бота (owner_bot_id)
        - при scope="user": отдельный топик собеседника (target_user_id) в форум-группе пользователя бота
        """
        key = self._make_key(owner_bot_id, scope, target_user_id)
        thread_id = await self.get_or_create_thread(
            owner_bot_id=owner_bot_id,
            scope=scope,
            forum_chat_id=forum_chat_id,
            user_name=user_name,
            target_user_id=target_user_id,
        )
        try:
            return await send_fn(thread_id)
        except TelegramBadRequest as exc:
            if not self._is_topic_missing_error(exc):
                raise
            await require_forum_chat(self.bot, forum_chat_id, owner_bot_id, scope)
            async with self._get_lock(key):
                self._cache.pop(key, None)
                await self._delete_from_db(key)
                new_thread_id = await self._create_topic_with_card(
                    key=key,
                    forum_chat_id=forum_chat_id,
                    user_name=user_name,
                )
            return await send_fn(new_thread_id)
