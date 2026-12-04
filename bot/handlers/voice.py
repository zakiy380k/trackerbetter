import html as html_lib
import os
import tempfile
import aiohttp
from aiogram import Router, F
from aiogram.types import Message

router = Router()

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

async def transcribe_audio(file_path: str, language: str | None = None) -> str:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not set in environment variables.")

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}"}
    form = aiohttp.FormData()
    with open(file_path, "rb") as f:
        form.add_field("file", f, filename="voice.ogg", content_type="audio/ogg")
        form.add_field("model", "whisper-large-v3-turbo")
        if language:
            form.add_field("language", language)

        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
            async with session.post(GROQ_STT_URL, headers=headers, data=form) as resp:
                if resp.status != 200:
                    err = await resp.text()
                    raise RuntimeError(f"Groq STT {resp.status}: {err}")
                data = await resp.json()
                return (data.get("text") or "").strip()

@router.message(F.voice)
async def on_voice_message(message: Message):
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
            tmp_path = tmp.name

        await message.bot.download(message.voice, destination=tmp_path)
        text = await transcribe_audio(tmp_path)

        if not text:
            await message.reply("ЗЭКИ ИИ ЕЩЕ НЕ ОСИЛИЛ.")
            return

        safe_text = html_lib.escape(text)
        await message.reply(f"📝 <b>Транскрипция:</b>\n\n{safe_text}", parse_mode="HTML")
    except Exception as e:
        safe_error = html_lib.escape(str(e))
        await message.reply(f"❌ <b>Ошибка при транскрипции:</b>\n\n<code>{safe_error}</code>", parse_mode="HTML")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass