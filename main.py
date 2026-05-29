import logging
import asyncio
from dotenv import load_dotenv
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler, MessageHandler, filters, CallbackContext
import database as db
import remna_control as rm
import oplata as oplata

load_dotenv()

# НАСТРОЙКИ
remna_url = os.getenv("REMNA_URL")
remna_token = os.getenv("REMNA_TOKEN")
bot_token = os.getenv("BOT_TOKEN")

# Логирование
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# Глобал переменные
processed_callbacks: set = set()
user_states: dict = {}

def kb_main_menu():
    kb = [
        [InlineKeyboardButton("Подключиться", callback_data="menu:connect_user")],
        [InlineKeyboardButton("Пригласить друга", callback_data="menu:invite_friend")],
        [InlineKeyboardButton("Тех. Поддержка", callback_data="menu:tech_support")],
        [InlineKeyboardButton("Информация", callback_data="menu:help")],
    ]
    return InlineKeyboardMarkup(kb)

def kb_active_user():
    kb = [
        [InlineKeyboardButton("Продлить подписку", callback_data="connect_user:renew_sub")],
        [InlineKeyboardButton("Купить трафик", callback_data="connect_user:buy_traffic")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(kb)

def kb_buy_sub():
    kb = [
        [InlineKeyboardButton("3 дня - 20₽ !", callback_data="1")],
        [InlineKeyboardButton("1 нед. - 50₽", callback_data="3"), InlineKeyboardButton("2 нед. - 100₽", callback_data="2")],
        [InlineKeyboardButton("1 мес. - 200₽", callback_data="3"), InlineKeyboardButton("3 мес. - 500₽", callback_data="2")],
        [InlineKeyboardButton("6 мес. - 1200₽", callback_data="4"), InlineKeyboardButton("1 год - 2200₽", callback_data="5")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ]

    return InlineKeyboardMarkup(kb)

def kb_buy_traffic():
    kb = [
        [InlineKeyboardButton("+10 ГБ - 15₽", callback_data="1")],
        [InlineKeyboardButton("+20 ГБ - 30₽", callback_data="1")],
        [InlineKeyboardButton("+50 ГБ - 70₽", callback_data="1")],
        [InlineKeyboardButton("+100 ГБ - 150₽", callback_data="3"), InlineKeyboardButton("+200 ГБ - 300₽", callback_data="2")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(kb)

async def button_handler(update: Update, context: CallbackContext, chat_id: int):
        query = update.callback_query
        await query.answer()

        if query.id in processed_callbacks:
            return
        processed_callbacks.add(query.id)

        data = query.data
        str_id = str(chat_id)
        state = user_states[str_id]

        if data == 'menu:main':
            await query.edit_message_text("Главное меню:", reply_markup=kb_main_menu())

async def cmd_start(update: Update, context: CallbackContext):
    sdk = RemnawaveSDK(base_url=remna_url, token=remna_token)
    response = await sdk.users.get_all_users()
    await update.message.reply_text("Здрасьте!", reply_markup=kb_buy_traffic())
    #for user in response.users:
    #    await update.message.reply_text(f"Юзер: {user.username}, UUID: {user.uuid}")

def main():
    app = Application.builder().token(bot_token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    logger.info("Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()