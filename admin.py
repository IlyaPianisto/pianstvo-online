import logging
import asyncio
from warnings import filterwarnings
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters
)
from telegram.warnings import PTBUserWarning
import database as db
import remna_control as rm

logger = logging.getLogger(__name__)

# This ConversationHandler intentionally mixes CallbackQueryHandler entry
# points with plain MessageHandler states, which makes per_message=True
# impossible (it only works when *every* handler in the conversation is a
# CallbackQueryHandler). PTB warns about this on every startup even though
# it's the officially documented way to do it - see
# https://github.com/python-telegram-bot/python-telegram-bot/wiki/Frequently-Asked-Questions#what-do-the-per_-settings-in-conversationhandler-do
filterwarnings(action="ignore", message=r".*CallbackQueryHandler", category=PTBUserWarning)

WAIT_PRICE_INPUT = 1
WAIT_USER_ID_INPUT = 2
WAIT_BROADCAST_TEXT = 3

PERIOD_NAMES = {
    'three_day_cost': '3 дня',
    'one_month_cost': '1 месяц',
    'three_month_cost': '3 месяца',
    'six_month_cost': '6 месяцев',
    'one_year_cost': '1 год',
    'one_gigabyte_cost': '1 ГБ трафика',
    'trial_stars_price': 'Цена пробного периода (Stars)',
    'rub_per_star': 'Курс: рублей за 1 Star',
}


def is_admin(user_id: int) -> bool:
    admin_id = db.get_admin_id()
    return str(user_id) == str(admin_id)


async def handle_admin_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    photo = update.message.photo[-1]
    file_id = photo.file_id

    text = (
        "<b>Код картинки (file_id):</b>\n\n"
        f"<code>{file_id}</code>\n\n"
    )
    await update.message.reply_text(text, parse_mode="HTML")


def kb_admin_main():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Статистика", callback_data="admin:stats")],
        [InlineKeyboardButton("💰 Редактор цен", callback_data="admin:prices"),
         InlineKeyboardButton("🔍 Поиск юзера", callback_data="admin:user_search")],
        [InlineKeyboardButton("📢 Массовая рассылка", callback_data="admin:broadcast")],
        [InlineKeyboardButton("❌ Закрыть админку", callback_data="admin:close")]
    ])


def kb_back_to_admin():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("<- В админку", callback_data="admin:main")]
    ])


def kb_prices_squads():
    gb_price = db.get_or_update_admin_settings('one_gigabyte_cost') or 1.5
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟢 С обходом белых списков", callback_data="admin:prices_squad:with_wl")],
        [InlineKeyboardButton("🔵 Без обхода (безлимит трафика)", callback_data="admin:prices_squad:without_wl")],
        [InlineKeyboardButton(f"⚡ 1 ГБ трафика ({gb_price} ₽)", callback_data="admin:edit_price:traffic:one_gigabyte_cost")],
        [InlineKeyboardButton("⭐ Настройки Stars / пробного периода", callback_data="admin:prices_stars")],
        [InlineKeyboardButton("<- Назад", callback_data="admin:main")]
    ])


def kb_prices_list(squad: str):
    # 3-дневный период больше не продаётся за рубли - это разовый пробный
    # период, доступный только за Telegram Stars (см. раздел "Stars" выше).
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("1 месяц", callback_data=f"admin:edit_price:{squad}:one_month_cost"),
         InlineKeyboardButton("3 месяца", callback_data=f"admin:edit_price:{squad}:three_month_cost")],
        [InlineKeyboardButton("6 месяцев", callback_data=f"admin:edit_price:{squad}:six_month_cost"),
         InlineKeyboardButton("1 год", callback_data=f"admin:edit_price:{squad}:one_year_cost")],
        [InlineKeyboardButton("<- Назад", callback_data="admin:prices")]
    ])


def kb_stars_settings():
    trial_price = db.get_or_update_admin_settings('trial_stars_price') or 1
    rate = db.get_or_update_admin_settings('rub_per_star') or 2.0
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🎁 Цена пробного периода: {trial_price} ⭐", callback_data="admin:edit_price:stars:trial_stars_price")],
        [InlineKeyboardButton(f"💱 Курс: {rate} ₽ за 1 Star", callback_data="admin:edit_price:stars:rub_per_star")],
        [InlineKeyboardButton("<- Назад", callback_data="admin:prices")]
    ])


def kb_user_actions(target_id: str, squad_key: str = "with_wl"):
    other_squad = "without_wl" if squad_key == "with_wl" else "with_wl"
    other_squad_title = "🔵 Без обхода" if other_squad == "without_wl" else "🟢 С обходом"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("+3 дня", callback_data=f"admin:give:{target_id}:{squad_key}:three_day"),
         InlineKeyboardButton("+1 мес", callback_data=f"admin:give:{target_id}:{squad_key}:one_month"),
         InlineKeyboardButton("+3 мес", callback_data=f"admin:give:{target_id}:{squad_key}:three_month")],
        [InlineKeyboardButton(f"🔁 Сменить сквад на «{other_squad_title}»", callback_data=f"admin:setsquad:{target_id}:{other_squad}")],
        [InlineKeyboardButton("Включить", callback_data=f"admin:status:{target_id}:ACTIVE"),
         InlineKeyboardButton("Отключить", callback_data=f"admin:status:{target_id}:DISABLED")],
        [InlineKeyboardButton("<- Назад в админку", callback_data="admin:main")]
    ])


async def _build_user_card(target_id: str) -> tuple[str, InlineKeyboardMarkup]:
    """Renders the admin's "user card" - looked up fresh every time (search,
    and again after give/status/setsquad) so the card never shows stale data."""
    user_db = db.find_user(target_id)
    chat_id = user_db['chat_id'] if user_db else target_id
    remna_user = await rm.get_user(chat_id)

    squad_key = None
    if remna_user:
        squad_key = rm.get_user_squad_key(remna_user)
        if squad_key:
            db.set_user_squad(str(chat_id), squad_key)
    if not squad_key:
        squad_key = (user_db or {}).get('squad') or 'with_wl'

    squad_title = "🟢 С обходом белых списков" if squad_key == "with_wl" else "🔵 Без обхода (безлимит)"

    info_text = f"👤 <b>Карточка пользователя:</b> <code>{target_id}</code>\n\n"
    if user_db:
        info_text += (
            f"• <b>Telegram ID:</b> <code>{user_db['chat_id']}</code>\n"
            f"• <b>Юзернейм:</b> @{user_db['username']}\n"
            f"• <b>Потрачено денег:</b> <code>{user_db['money_lost']} ₽</code>\n"
            f"• <b>Дата регистрации:</b> <code>{user_db['date_registry'][:10]}</code>\n\n"
        )
    else:
        info_text += "❌ В локальной базе данных юзер не найден.\n\n"

    if remna_user:
        info_text += (
            f"⚡ <b>Данные из Remnawave:</b>\n"
            f"• <b>Статус:</b> <code>{remna_user.status}</code>\n"
            f"• <b>Сквад:</b> {squad_title}\n"
            f"• <b>Истекает:</b> <code>{remna_user.expire_at}</code>\n"
        )
    else:
        info_text += f"❌ В панели Remnawave не зарегистрирован.\nСквад для новой подписки: {squad_title}\n"

    return info_text, kb_user_actions(str(chat_id), squad_key)


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    text = "<b>Панель Администратора</b>\n\nВыберите нужный раздел:"
    if update.message:
        await update.message.reply_text(text, reply_markup=kb_admin_main(), parse_mode="HTML")
    elif update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=kb_admin_main(), parse_mode="HTML")


async def admin_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id

    if not is_admin(user_id):
        await query.answer("У вас нет прав администратора!", show_alert=True)
        return

    try:
        await query.answer()
    except Exception:
        pass

    if data == "admin:main":
        await query.edit_message_text("<b>Панель Администратора</b>\n\nВыбери нужный раздел:",
                                      reply_markup=kb_admin_main(), parse_mode="HTML")

    elif data == "admin:close":
        await query.edit_message_text("Панель администратора закрыта.")

    elif data == "admin:stats":
        stats = db.get_stats()
        text = (
            "📊 <b>Статистика сервиса</b>\n\n"
            f"• Всего пользователей: <code>{stats['total_users']}</code>\n"
            f"• Всего заработано: <code>{stats['total_money']} ₽</code>\n"
        )
        await query.edit_message_text(text, reply_markup=kb_back_to_admin(), parse_mode="HTML")

    elif data == "admin:prices":
        await query.edit_message_text("💰 <b>Редактор цен</b>\n\nВыбери категорию:", reply_markup=kb_prices_squads(), parse_mode="HTML")

    elif data == "admin:prices_stars":
        text = (
            "⭐ <b>Настройки Stars</b>\n\n"
            "Пробный 3-дневный период выдаётся только один раз на пользователя "
            "и оплачивается исключительно Telegram Stars.\n"
            "Курс используется, чтобы переводить обычные рублёвые цены подписок "
            "в Stars, когда пользователь выбирает оплату через Stars."
        )
        await query.edit_message_text(text, reply_markup=kb_stars_settings(), parse_mode="HTML")

    elif data.startswith("admin:prices_squad:"):
        squad = data.split(":")[2]
        c1m = db.get_or_update_cost(squad, 'one_month_cost')
        c3m = db.get_or_update_cost(squad, 'three_month_cost')
        c6m = db.get_or_update_cost(squad, 'six_month_cost')
        c1y = db.get_or_update_cost(squad, 'one_year_cost')

        squad_title = "С обходом белых списков" if squad == "with_wl" else "Без обхода (безлимит трафика)"

        text = (
            f"Текущие цены для <b>{squad_title}</b>:\n\n"
            f"• 1 месяц: <code>{c1m} ₽</code>\n"
            f"• 3 месяца: <code>{c3m} ₽</code>\n"
            f"• 6 месяцев: <code>{c6m} ₽</code>\n"
            f"• 1 год: <code>{c1y} ₽</code>\n\n"
            "Выбери период для изменения цены:"
        )
        await query.edit_message_text(text, reply_markup=kb_prices_list(squad), parse_mode="HTML")

    elif data.startswith("admin:give:"):
        _, _, target_id, squad_key, period = data.split(":")

        user_db = db.find_user(target_id)
        numeric_id = int(user_db['chat_id']) if user_db else (int(target_id) if target_id.isdigit() else target_id)

        remna_user = await rm.get_user(numeric_id)
        if not remna_user:
            username = user_db['username'] if user_db else f"user_{numeric_id}"
            res = await rm.create_user(username, int(numeric_id), "Выдано админом", period, squad_key)
            if res:
                db.save_remna_info(str(numeric_id), rm.user_pk(res), res.username)
                db.set_user_squad(str(numeric_id), rm.resolve_squad_name(squad_key))
                db.clear_reminders(str(numeric_id))
                success = True
            else:
                success = False
        else:
            success = await rm.extend_user_sub(numeric_id, period)
            if success:
                db.clear_reminders(str(numeric_id))

        if success:
            await query.answer("Подписка успешно выдана!", show_alert=True)
            try:
                await context.bot.send_message(chat_id=numeric_id,
                                               text=f"🎉 Администратор начислил тебе подписку на период: {period}!")
            except Exception:
                pass
            info_text, kb = await _build_user_card(target_id)
            try:
                await query.edit_message_text(info_text, reply_markup=kb, parse_mode="HTML")
            except Exception:
                pass
        else:
            await query.answer("Ошибка при выдаче через Remnawave!", show_alert=True)

    elif data.startswith("admin:setsquad:"):
        _, _, target_id, new_squad = data.split(":")
        user_db = db.find_user(target_id)
        numeric_id = user_db['chat_id'] if user_db else target_id

        remna_user = await rm.get_user(numeric_id)
        if remna_user:
            success = await rm.change_user_squad(numeric_id, new_squad)
        else:
            # No panel account yet - just remember the intended squad so the
            # next "+N" grant creates the user in the right one.
            success = True

        if success:
            db.set_user_squad(str(numeric_id), rm.resolve_squad_name(new_squad))
            await query.answer("Сквад обновлён!", show_alert=True)
            info_text, kb = await _build_user_card(target_id)
            try:
                await query.edit_message_text(info_text, reply_markup=kb, parse_mode="HTML")
            except Exception:
                pass
        else:
            await query.answer("Ошибка при смене сквада!", show_alert=True)

    elif data.startswith("admin:status:"):
        _, _, target_id, new_status = data.split(":")
        user_db = db.find_user(target_id)
        numeric_id = user_db['chat_id'] if user_db else target_id

        success = await rm.set_user_status(numeric_id, new_status)
        if success:
            await query.answer(f"Статус изменен на {new_status}!", show_alert=True)
            info_text, kb = await _build_user_card(target_id)
            try:
                await query.edit_message_text(info_text, reply_markup=kb, parse_mode="HTML")
            except Exception:
                pass
        else:
            await query.answer("Ошибка при изменении статуса!", show_alert=True)


async def prompt_edit_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    squad = parts[2]
    field = parts[3]

    context.user_data['edit_price_squad'] = squad
    context.user_data['edit_price_field'] = field

    field_title = PERIOD_NAMES.get(field, field)
    if squad == "traffic":
        squad_title = "1 ГБ трафика"
    elif squad == "stars":
        squad_title = "Stars"
    else:
        squad_title = "С обходом" if squad == "with_wl" else "Без обхода"

    text = (
        f"Редактирование цены: <b>{field_title}</b> ({squad_title})\n\n"
        f"Введите новую цену в рублях числом (например, <code>150</code> или <code>1.5</code>):\n\n"
        f"<i>Для отмены отправьте /cancel</i>"
    )
    await query.edit_message_text(text, parse_mode="HTML")
    return WAIT_PRICE_INPUT


async def process_price_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip().replace(",", ".")

    try:
        new_price = float(text) if "." in text else int(text)
        if new_price < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Ошибка: Введите корректное положительное число. Попробуйте еще раз:")
        return WAIT_PRICE_INPUT

    squad = context.user_data.get('edit_price_squad')
    field = context.user_data.get('edit_price_field')

    if squad == "traffic" or field == "one_gigabyte_cost":
        db.get_or_update_admin_settings('one_gigabyte_cost', float(new_price))
    elif squad == "stars" or field in ("trial_stars_price", "rub_per_star"):
        if field == "trial_stars_price":
            db.get_or_update_admin_settings('trial_stars_price', int(new_price))
        else:
            db.get_or_update_admin_settings('rub_per_star', float(new_price))
    else:
        db.get_or_update_cost(squad, field, int(new_price))

    field_title = PERIOD_NAMES.get(field, field)
    await update.message.reply_text(
        f"✅ Цена для <b>{field_title}</b> успешно изменена на <code>{new_price} ₽</code>!",
        reply_markup=kb_back_to_admin(),
        parse_mode="HTML"
    )
    return ConversationHandler.END


async def prompt_user_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "🔍 <b>Поиск пользователя</b>\n\nВведите Telegram ID или Username (@username):",
        parse_mode="HTML"
    )
    return WAIT_USER_ID_INPUT


async def process_user_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()

    user_db = db.find_user(text)
    target_id = user_db['chat_id'] if user_db else text

    info_text, kb = await _build_user_card(target_id)
    await update.message.reply_text(info_text, reply_markup=kb, parse_mode="HTML")
    return ConversationHandler.END


async def prompt_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📢 <b>Массовая рассылка</b>\n\nПришлите текст или медиафайл с описанием для рассылки всем пользователям:",
        parse_mode="HTML"
    )
    return WAIT_BROADCAST_TEXT


async def process_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    broadcast_msg = update.message
    all_users = db.get_all_users()

    success_count = 0
    fail_count = 0

    status_msg = await update.message.reply_text(f"⏳ Рассылка запущена... (0/{len(all_users)})")

    for i, user in enumerate(all_users, start=1):
        chat_id = user['chat_id']
        try:
            await broadcast_msg.copy(chat_id=chat_id)
            success_count += 1
        except Exception:
            fail_count += 1

        # Telegram allows roughly ~30 messages/sec across all chats - this
        # throttle keeps a large broadcast from tripping flood limits and
        # silently failing partway through.
        await asyncio.sleep(0.05)
        if i % 25 == 0:
            try:
                await status_msg.edit_text(f"⏳ Рассылка запущена... ({i}/{len(all_users)})")
            except Exception:
                pass

    await status_msg.edit_text(
        f"✅ <b>Рассылка завершена!</b>\n\n"
        f"• Доставлено: <code>{success_count}</code>\n"
        f"• Не доставлено (заблокировали): <code>{fail_count}</code>",
        reply_markup=kb_back_to_admin(),
        parse_mode="HTML"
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
        fallbacks=[CommandHandler("cancel", cancel_admin_conv)],
        # Previously a conversation could get stuck forever in a WAIT_* state
        # if the admin opened "edit price"/"search"/"broadcast" and then just
        # navigated away without sending anything or /cancel - the next
        # unrelated message they sent would get swallowed as if it were the
        # answer to that stale prompt. Auto-expire after 5 minutes instead.
        conversation_timeout=300,
    )