
import asyncio
import logging
from typing import Dict, Optional, List

from aiogram import Bot, Dispatcher
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import UserBot
from db.session import AsyncSessionLocal


class UserBotService:
    def __init__(self, savemod_service, session_manager, dp: Dispatcher):
        self.savemod_service = savemod_service
        self.session_manager = session_manager
        self.dp = dp
        self.running_bots: Dict[int, Bot] = {}

    def get_bots_list(self) -> List[Bot]:
        return list(self.running_bots.values())

    async def start_bot(self, user_bot: UserBot):
        if user_bot.id in self.running_bots:
            logging.warning(
                "Bot for user %s is already running.",
                user_bot.bot_user_id
            )
            return

        bot = None

        try:
            bot = Bot(token=user_bot.token)
            self.running_bots[user_bot.id] = bot

            task = asyncio.create_task(self._listen_bot(bot))

            self.dp.workflow_data[
                f"feed_task_{user_bot.id}"
            ] = task

            logging.info(
                "UserBot запущен → @%s",
                user_bot.username
            )

        except Exception:
            logging.exception(
                "Ошибка при запуске UserBot @%s",
                user_bot.username
            )

            self.running_bots.pop(user_bot.id, None)

            if bot:
                await bot.session.close()

    async def _listen_bot(self, bot: Bot):
        """Слушатель обновлений для динамически добавленного бота."""

        try:
            await bot.delete_webhook(drop_pending_updates=True)

            logging.info(
                "Запущен сбор обновлений для дочернего бота @%s",
                (await bot.get_me()).username
            )

            offset = 0

            while True:
                try:
                    updates = await bot.get_updates(
                        offset=offset,
                        timeout=30,
                        allowed_updates=[
                            "message",
                            "edited_message",
                            "callback_query",
                            "business_connection",
                            "business_message",
                            "edited_business_message",
                            "deleted_business_messages",
                        ]
                    )

                    for update in updates:
                        offset = update.update_id + 1
                        await self.dp.feed_update(bot, update)

                except asyncio.CancelledError:
                    raise

                except Exception:
                    logging.exception(
                        "Ошибка при получении обновлений дочернего бота"
                    )
                    await asyncio.sleep(2)

                await asyncio.sleep(0.3)

        except asyncio.CancelledError:
            logging.info("Прослушивание дочернего бота остановлено.")

        except Exception:
            logging.exception("Ошибка в listener дочернего бота")

    async def stop_bot(self, user_bot_id: int):
        if user_bot_id not in self.running_bots:
            return

        bot = self.running_bots.pop(user_bot_id)

        task = self.dp.workflow_data.pop(
            f"feed_task_{user_bot_id}",
            None
        )

        if task:
            task.cancel()

            try:
                await task
            except asyncio.CancelledError:
                pass

        try:
            await bot.session.close()
        except Exception:
            logging.exception(
                "Ошибка закрытия сессии бота ID %s",
                user_bot_id
            )

        logging.info(
            "UserBot с ID %s остановлен.",
            user_bot_id
        )

    async def load_all_bots(self):
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserBot).where(UserBot.is_active == True)
            )

            active_bots = result.scalars().all()

            for user_bot in active_bots:
                try:
                    await self.start_bot(user_bot)

                except Exception:
                    logging.exception(
                        "Ошибка загрузки UserBot @%s",
                        user_bot.username
                    )

    async def add_bot(
        self,
        owner_id: int,
        token: str
    ) -> Optional[UserBot]:

        test_bot = None

        try:
            logging.info("add_bot: начинаю проверку токена")

            test_bot = Bot(token=token)

            logging.info("add_bot: отправляю запрос get_me")

            me = await asyncio.wait_for(
                test_bot.get_me(),
                timeout=15
            )

            logging.info(
                "add_bot: токен проверен, username=%s",
                me.username
            )

            async with AsyncSessionLocal() as session:
                user_bot = UserBot(
                    owner_id=owner_id,
                    token=token,
                    username=me.username,
                    title=me.first_name or me.username,
                    is_active=True
                )

                session.add(user_bot)
                await session.commit()
                await session.refresh(user_bot)

            logging.info(
                "add_bot: бот сохранён в БД, id=%s",
                user_bot.id
            )

            bot = Bot(token=user_bot.token)

            self.running_bots[user_bot.id] = bot

            task = asyncio.create_task(
                self._listen_bot(bot)
            )

            self.dp.workflow_data[
                f"feed_task_{user_bot.id}"
            ] = task

            logging.info(
                "add_bot: бот успешно добавлен, id=%s",
                user_bot.id
            )

            return user_bot

        except asyncio.TimeoutError:
            logging.error(
                "add_bot: проверка токена превысила 15 секунд"
            )
            return None

        except Exception:
            logging.exception(
                "add_bot: ошибка при добавлении UserBot"
            )
            return None

        finally:
            if test_bot is not None:
                try:
                    await test_bot.session.close()
                except Exception:
                    logging.exception(
                        "add_bot: ошибка закрытия временной сессии"
                    )
