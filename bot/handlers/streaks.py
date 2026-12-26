from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)

from config import SOCIAL_MINIAPP_URL
from core.log_security import is_main_bot

router = Router()


@router.message(Command("streaks"), F.chat.type == "private")
async def open_streaks(message: Message):

    if not is_main_bot(message.bot):
        return

    if not SOCIAL_MINIAPP_URL:
        await message.answer(
            "Огоньки пока недоступны."
        )
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔥 Открыть огоньки",
                    web_app=WebAppInfo(
                        url=SOCIAL_MINIAPP_URL
                    ),
                )
            ]
        ]
    )

    await message.answer(
        "🔥 Твои огоньки\n\n"
        "Следи за сериями и статистикой общения с друзьями.",
        reply_markup=keyboard,
    )