import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters
)
import database as db
import remna_control as rm

logger = logging.getLogger(__name__)

WAIT_PRICE_INPUT = 1
WAIT_USER_ID_INPUT = 2
WAIT_BROADCAST_TEXT = 3


def is_admin(user_id: int) -> bool:
    """Проверка права админа"""
    admin_id = db.get_admin_id()
    return str(user_id) == str(admin_id)


async def handle_admin_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """При отправке админом картинки бот возвращает её file_id"""
    if not is_admin(update.effective_user.id):
        return

    # Берем самое высокое качество картинки
    photo = update.message.photo[-1]
    file_id = photo.file_id

    text = (
        "🖼 <b>Код картинки (file_id):</b>\n\n"
        f"<code>{file_id}</code>\n\n"
        "Нажмите на код выше, чтобы скопировать его и вставить в .env!"
    )
    await update.message.reply_text(text, parse_mode="HTML")


def kb_admin_main():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Статистика", callback_data="admin:stats")],
        [InlineKeyboardButton("💰 Редактор цен", callback_data="admin:prices"),
         InlineKeyboardButton("👤 Поиск юзера", callback_data="admin:user_search")],
        [InlineKeyboardButton("📢 Массовая рассылка", callback_data="admin:broadcast")],
        [InlineKeyboardButton("❌ Закрыть админку", callback_data="admin:close")]
    ])


def kb_back_to_admin():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("<- В админку", callback_data="admin:main")]
    ])


def kb_prices_squads():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛡️ С обходом (with_wl)", callback_data="admin:prices_squad:with_wl")],
        [InlineKeyboardButton("⚡ Без обхода (without_wl)", callback_data="admin:prices_squad:without_wl")],
        [InlineKeyboardButton("<- Назад", callback_data="admin:main")]
    ])


def kb_prices_list(squad: str):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("3 дня", callback_data=f"admin:edit_price:{squad}:three_day_cost"),
         InlineKeyboardButton("1 месяц", callback_data=f"admin:edit_price:{squad}:one_month_cost")],
        [InlineKeyboardButton("3 месяца", callback_data=f"admin:edit_price:{squad}:three_month_cost"),
         InlineKeyboardButton("6 месяцев", callback_data=f"admin:edit_price:{squad}:six_month_cost")],
        [InlineKeyboardButton("1 год", callback_data=f"admin:edit_price:{squad}:one_year_cost")],
        [InlineKeyboardButton("<- Назад", callback_data="admin:prices")]
    ])


def kb_user_actions(target_id: int):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ 3 дня", callback_data=f"admin:give:{target_id}:three_day"),
         InlineKeyboardButton("➕ 1 мес", callback_data=f"admin:give:{target_id}:one_month"),
         InlineKeyboardButton("➕ 3 мес", callback_data=f"admin:give:{target_id}:three_month")],
        [InlineKeyboardButton("🟢 Включить (ACTIVE)", callback_data=f"admin:status:{target_id}:ACTIVE"),
         InlineKeyboardButton("⛔ Отключить (DISABLED)", callback_data=f"admin:status:{target_id}:DISABLED")],
        [InlineKeyboardButton("<- Назад в админку", callback_data="admin:main")]
    ])


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    text = "👑 **Панель Администратора**\n\nВыберите нужный раздел:"
    if update.message:
        await update.message.reply_text(text, reply_markup=kb_admin_main(), parse_mode="Markdown")
    elif update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=kb_admin_main(), parse_mode="Markdown")


async def admin_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id

    if not is_admin(user_id):
        await query.answer("У вас нет прав админа!", show_alert=True)
        return

    try:
        await query.answer()
    except Exception:
        pass

    if data == "admin:main":
        await query.edit_message_text("👑 **Панель Администратора**\n\nВыберите нужный раздел:",
                                      reply_markup=kb_admin_main(), parse_mode="Markdown")

    elif data == "admin:close":
        await query.edit_message_text("Панель администратора закрыта.")

    elif data == "admin:stats":
        stats = db.get_stats()
        text = (
            "📊 **Статистика сервиса**\n\n"
            f"👤 Всего пользователей: `{stats['total_users']}`\n"
            f"💰 Всего заработано: `{stats['total_money']} ₽`\n"
        )
        await query.edit_message_text(text, reply_markup=kb_back_to_admin(), parse_mode="Markdown")

    elif data == "admin:prices":
        await query.edit_message_text("⚙️ **Редактор цен**\n\nВыберите тип сервера:", reply_markup=kb_prices_squads())

    elif data.startswith("admin:prices_squad:"):
        squad = data.split(":")[2]
        c3 = db.get_or_update_cost(squad, 'three_day_cost')
        c1m = db.get_or_update_cost(squad, 'one_month_cost')
        c3m = db.get_or_update_cost(squad, 'three_month_cost')
        c6m = db.get_or_update_cost(squad, 'six_month_cost')
        c1y = db.get_or_update_cost(squad, 'one_year_cost')

        text = (
            f"⚙️ **Текущие цены для `{squad}`:**\n\n"
            f"• 3 дня: `{c3} ₽`\n"
            f"• 1 месяц: `{c1m} ₽`\n"
            f"• 3 месяца: `{c3m} ₽`\n"
            f"• 6 месяцев: `{c6m} ₽`\n"
            f"• 1 год: `{c1y} ₽`\n\n"
            "Выберите период для изменения цены:"
        )
        await query.edit_message_text(text, reply_markup=kb_prices_list(squad), parse_mode="Markdown")

    elif data.startswith("admin:give:"):
        _, _, target_id, period = data.split(":")
        target_id = int(target_id)

        remna_user = await rm.get_user(target_id)
        if not remna_user:
            username = f"user_{target_id}"
            res = await rm.create_user(username, target_id, "Выдано админом", period, "users_with_wl")
            if res:
                db.save_remna_info(str(target_id), str(res.uuid), res.username)
                success = True
            else:
                success = False
        else:
            success = await rm.extend_user_sub(target_id, period)

        if success:
            await query.answer("✅ Подписка успешно выдана!", show_alert=True)
            try:
                await context.bot.send_message(chat_id=target_id,
                                               text=f"🎉 Администратор начислил вам подписку на период: {period}!")
            except Exception:
                pass
        else:
            await query.answer("❌ Ошибка при выдаче через Remnawave!", show_alert=True)

    elif data.startswith("admin:status:"):
        _, _, target_id, new_status = data.split(":")
        target_id = int(target_id)
        success = await rm.set_user_status(target_id, new_status)
        if success:
            await query.answer(f"✅ Статус изменен на {new_status}!", show_alert=True)
        else:
            await query.answer("❌ Ошибка при изменении статуса!", show_alert=True)


async def prompt_edit_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    _, _, squad, field = query.data.split(":")
    context.user_data['edit_price_squad'] = squad
    context.user_data['edit_price_field'] = field

    await query.edit_message_text(
        f"✏️ Введите новую цену в рублях для **{field}** ({squad}):\n\nОтправьте число сообщением:",
        parse_mode="Markdown"
    )
    return WAIT_PRICE_INPUT


async def process_price_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text("❌ Ошибка: Введите только целое число. Попробуйте еще раз:")
        return WAIT_PRICE_INPUT

    new_price = int(text)
    squad = context.user_data.get('edit_price_squad')
    field = context.user_data.get('edit_price_field')

    db.get_or_update_cost(squad, field, new_price)

    await update.message.reply_text(
        f"✅ Цена успешно изменена на `{new_price} ₽`!",
        reply_markup=kb_back_to_admin(),
        parse_mode="Markdown"
    )
    return ConversationHandler.END


async def prompt_user_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🔍 Введите **Telegram ID** пользователя для поиска:")
    return WAIT_USER_ID_INPUT


async def process_user_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text("❌ Некорректный Telegram ID. Введите число:")
        return WAIT_USER_ID_INPUT

    target_id = int(text)
    user_db = db.get_user_info(str(target_id))
    remna_user = await rm.get_user(target_id)

    info_text = f"👤 **Пользователь ID:** `{target_id}`\n\n"
    if user_db:
        info_text += f"• Юзернейм: @{user_db['username']}\n"
        info_text += f"• Потрачено денег: `{user_db['money_lost']} ₽`\n"
        info_text += f"• Регистрация: `{user_db['date_registry']}`\n\n"
    else:
        info_text += "⚠️ В локальной БД не найден.\n\n"

    if remna_user:
        info_text += f"🌐 **Данные из Remnawave:**\n"
        info_text += f"• Статус: `{remna_user.status}`\n"
        info_text += f"• Истекает: `{remna_user.expire_at}`\n"
    else:
        info_text += "🌐 В панеле Remnawave **не зарегистрирован**.\n"

    await update.message.reply_text(info_text, reply_markup=kb_user_actions(target_id), parse_mode="Markdown")
    return ConversationHandler.END


async def prompt_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📢 **Массовая рассылка**\n\nПришлите текст или фото с описанием для рассылки всем пользователям:")
    return WAIT_BROADCAST_TEXT


async def process_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    broadcast_msg = update.message
    all_users = db.get_all_users()

    success_count = 0
    fail_count = 0

    status_msg = await update.message.reply_text(f"⏳ Рассылка запущена... (0/{len(all_users)})")

    for user in all_users:
        chat_id = user['chat_id']
        try:
            await broadcast_msg.copy(chat_id=chat_id)
            success_count += 1
        except Exception:
            fail_count += 1

    await status_msg.edit_text(
        f"✅ **Рассылка завершена!**\n\n"
        f"• Доставлено: `{success_count}`\n"
        f"• Не доставлено (заблокировали): `{fail_count}`",
        reply_markup=kb_back_to_admin(),
        parse_mode="Markdown"
    )
    return ConversationHandler.END


async def cancel_admin_conv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Действие отменено.", reply_markup=kb_back_to_admin())
    return ConversationHandler.END


def get_admin_conv_handler():
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(prompt_edit_price, pattern="^admin:edit_price:"),
            CallbackQueryHandler(prompt_user_search, pattern="^admin:user_search$"),
            CallbackQueryHandler(prompt_broadcast, pattern="^admin:broadcast$")
        ],
        states={
            WAIT_PRICE_INPUT: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_price_input)],
            WAIT_USER_ID_INPUT: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_user_search)],
            WAIT_BROADCAST_TEXT: [MessageHandler(filters.ALL & ~filters.COMMAND, process_broadcast)]
        },
        fallbacks=[CommandHandler("cancel", cancel_admin_conv)]
    )