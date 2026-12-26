from aiogram.types import Message
from aiogram.enums import ChatType

from core.activity.events import MessageActivityEvent
from core.activity.service import ALLOWED_CONTENT_TYPES


def build_activity_event(
    message: Message,
    owner_id: int,
) -> MessageActivityEvent | None:

    if not message.business_connection_id:
        return None

    if message.chat.type != ChatType.PRIVATE:
        return None

    if message.from_user is None:
        return None

    if message.from_user.is_bot:
        return None

    if message.sender_business_bot:
        return None

    if message.via_bot:
        return None

    if message.sender_chat:
        return None

    peer_id = message.chat.id
    sender_id = message.from_user.id

    if peer_id == owner_id:
        return None

    if sender_id not in (owner_id, peer_id):
        return None

    content_type = message.content_type

    if content_type not in ALLOWED_CONTENT_TYPES:
        return None

    if message.text:
        command = message.text.strip().split()

        if command:
            if command[0].split("@")[0].lower() == "/streak":
                return None

    return MessageActivityEvent(
        owner_id=owner_id,
        peer_id=peer_id,
        chat_id=message.chat.id,
        message_id=message.message_id,
        sender_id=sender_id,
        message_date=message.date,
        content_type=str(content_type),
        voice_duration=(
            message.voice.duration
            if message.voice
            else 0
        ),
    )