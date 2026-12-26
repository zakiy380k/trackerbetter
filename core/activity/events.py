from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class MessageActivityEvent:
    owner_id: int
    peer_id: int

    chat_id: int
    message_id: int
    sender_id: int

    message_date: datetime

    content_type: str
    voice_duration: int = 0

    @property
    def is_outgoing(self) -> bool:
        return self.sender_id == self.owner_id