import logging
import os
import datetime
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.ext import (
    Application, CommandHandler, ContextTypes,
    CallbackQueryHandler, MessageHandler, filters
)

import database as db
import remna_control as rm
import admin

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "admin")

# Переменные для file_id картинок из .env
IMG_MAIN_MENU = os.getenv("IMG_MAIN_MENU")
IMG_VIBOR_MENU = os.getenv("IMG_VIBOR_MENU")
IMG_REFERAL_MENU = os.getenv("IMG_REFERAL_MENU")
IMG_SUPPORT_MENU = os.getenv("IMG_SUPPORT_MENU")
IMG_INFO_MENU = os.getenv("IMG_INFO_MENU")

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

db.init_db()

def kb_main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Подключиться", callback_data="menu:connect_user")],
        [InlineKeyboardButton("Пригласить друга", callback_data="menu:invite_friend")],
        [InlineKeyboardButton("Тех. Поддержка", callback_data="menu:tech_support")],
        [InlineKeyboardButton("Информация", callback_data="menu:help")],
    ])


def kb_choose_squad():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("С обходом белых списков", callback_data="squad:with_wl")],
        [InlineKeyboardButton("Без обхода", callback_data="squad:without_wl")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ])


def kb_buy_sub(squad: str):
    c3 = db.get_or_update_cost(squad, 'three_day_cost')
    c1m = db.get_or_update_cost(squad, 'one_month_cost')
    c3m = db.get_or_update_cost(squad, 'three_month_cost')
    c6m = db.get_or_update_cost(squad, 'six_month_cost')
    c1y = db.get_or_update_cost(squad, 'one_year_cost')

    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"3 дня - {c3}₽", callback_data=f"buy:{squad}:three_day:{c3}")],
        [InlineKeyboardButton(f"1 мес. - {c1m}₽", callback_data=f"buy:{squad}:one_month:{c1m}"),
         InlineKeyboardButton(f"3 мес. - {c3m}₽", callback_data=f"buy:{squad}:three_month:{c3m}")],
        [InlineKeyboardButton(f"6 мес. - {c6m}₽", callback_data=f"buy:{squad}:six_month:{c6m}"),
         InlineKeyboardButton(f"1 год - {c1y}₽", callback_data=f"buy:{squad}:one_year:{c1y}")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")],
    ])


def kb_active_user():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Продлить подписку", callback_data="menu:renew_sub")],
        [InlineKeyboardButton("Купить трафик", callback_data="menu:buy_traffic")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ])

def kb_buy_traffic():
    one_gb_cost = db.get_or_update_admin_settings('one_gigabyte_cost')
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"+10 ГБ - {one_gb_cost*10}", callback_data=f"buy:gb:10")],
        [InlineKeyboardButton(f"+20 ГБ - {one_gb_cost * 20}", callback_data=f"buy:gb:20")],
        [InlineKeyboardButton(f"+50 ГБ - {one_gb_cost * 50}", callback_data=f"buy:gb:50")],
        [InlineKeyboardButton(f"+100 ГБ - {one_gb_cost * 100}", callback_data=f"buy:gb:100")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")],
    ])


async def render_screen(update_or_query, context: ContextTypes.DEFAULT_TYPE, text: str, reply_markup=None, photo_id: str = None):
    if hasattr(update_or_query, "message") and update_or_query.message and not hasattr(update_or_query, "data"):
        msg = update_or_query.message
        if photo_id:
            await msg.reply_photo(photo=photo_id, caption=text, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await msg.reply_text(text, reply_markup=reply_markup, parse_mode="HTML")
        return

    query = update_or_query
    msg = query.message

    if photo_id:
        if msg.photo:
            await query.edit_message_media(
                media=InputMediaPhoto(media=photo_id, caption=text, parse_mode="HTML"),
                reply_markup=reply_markup
            )
        else:
            await msg.delete()
            await context.bot.send_photo(
                chat_id=query.from_user.id,
                photo=photo_id,
                caption=text,
                reply_markup=reply_markup,
                parse_mode="HTML"
            )
    else:
        if msg.photo:
            await msg.delete()
            await context.bot.send_message(
                chat_id=query.from_user.id,
                text=text,
                reply_markup=reply_markup,
                parse_mode="HTML"
            )
        else:
            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode="HTML")




async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.get_or_create_user(str(user.id), user.username or "unknown")

    args = context.args
    if args and args[0].startswith("ref_"):
        referrer_id = args[0].split("_")[1]
        context.user_data['referrer_id'] = referrer_id
        await update.message.reply_text("<b>Ты пришёл по приглашению!</b> Бонус будет начислен после первой покупки!")

    await render_screen(update, context, "Главное меню:", kb_main_menu(), photo_id=IMG_MAIN_MENU)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id

    try:
        await query.answer()
    except Exception:
        pass

    if data == "menu:main":
        await render_screen(query, context, "Главное меню:", kb_main_menu(), photo_id=IMG_MAIN_MENU)

    elif data == "menu:help":
        text = "<b>Информация о сервисе</b>\n\nЭтот VPN обеспечивает высокую скорость и обход любых блокировок.\nПри использовании ознакомься с правилами!"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("ПРАВИЛА", url="https://telegra.ph/")],
            [InlineKeyboardButton("Условия использования", url="https://telegra.ph/")],
            [InlineKeyboardButton("Политика конфиденциальности", url="https://telegra.ph/")],
            [InlineKeyboardButton("<- Назад", callback_data="menu:main")]
        ])
        await render_screen(query, context, text, kb, photo_id=IMG_INFO_MENU)

    elif data == "menu:invite_friend":
        ref_link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        text = (
            "🎁 <b>Реферальная программа</b>\n\n"
            "Отправь другу свою ссылку:\n"
            f"`{ref_link}`\n\n"
            "Когда друг оплатит подписку, ты получишь <b>1 неделю бесплатно!</b>"
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Назад", callback_data="menu:main")]])
        await render_screen(query, context, text, kb, photo_id=IMG_REFERAL_MENU)

    elif data == "menu:tech_support":
        text = (
            "<b>Техническая поддержка</b>\n\n"
            "Если у вас возникли вопросы по настройке, оплате или что-то работает не так — напишите нам!\n\n"
            "Мы ответим в ближайшее время."
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Написать в поддержку", url=f"https://t.me/{SUPPORT_USERNAME}")],
            [InlineKeyboardButton("<- Назад", callback_data="menu:main")]
        ])
        await render_screen(query, context, text, kb, photo_id=IMG_SUPPORT_MENU)

    elif data == "menu:connect_user":
        remna_user = await rm.get_user(user_id)
        if not remna_user or remna_user.status != "ACTIVE":
            await render_screen(query, context, "<b>У тебя нет активной подписки.</b> Выбери тип подписки:", kb_choose_squad(), photo_id=IMG_VIBOR_MENU)
        else:
            exp = remna_user.expire_at
            now = datetime.datetime.now(datetime.timezone.utc)
            delta = exp - now
            days = max(0, delta.days)

            if days == 0 and delta.total_seconds() < 0:
                hours, minutes = 0, 0
            else:
                hours, remainder = divmod(delta.seconds, 3600)
                minutes, _ = divmod(remainder, 60)

            used_bytes = getattr(remna_user, 'used_traffic_bytes', 0)
            traffic_used = used_bytes / rm.one_gb
            traffic_limit = remna_user.traffic_limit_bytes / rm.one_gb

            text = (
                f"<b>ТВОЯ ПОДПИСКА</b>\n"
                f"Осталось: {days} д. {hours} ч. {minutes} мин.\n"
                f"Трафик на белые списки: {traffic_used:.1f} / {traffic_limit:.1f} ГБ\n\n"
                f"<b>Ссылка на подключение:</b>\n`{remna_user.subscription_url}`\n"
            )
            await render_screen(query, context, text, kb_active_user())

    elif data == "menu:renew_sub":
        await render_screen(query, context, "Выберите тип сервера для продления:", kb_choose_squad(), photo_id=IMG_VIBOR_MENU)

    elif data == "menu:buy_traffic":
        await render_screen(query, context, "Приобрести доп. трафик:", kb_buy_traffic(), photo_id=IMG_VIBOR_MENU)

    elif data.startswith("squad:"):
        squad = data.split(":")[1]
        await render_screen(query, context, "Выберите период подписки:", kb_buy_sub(squad), photo_id=IMG_VIBOR_MENU)

    elif data.startswith("admin:"):
        await admin.admin_callbacks(update, context)


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("admin", admin.admin_panel))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, admin.handle_admin_photo))
    app.add_handler(admin.get_admin_conv_handler())
    app.add_handler(CallbackQueryHandler(button_handler))

    logger.info("Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()