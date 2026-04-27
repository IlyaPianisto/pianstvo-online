import logging
import asyncio
from remnawave import RemnawaveSDK
from dotenv import load_dotenv
import os
from remnawave.models import UserResponseDto
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler, MessageHandler, filters, CallbackContext

load_dotenv()

# НАСТРОЙКИ
remna_url = os.getenv("REMNA_URL")
remna_token = os.getenv("REMNA_TOKEN")
bot_token = os.getenv("BOT_TOKEN")

# Логирование
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

def kb_main_menu():
    kb = [
        [InlineKeyboardButton("Подключиться", callback_data="menu:connect_user")],
        [InlineKeyboardButton("Пригласить друга", callback_data="menu:invite_friend")],
        [InlineKeyboardButton("Тех. Поддержка", callback_data="menu:tech_support")],
        [InlineKeyboardButton("Информация", callback_data="menu:help")],
    ]
    return InlineKeyboardMarkup(kb)

def kb_connect_user():
    kb = [
        [InlineKeyboardButton("Продлить подписку", callback_data="connect_user:renew_sub")],
        [InlineKeyboardButton("Купить трафик", callback_data="connect_user:buy_traffic")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(kb)

def kb_buy_sub():
    kb = [
        [InlineKeyboardButton("")]
    ]

async def cmd_start(update: Update, context: CallbackContext):
    sdk = RemnawaveSDK(base_url=remna_url, token=remna_token)
    response = await sdk.users.get_all_users()

    for user in response.users:
        await update.message.reply_text(f"Юзер: {user.username}, UUID: {user.uuid}")

def main():
    app = Application.builder().token(bot_token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    logger.info("Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()