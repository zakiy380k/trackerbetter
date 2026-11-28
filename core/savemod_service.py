# core/savemod_service.py
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
from html import escape

import os
from datetime import datetime
from telethon import events
from sqlalchemy import select
from aiogram.types import BufferedInputFile
from db.session import AsyncSessionLocal
from db.models import SavedMessage, UserSession

# ID вашего канала для логов медиа
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "-1004327024615"))


class SaveModService:
    def __init__(self, bot, session_manager):
        from core.forum_topics import ForumTopicManager
        self.bot = bot
        self.topics = ForumTopicManager(bot)
        self.session_manager = session_manager
        self._attached_clients = set()
        self._names_cache = {}  # Кэш имен для ускорения экспорта
        self._handlers = {}

    async def enable(self, bot_user_id: int):
        client = await self.session_manager.get_client(bot_user_id)

        if client is None:
            client = await self.session_manager.get_client(bot_user_id)

        if client is None:
            raise RuntimeError("❌ Сначала авторизуйся (/auth)")

        if not client.is_connected():
            await client.connect()

        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserSession).where(UserSession.bot_user_id == bot_user_id)
            )
            user = result.scalar_one_or_none()
            if not user:
                raise RuntimeError("❌ Пользователь не найден в БД")

            user.savemod_enabled = True
            await session.commit()

        self._attach_handlers(client, bot_user_id)
        self._attached_clients.add(bot_user_id)

    async def disable(self, bot_user_id: int):
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserSession).where(UserSession.bot_user_id == bot_user_id)
            )
            user = result.scalar_one_or_none()
            if user:
                user.savemod_enabled = False
                await session.commit()

        client = await self.session_manager.get_client(bot_user_id)

        if client and bot_user_id in self._handlers:
            for handler in self._handlers[bot_user_id]:
                client.remove_event_handler(handler)
            del self._handlers[bot_user_id]

        if bot_user_id in self._attached_clients:
            self._attached_clients.remove(bot_user_id)

    async def on_new_message(self, event, client, owner_id):
        if not event.is_private or event.chat_id == 8418446543:
            return

        async with AsyncSessionLocal() as session:
            exists = await session.execute(
                select(SavedMessage).where(
                    SavedMessage.owner_bot_id == owner_id,
                    SavedMessage.message_id == event.id,
                    SavedMessage.chat_id == event.chat_id
                )
            )
            if exists.scalar():
                return

        is_ttl = False
        if event.media:
            if hasattr(event.media, 'ttl_seconds') and event.media.ttl_seconds:
                is_ttl = True
            elif hasattr(event.media, 'video') and getattr(event.media.video, 'ttl_seconds', None):
                is_ttl = True

        media_id = None
        if event.media:
            prefix = "🔥 <b>САМОУНИЧТОЖАЮЩЕЕСЯ МЕДИА</b>\n" if is_ttl else ""
            media_id = await self._forward_and_get_id(event, client, owner_id, prefix=prefix)

            if is_ttl:
                sender_name = await self.get_entity_name(client, event.sender_id)
                sender_link = f"tg://user?id={event.sender_id}"
                text = (
                    f"🔥 <b>Самоуничтожающееся сообщение</b>\n\n"
                    f"<blockquote>"
                    f"<b>От: <a href=\"{sender_link}\">{sender_name}</a></b>\n"
                    f"</blockquote>\n"
                    f"@TrackerZaki_Bot"
                )

                try:
                    if event.video_note:
                        await self.bot.send_video_note(chat_id=owner_id, video_note=media_id)
                        await self.bot.send_message(chat_id=owner_id, text=text, parse_mode="HTML")
                    elif event.photo:
                        await self.bot.send_photo(chat_id=owner_id, photo=media_id, caption=text, parse_mode="HTML")
                    else:
                        await self.bot.send_document(chat_id=owner_id, document=media_id, caption=text, parse_mode="HTML")
                except Exception as e:
                    print(f"Ошибка мгновенной пересылки: {e}")

        await self._save_to_db(event, owner_id, file_id=media_id)

    async def on_deleted(self, event, client, owner_id):
        for msg_id in event.deleted_ids:
            async with AsyncSessionLocal() as session:
                filters = [
                    SavedMessage.owner_bot_id == owner_id,
                    SavedMessage.message_id == msg_id,
                ]
                if getattr(event, "chat_id", None):
                    filters.append(SavedMessage.chat_id == event.chat_id)

                result = await session.execute(
                    select(SavedMessage).where(*filters)
                )
                msgs = result.scalars().all()
                if not msgs:
                    continue

            for msg in msgs:
                sender_name = await self.get_entity_name(client, msg.sender_id)
                sender_link = f"tg://user?id={msg.sender_id}"
                info_text = (
                    f"🗑 Это сообщение было удалено\n\n"
                    f'<blockquote><b><a href="{sender_link}">{sender_name}</a></b>\n'
                    f"{msg.text or ''}</blockquote>\n"
                    f"<b>@TrackerZaki_Bot</b>"
                )

                try:
                    if msg.file_id:
                        sent = False

                        try:
                            await self.bot.send_video_note(chat_id=owner_id, video_note=msg.file_id)
                            await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")
                            sent = True
                        except Exception as e:
                            if "type" not in str(e).lower():
                                print(f"Ошибка при попытке send_video_note: {e}")

                        if not sent:
                            send_order = [
                                ("send_photo",    {"photo":    msg.file_id, "caption": info_text, "parse_mode": "HTML"}),
                                ("send_video",    {"video":    msg.file_id, "caption": info_text, "parse_mode": "HTML"}),
                                ("send_voice",    {"voice":    msg.file_id, "caption": info_text, "parse_mode": "HTML"}),
                                ("send_audio",    {"audio":    msg.file_id, "caption": info_text, "parse_mode": "HTML"}),
                                ("send_document", {"document": msg.file_id, "caption": info_text, "parse_mode": "HTML"}),
                            ]

                            for method_name, kwargs in send_order:
                                try:
                                    await getattr(self.bot, method_name)(chat_id=owner_id, **kwargs)
                                    sent = True
                                    break
                                except Exception as e:
                                    if "type" in str(e).lower():
                                        continue
                                    break

                        if not sent:
                            await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")
                    else:
                        await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")

                    forum_chat_id = await self._get_user_forum_chat_id(owner_id)
                    if forum_chat_id:
                        await self._send_deleted_to_user_forum(forum_chat_id, owner_id, client, msg, info_text)

                except Exception as e:
                    print(f"❌ Ошибка в on_deleted: {e}")

    async def on_edit(self, event, client, owner_id):
        if not event.is_private:
            return
        msg_id = event.id

        async with AsyncSessionLocal() as session:
            filters = [
                SavedMessage.owner_bot_id == owner_id,
                SavedMessage.message_id == msg_id,
            ]
            if getattr(event, "chat_id", None):
                filters.append(SavedMessage.chat_id == event.chat_id)

            result = await session.execute(
                select(SavedMessage).where(*filters)
            )
            msg = result.scalars().first()

            if not msg or msg.text == event.text:
                return

            old_text = msg.text
            new_text = event.text
            msg.text = new_text
            await session.commit()

            sender_name = await self.get_entity_name(client, msg.sender_id)
            info_text = (
                f"🔏 <b><a href=\"tg://user?id={msg.sender_id}\">{sender_name}</a></b> изменил сообщение.\n\n"
                f"Старый текст\n"
                f"<blockquote>{old_text or 'Нет текста'}</blockquote>\n"
                f"Новый текст\n"
                f"<blockquote>{new_text or 'Нет текста'}</blockquote>\n"
                f"<b>@TrackerZaki_Bot</b>"
            )

            try:
                if msg.file_id:
                    try:
                        await self.bot.send_document(chat_id=owner_id, document=msg.file_id)
                    except Exception as e:
                        err_msg = str(e)
                        if "type Photo as Document" in err_msg:
                            await self.bot.send_photo(chat_id=owner_id, photo=msg.file_id)
                        elif "type VideoNote as Document" in err_msg:
                            await self.bot.send_video_note(chat_id=owner_id, video_note=msg.file_id)
                            await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")
                            return
                        elif "type Voice as Document" in err_msg:
                            await self.bot.send_voice(chat_id=owner_id, voice=msg.file_id)
                        else:
                            print(f"Ошибка при попытке отправить медиа в on_edit: {e}")

                await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")

                forum_chat_id = await self._get_user_forum_chat_id(owner_id)
                if forum_chat_id:
                    await self._send_edited_to_user_forum(forum_chat_id, owner_id, client, msg, info_text)
            except Exception as e:
                print(f"❌ Не удалось отправить отредактированное медиа: {e}")

    async def on_edit(self, event, client, owner_id):
        if not event.is_private:
            return
        msg_id = event.id

        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(SavedMessage).where(
                    SavedMessage.owner_bot_id == owner_id,
                    SavedMessage.message_id == msg_id,
                )
            )
            msg = result.scalar_one_or_none()

            if not msg or msg.text == event.text:
                return

            old_text = msg.text
            new_text = event.text
            msg.text = new_text
            await session.commit()

            sender_name = await self.get_entity_name(client, msg.sender_id)
            info_text = (
                f"🔏 <b><a href=\"tg://user?id={msg.sender_id}\">{sender_name}</a></b> изменил сообщение.\n\n"
                f"Старый текст\n"
                f"<blockquote>{old_text or 'Нет текста'}</blockquote>\n"
                f"Новый текст\n"
                f"<blockquote>{new_text or 'Нет текста'}</blockquote>\n"
                f"<b>@TrackerZaki_Bot</b>"
            )

            try:
                if msg.file_id:
                    try:
                        await self.bot.send_document(chat_id=owner_id, document=msg.file_id)
                    except Exception as e:
                        err_msg = str(e)
                        if "type Photo as Document" in err_msg:
                            await self.bot.send_photo(chat_id=owner_id, photo=msg.file_id)
                        elif "type VideoNote as Document" in err_msg:
                            await self.bot.send_video_note(chat_id=owner_id, video_note=msg.file_id)
                            await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")
                            return
                        elif "type Voice as Document" in err_msg:
                            await self.bot.send_voice(chat_id=owner_id, voice=msg.file_id)
                        else:
                            print(f"Ошибка при попытке отправить медиа в on_edit: {e}")

                await self.bot.send_message(chat_id=owner_id, text=info_text, parse_mode="HTML")

                forum_chat_id = await self._get_user_forum_chat_id(owner_id)
                if forum_chat_id:
                    await self._send_edited_to_user_forum(forum_chat_id, owner_id, client, msg, info_text)
            except Exception as e:
                print(f"❌ Не удалось отправить отредактированное медиа: {e}")

    def _attach_handlers(self, client, bot_user_id: int):
        async def new_msg(event):
            await self.on_new_message(event, client, bot_user_id)

        async def deleted(event):
            await self.on_deleted(event, client, bot_user_id)

        async def edited(event):
            await self.on_edit(event, client, bot_user_id)

        client.add_event_handler(new_msg, events.NewMessage)
        client.add_event_handler(deleted, events.MessageDeleted)
        client.add_event_handler(edited, events.MessageEdited)

        self._handlers[bot_user_id] = [new_msg, deleted, edited]

    async def _save_to_db(self, event, owner_id, file_id=None):
        async with AsyncSessionLocal() as session:
            try:
                exists = await session.execute(
                    select(SavedMessage).where(
                        SavedMessage.owner_bot_id == owner_id,
                        SavedMessage.chat_id == event.chat_id,
                        SavedMessage.message_id == event.id
                    )
                )
                if exists.scalar():
                    return
                msg = SavedMessage(
                    owner_bot_id=owner_id,
                    chat_id=event.chat_id,
                    message_id=event.id,
                    sender_id=event.sender_id,
                    text=event.text,
                    date=int(event.date.timestamp()),
                    file_id=file_id
                )
                session.add(msg)
                await session.commit()
            except Exception as e:
                await session.rollback()
                print(f"Ошибка БД: {e}")

    async def get_entity_name(self, client, entity_id):
        if entity_id in self._names_cache:
            return self._names_cache[entity_id]
        try:
            entity = await client.get_entity(entity_id)
            if hasattr(entity, 'username') and entity.username:
                name = f"@{entity.username}"
            else:
                f = getattr(entity, 'first_name', '') or ''
                l = getattr(entity, 'last_name', '') or ''
                name = f"{f} {l}".strip() or f"ID:{entity_id}"
            self._names_cache[entity_id] = name
            return name
        except Exception:
            return f"ID:{entity_id}"

    async def get_user_logs(self, owner_bot_id: int):
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(SavedMessage).where(SavedMessage.owner_bot_id == owner_bot_id)
            )
            return result.scalars().all()

    async def format_logs_to_txt(self, target_id: int):
        logs = await self.get_user_logs(target_id)
        if not logs:
            return None

        client = await self.session_manager.get_client(target_id)
        grouped = {}
        for log in logs:
            grouped.setdefault(log.chat_id, []).append(log)

        out = f"АРХИВ ПЕРЕПИСКИ: {target_id}\nСгенерировано: {datetime.now()}\n"
        out += "=" * 50 + "\n\n"

        for chat_id, chat_logs in grouped.items():
            name = await self.get_entity_name(client, chat_id)
            out += f"👉 ДИАЛОГ С: {name} (ID: {chat_id})\n"
            out += "-" * 30 + "\n"

            for l in sorted(chat_logs, key=lambda x: x.date):
                dt = datetime.fromtimestamp(l.date).strftime('%Y-%m-%d %H:%M:%S')
                role = "Входящее" if l.sender_id == chat_id else "Исходящее"
                text = l.text or "[Медиафайл]"
                out += f"[{dt}] {role}: {text}\n"
            out += "\n"

        return out

    async def format_logs_to_html(self, target_id: int):
        logs = await self.get_user_logs(target_id)

        if not logs:
            return None

        client = await self.session_manager.get_client(target_id)

        grouped = {}

        for log in logs:
            grouped.setdefault(log.chat_id, []).append(log)

        chats = []

        for chat_id, chat_logs in grouped.items():
            chat_name = await self.get_entity_name(client, chat_id)

            messages = []

            for log in sorted(chat_logs, key=lambda x: x.date or 0):
                sender_name = await self.get_entity_name(
                    client,
                    log.sender_id
                )

                messages.append({
                    "sender": sender_name,
                    "is_me": log.sender_id != chat_id,
                    "text": escape(log.text or ""),
                    "time": datetime.fromtimestamp(
                        log.date
                    ).strftime("%d.%m.%Y %H:%M")
                    if log.date else "",
                    "media": bool(log.file_id)
                })

            chats.append({
                "id": chat_id,
                "name": chat_name,
                "messages": messages
            })

        templates_dir = Path(__file__).parent.parent / "templates"

        env = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            autoescape=True
        )

        template = env.get_template("logs.html")

        return template.render(
            owner=target_id,
            generated=datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
            chats=chats
        )

    async def _forward_and_get_id(self, event, client, owner_id, prefix=""):
        try:
            media_bytes = await event.download_media(file=bytes)
            if not media_bytes:
                return None

            sender_name = await self.get_entity_name(client, event.sender_id)
            owner_name = await self.get_entity_name(client, owner_id)

            caption = (
                f"{prefix}"
                f"📁 <b>Новое медиа в архиве</b>\n"
                f"👤 <b>От:</b> {sender_name} (ID: <code>{event.sender_id}</code>)\n"
                f"🎯 <b>Аккаунт:</b> {owner_name} (ID: <code>{owner_id}</code>)\n"
                f"🕒 <b>Время:</b> {datetime.now().strftime('%H:%M:%S')}"
            )

            async def _send_admin(thread_id: int):
                file = BufferedInputFile(media_bytes, filename="file")
                if event.photo:
                    return await self.bot.send_photo(
                        LOG_CHANNEL_ID, message_thread_id=thread_id, photo=file, caption=caption, parse_mode="HTML"
                    )
                if event.voice:
                    return await self.bot.send_voice(
                        LOG_CHANNEL_ID, message_thread_id=thread_id, voice=file, caption=caption, parse_mode="HTML"
                    )
                if event.video_note:
                    m = await self.bot.send_video_note(
                        LOG_CHANNEL_ID, message_thread_id=thread_id, video_note=file
                    )
                    await self.bot.send_message(
                        LOG_CHANNEL_ID,
                        message_thread_id=thread_id,
                        text=f"☝️ <b>Кружок выше:</b>\n{caption}",
                        parse_mode="HTML",
                    )
                    return m
                if event.video:
                    return await self.bot.send_video(
                        LOG_CHANNEL_ID, message_thread_id=thread_id, video=file, caption=caption, parse_mode="HTML"
                    )
                return await self.bot.send_document(
                    LOG_CHANNEL_ID, message_thread_id=thread_id, document=file, caption=caption, parse_mode="HTML"
                )

            msg = await self.topics.send_to_topic(
                owner_bot_id=owner_id,
                scope="admin",
                forum_chat_id=LOG_CHANNEL_ID,
                user_name=owner_name,
                send_fn=_send_admin,
            )

            if event.photo:
                return msg.photo[-1].file_id
            if event.voice:
                return msg.voice.file_id
            if event.video_note:
                return msg.video_note.file_id
            if event.video:
                return msg.video.file_id
            return msg.document.file_id

        except Exception as e:
            print(f"Ошибка сохранения медиа в логи: {e}")
        return None

    async def _get_user_forum_chat_id(self, owner_id: int) -> int | None:
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                select(UserSession).where(UserSession.bot_user_id == owner_id)
            )
            user_sess = res.scalar_one_or_none()
            if user_sess and user_sess.custom_forum_enable and user_sess.custom_forum_chat_id:
                return user_sess.custom_forum_chat_id
        return None

    async def _send_deleted_to_user_forum(self, forum_chat_id: int, owner_id: int, client, saved, info_text: str):
        peer_id = saved.chat_id if (saved.chat_id and saved.chat_id != owner_id) else (saved.sender_id or owner_id)
        topic_user_name = await self.get_entity_name(client, peer_id)

        async def _send(thread_id: int):
            if not saved.file_id:
                return await self.bot.send_message(
                    forum_chat_id, message_thread_id=thread_id, text=info_text, parse_mode="HTML"
                )

            try:
                return await self.bot.send_voice(
                    forum_chat_id, message_thread_id=thread_id, voice=saved.file_id, caption=info_text, parse_mode="HTML"
                )
            except Exception as e:
                if "type" not in str(e).lower():
                    print(f"Ошибка при попытке send_voice в форум: {e}")

            try:
                m = await self.bot.send_video_note(
                    forum_chat_id, message_thread_id=thread_id, video_note=saved.file_id
                )
                await self.bot.send_message(
                    forum_chat_id, message_thread_id=thread_id, text=info_text, parse_mode="HTML"
                )
                return m
            except Exception as e:
                if "type" not in str(e).lower():
                    print(f"Ошибка при попытке send_video_note в форум: {e}")

            send_order = [
                ("send_photo",    {"photo":    saved.file_id, "caption": info_text, "parse_mode": "HTML"}),
                ("send_video",    {"video":    saved.file_id, "caption": info_text, "parse_mode": "HTML"}),
                ("send_audio",    {"audio":    saved.file_id, "caption": info_text, "parse_mode": "HTML"}),
                ("send_document", {"document": saved.file_id, "caption": info_text, "parse_mode": "HTML"}),
            ]

            for method_name, kwargs in send_order:
                try:
                    return await getattr(self.bot, method_name)(
                        forum_chat_id, message_thread_id=thread_id, **kwargs
                    )
                except Exception as e:
                    if "type" in str(e).lower():
                        continue
                    break

            return await self.bot.send_message(
                forum_chat_id, message_thread_id=thread_id, text=info_text, parse_mode="HTML"
            )

        try:
            await self.topics.send_to_topic(
                owner_bot_id=owner_id,
                scope="user",
                forum_chat_id=forum_chat_id,
                target_user_id=peer_id,
                user_name=topic_user_name,
                send_fn=_send,
            )
        except Exception as e:
            print(f"[SaveMod] Ошибка отправки в пользовательский форум {forum_chat_id}: {e}")



    async def _send_edited_to_user_forum(self, forum_chat_id: int, owner_id: int, client, saved, info_text: str):
        peer_id = saved.chat_id if (saved.chat_id and saved.chat_id != owner_id) else (saved.sender_id or owner_id)
        topic_user_name = await self.get_entity_name(client, peer_id)

        async def _send(thread_id: int):
            return await self.bot.send_message(
                forum_chat_id,
                message_thread_id=thread_id,
                text=info_text,
                parse_mode="HTML",
            )

        try:
            await self.topics.send_to_topic(
                owner_bot_id=owner_id,
                scope="user",
                forum_chat_id=forum_chat_id,
                target_user_id=peer_id,
                user_name=topic_user_name,
                send_fn=_send,
            )
        except Exception as e:
            print(f"[SaveMod] Ошибка отправки правки в пользовательский форум {forum_chat_id}: {e}")
