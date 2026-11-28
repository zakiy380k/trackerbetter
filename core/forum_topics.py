# core/forum_topics.py
import asyncio
from html import escape
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramAPIError
from sqlalchemy import select, delete

from db.session import AsyncSessionLocal
from db.models import UserForumTopic


class ForumTopicManager:
    def __init__(self, bot: Bot):
        self.bot = bot
        # Ключ: (owner_bot_id, scope) -> (forum_chat_id, message_thread_id)
        self._cache: dict[tuple[int, str], tuple[int, int]] = {}
        self._locks: dict[tuple[int, str], asyncio.Lock] = {}

    def _get_lock(self, key: tuple[int, str]) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    @staticmethod
    def build_topic_name(user_name: str, owner_bot_id: int) -> str:
        clean = (user_name or "").replace("\n", " ").strip()
        id_part = f"ID: {owner_bot_id}"
        if not clean or clean == f"ID:{owner_bot_id}":
            return id_part[:128]
        if str(owner_bot_id) in clean:
            return clean[:128]
        suffix = f" | {id_part}"
        return f"{clean[: 128 - len(suffix)]}{suffix}"

    @staticmethod
    def build_user_card(user_name: str, owner_bot_id: int) -> str:
        safe_name = escape((user_name or "").strip() or f"ID:{owner_bot_id}")
        return (
            f"👥 <b>Карточка Пользователя</b>\n\n"
            f"<blockquote>"
            f"<b>Имя:</b> <a href=\"tg://user?id={owner_bot_id}\">{safe_name}</a>\n"
            f"<b>ID:</b> <code>{owner_bot_id}</code>"
            f"</blockquote>"
        )

    async def _get_from_db(self, owner_bot_id: int, scope: str) -> tuple[int, int] | None:
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                select(UserForumTopic).where(
                    UserForumTopic.owner_bot_id == owner_bot_id,
                    UserForumTopic.scope == scope,
                )
            )
            row = res.scalars().first()
            if row:
                return (row.forum_chat_id, row.message_thread_id)
        return None

    async def _save_to_db(
        self,
        owner_bot_id: int,
        scope: str,
        forum_chat_id: int,
        thread_id: int,
    ):
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                select(UserForumTopic).where(
                    UserForumTopic.owner_bot_id == owner_bot_id,
                    UserForumTopic.scope == scope,
                )
            )
            rows = res.scalars().all()
            if rows:
                primary = rows[0]
                primary.forum_chat_id = forum_chat_id
                primary.target_user_id = owner_bot_id
                primary.message_thread_id = thread_id
                for extra in rows[1:]:
                    await session.delete(extra)
            else:
                session.add(
                    UserForumTopic(
                        owner_bot_id=owner_bot_id,
                        scope=scope,
                        forum_chat_id=forum_chat_id,
                        target_user_id=owner_bot_id,
                        message_thread_id=thread_id,
                    )
                )
            await session.commit()

    async def _delete_from_db(self, owner_bot_id: int, scope: str):
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(UserForumTopic).where(
                    UserForumTopic.owner_bot_id == owner_bot_id,
                    UserForumTopic.scope == scope,
                )
            )
            await session.commit()

    async def _create_topic_with_card(
        self,
        owner_bot_id: int,
        scope: str,
        forum_chat_id: int,
        user_name: str,
    ) -> int:
        topic_name = self.build_topic_name(user_name, owner_bot_id)
        topic = await self.bot.create_forum_topic(
            chat_id=forum_chat_id,
            name=topic_name,
        )
        thread_id = topic.message_thread_id

        # Карточка отправляется и закрепляется ровно один раз при создании топика.
        try:
            card_msg = await self.bot.send_message(
                chat_id=forum_chat_id,
                message_thread_id=thread_id,
                text=self.build_user_card(user_name, owner_bot_id),
                parse_mode="HTML",
            )
            try:
                await self.bot.pin_chat_message(
                    chat_id=forum_chat_id,
                    message_id=card_msg.message_id,
                    disable_notification=True,
                )
            except TelegramAPIError:
                pass
        except TelegramAPIError:
            pass

        self._cache[(owner_bot_id, scope)] = (forum_chat_id, thread_id)
        await self._save_to_db(owner_bot_id, scope, forum_chat_id, thread_id)
        return thread_id

    async def get_or_create_thread(
        self,
        owner_bot_id: int,
        scope: str,
        forum_chat_id: int,
        user_name: str,
    ) -> int:
        key = (owner_bot_id, scope)
        cached = self._cache.get(key)
        if cached and cached[0] == forum_chat_id:
            return cached[1]

        async with self._get_lock(key):
            cached = self._cache.get(key)
            if cached and cached[0] == forum_chat_id:
                return cached[1]

            db_val = await self._get_from_db(owner_bot_id, scope)
            if db_val and db_val[0] == forum_chat_id:
                self._cache[key] = db_val
                return db_val[1]

            return await self._create_topic_with_card(
                owner_bot_id=owner_bot_id,
                scope=scope,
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
        Отправляет сообщение/медиа в единый топик пользователя (owner_bot_id, scope).
        Если топик был удалён — пересоздаёт с карточкой и повторяет отправку.
        """
        _ = target_user_id  # Сохранён для обратной совместимости вызовов.
        thread_id = await self.get_or_create_thread(
            owner_bot_id=owner_bot_id,
            scope=scope,
            forum_chat_id=forum_chat_id,
            user_name=user_name,
        )
        try:
            return await send_fn(thread_id)
        except TelegramBadRequest as exc:
            if not self._is_topic_missing_error(exc):
                raise
            key = (owner_bot_id, scope)
            async with self._get_lock(key):
                self._cache.pop(key, None)
                await self._delete_from_db(owner_bot_id, scope)
                new_thread_id = await self._create_topic_with_card(
                    owner_bot_id=owner_bot_id,
                    scope=scope,
                    forum_chat_id=forum_chat_id,
                    user_name=user_name,
                )
            return await send_fn(new_thread_id)
