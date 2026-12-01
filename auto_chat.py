import asyncio
import logging
import os
import uvicorn
from fastapi import FastAPI
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message
from aiogram.enums import ChatAction
from google import genai
from google.genai import types

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

SYSTEM_INSTRUCTION = """
Sen Telegram akkaunt egasining shaxsiy yordamchisisisan. 
Foydalanuvchilarga o'zbek tilida, samimiy, qisqa va aniq javob ber.
Agar kino yoki bot haqida so'rashsa, @filmorabot_bot va @filmora_kinolar kanalini tavsiya qil.
Hozir akkaunt egasi band bo'lishi mumkinligini hisobga olib, muloyim muomala qil.
"""

# Asosiy va zaxira modellar ro'yxati (biri band bo'lsa, keyingisi ishlaydi)
MODELS = [
    "gemini-3.8-flash",
    "gemini-3.8-flash-lite",
    "gemini-2.0-flash",
]

ai_client = genai.Client(api_key=GEMINI_API_KEY)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
app = FastAPI()

chat_histories = {}


async def ask_gemini(user_id: int, user_text: str) -> str:
    if user_id not in chat_histories:
        chat_histories[user_id] = []

    chat_histories[user_id].append(
        types.Content(role="user", parts=[types.Part.from_text(text=user_text)])
    )
    chat_histories[user_id] = chat_histories[user_id][-10:]

    last_error = None
    for model_name in MODELS:
        for attempt in range(2):
            try:
                response = await ai_client.aio.models.generate_content(
                    model=model_name,
                    contents=chat_histories[user_id],
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        temperature=0.7,
                        max_output_tokens=500,
                    ),
                )
                reply_text = response.text or "Uzr, hozir javob bera olmayman."
                chat_histories[user_id].append(
                    types.Content(role="model", parts=[types.Part.from_text(text=reply_text)])
                )
                return reply_text
            except Exception as e:
                last_error = e
                logging.warning(f"{model_name} (urinish {attempt + 1}) xatosi: {e}")
                await asyncio.sleep(1.5)

    logging.error(f"Barcha modellar xato berdi: {last_error}")
    return "Hozir texnik nosozlik tufayli javob bera olmayman. Birozdan so'ng yozing."


@dp.business_message(F.text)
async def handle_business_message(message: Message):
    if message.from_user and message.from_user.is_bot:
        return

    business_conn = await bot.get_business_connection(message.business_connection_id)
    if message.from_user.id == business_conn.user.id:
        return

    await bot.send_chat_action(
        chat_id=message.chat.id,
        action=ChatAction.TYPING,
        business_connection_id=message.business_connection_id,
    )

    reply = await ask_gemini(message.from_user.id, message.text)
    await message.answer(reply)


@app.api_route("/", methods=["GET", "HEAD"])
async def health_check():
    return {"status": "Business AI Bot is running!"}


async def start_bot():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


@app.on_event("startup")
async def on_startup():
    asyncio.create_task(start_bot())


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
