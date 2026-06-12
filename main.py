import logging
import asyncio
from dotenv import load_dotenv
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler, MessageHandler, filters, CallbackContext
import database as db
import remna_control as rm
import oplata as oplata
import support as sup

load_dotenv()

# НАСТРОЙКИ
BOT_TOKEN = os.getenv("BOT_TOKEN")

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

def kb_active_user(chat_id: int):
    kb = [
        [InlineKeyboardButton("Продлить подписку", callback_data=f"connect_user:renew_sub:{chat_id}")],
        [InlineKeyboardButton("Купить трафик", callback_data=f"connect_user:buy_traffic:{chat_id}")],
        [InlineKeyboardButton("Сгенерировать новую ссылку подключения", callback_data=f"connect_user:reset_sub_link:{chat_id}")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(kb)

def kb_buy_sub(chat_id: int):
    kb = [
        [InlineKeyboardButton("3 дня - 20₽ !", callback_data=f"buy_sub:three_day:{chat_id}")],
        [InlineKeyboardButton("1 мес. - 200₽", callback_data=f"buy_sub:one_month:{chat_id}"), InlineKeyboardButton("3 мес. - 500₽", callback_data=f"buy_sub:three_month:{chat_id}")],
        [InlineKeyboardButton("6 мес. - 1200₽", callback_data=f"buy_sub:six_month:{chat_id}"), InlineKeyboardButton("1 год - 2200₽", callback_data=f"buy_sub:one_year:{chat_id}")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ]

    return InlineKeyboardMarkup(kb)

def kb_renew_sub(chat_id: int):
    kb = [
        [InlineKeyboardButton("1 мес. - 200₽", callback_data=f"renew_sub:one_month:{chat_id}"), InlineKeyboardButton("3 мес. - 500₽", callback_data=f"renew_sub:three_month:{chat_id}")],
        [InlineKeyboardButton("6 мес. - 1200₽", callback_data=f"renew_sub:six_month:{chat_id}"), InlineKeyboardButton("1 год - 2200₽", callback_data=f"renew_sub:one_year:{chat_id}")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")],
    ]

    return InlineKeyboardMarkup(kb)

def kb_buy_traffic(chat_id: int):
    kb = [
        [InlineKeyboardButton("+10 ГБ - 15₽", callback_data=f"buy_traffic:10:{chat_id}"),],
        [InlineKeyboardButton("+20 ГБ - 30₽", callback_data=f"buy_traffic:20:{chat_id}")],
        [InlineKeyboardButton("+50 ГБ - 70₽", callback_data=f"buy_traffic:50:{chat_id}")],
        [InlineKeyboardButton("+100 ГБ - 150₽", callback_data=f"buy_traffic:100:{chat_id}"), InlineKeyboardButton("+200 ГБ - 300₽", callback_data=f"buy_traffic:200:{chat_id}")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")],
    ]
    return InlineKeyboardMarkup(kb)

def kb_info():
    kb = [
        []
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
    await update.message.reply_text("Здрасьте!", reply_markup=kb_active_user(update.effective_user.id))

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    logger.info("Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()