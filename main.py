import asyncio
import logging
import os
import time
import datetime
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.ext import (
    Application, CommandHandler, ContextTypes,
    CallbackQueryHandler, MessageHandler, PreCheckoutQueryHandler, filters
)

import database as db
import remna_control as rm
import oplata
import admin
import stars
import platega_pay

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "admin")
BOT_BUY_STARS = os.getenv("BOT_BUY_STARS")

terms_of_use = os.getenv("TERMS_OF_USE")
polite_confidential = os.getenv("POLITE_CONFIDENTIAL")

# фотки
IMG_MAIN_MENU = os.getenv("IMG_MAIN_MENU")
IMG_VIBOR_MENU = os.getenv("IMG_VIBOR_MENU")
IMG_REFERAL_MENU = os.getenv("IMG_REFERAL_MENU")
IMG_SUPPORT_MENU = os.getenv("IMG_SUPPORT_MENU")
IMG_INFO_MENU = os.getenv("IMG_INFO_MENU")
IMG_CONNECT_USER = os.getenv("IMG_CONNECT_USER")
IMG_END_SOON = os.getenv("IMG_END_SOON")
IMG_EXPIRED = os.getenv("IMG_EXPIRED")

PLATEGA_SERVER_HOST = os.getenv("PLATEGA_SERVER_HOST", "0.0.0.0")
PLATEGA_SERVER_PORT = int(os.getenv("PLATEGA_SERVER_PORT", "8080"))

_channel_username = os.getenv("CHANNEL_USERNAME")
CHANNEL_CHAT_ID = os.getenv("CHANNEL_ID") or (f"@{_channel_username}" if _channel_username else None)
CHANNEL_URL = os.getenv("CHANNEL_URL") or (f"https://t.me/{_channel_username}" if _channel_username else None)
SUB_CHECK_CACHE_SECONDS = 300

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

db.init_db()

PERIOD_LABELS = {
    'one_month': '1 месяц',
    'three_month': '3 месяца',
    'six_month': '6 месяцев',
    'one_year': '1 год',
}

EXPIRY_THRESHOLDS = [
    (3 * 86400, "3d", "⏳ Осталось <b>3 дня</b> до конца подписки — не забудь продлить, дружище!"),
    (2 * 86400, "2d", "⏳ Осталось <b>2 дня</b> до конца подписки!!"),
    (1 * 86400, "1d", "⚠️ Остался <b>1 день</b> до конца подписки — скоро кончится, продли!"),
    (12 * 3600, "12h", "⚠️ Осталось <b>12 часов</b> подписки!"),
    (6 * 3600, "6h", "⚠️ Осталось <b>6 часов</b> подписки!"),
    (1 * 3600, "1h", "🔥 Остался <b>1 час</b> подписки — успей продлить!"),
]


def kb_main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 Подключиться", callback_data="menu:connect_user")],
        [InlineKeyboardButton("👥 Пригласить друга", callback_data="menu:invite_friend")],
        [InlineKeyboardButton("💬 Тех. Поддержка", callback_data="menu:tech_support")],
        [InlineKeyboardButton("ℹ️ Информация", callback_data="menu:help")],
    ])


def kb_choose_squad():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟢 ПРЕМИУМ ДОСТУП", callback_data="squad:with_wl")],
        [InlineKeyboardButton("🔵 Стандартный доступ", callback_data="squad:without_wl")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:main")],
    ])


def kb_buy_sub(squad: str, chat_id: int):
    c1m = db.get_or_update_cost(squad, 'one_month_cost')
    c3m = db.get_or_update_cost(squad, 'three_month_cost')
    c6m = db.get_or_update_cost(squad, 'six_month_cost')
    c1y = db.get_or_update_cost(squad, 'one_year_cost')

    rows = []

    if not db.has_used_trial(chat_id):
        trial_cost = db.get_or_update_cost(squad, 'three_day_cost')
        rows.append([InlineKeyboardButton(f"🎁 Пробный период 3 дня - {trial_cost}₽", callback_data=f"trial_method:{squad}")])

    rows += [
        [InlineKeyboardButton(f"1 мес. - {c1m}₽", callback_data=f"buy_method:{squad}:one_month:{c1m}"),
         InlineKeyboardButton(f"3 мес. - {c3m}₽", callback_data=f"buy_method:{squad}:three_month:{c3m}")],
        [InlineKeyboardButton(f"6 мес. - {c6m}₽", callback_data=f"buy_method:{squad}:six_month:{c6m}"),
         InlineKeyboardButton(f"1 год - {c1y}₽", callback_data=f"buy_method:{squad}:one_year:{c1y}")],
        [InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")],
    ]
    return InlineKeyboardMarkup(rows)


def kb_payment_method(squad: str, period: str, cost):
    rows = []
    if platega_pay.is_configured():
        rows.append([InlineKeyboardButton("🔥 Оплатить через СБП", callback_data=f"pay_platega_sbp:{squad}:{period}:{cost}")])
        rows.append([InlineKeyboardButton("₿ Оплатить криптой", callback_data=f"pay_platega_crypto:{squad}:{period}:{cost}")])
    rows.append([InlineKeyboardButton("⭐ Оплатить Telegram Stars", callback_data=f"pay_stars:{squad}:{period}:{cost}")])
    rows.append([InlineKeyboardButton("Купить Telegram Stars", url=f'{BOT_BUY_STARS}')])
    rows.append([InlineKeyboardButton("<- Назад", callback_data=f"squad:{squad}")])
    return InlineKeyboardMarkup(rows)


def kb_trial_payment_method(squad: str, cost):
    rows = []
    if platega_pay.is_configured():
        rows.append([InlineKeyboardButton("🔥 Оплатить через СБП", callback_data=f"pay_platega_trial_sbp:{squad}:{cost}")])
        rows.append([InlineKeyboardButton("₿ Оплатить криптой", callback_data=f"pay_platega_trial_crypto:{squad}:{cost}")])
    rows.append([InlineKeyboardButton("⭐ Оплатить Telegram Stars", callback_data=f"buy_trial:{squad}")])
    rows.append([InlineKeyboardButton("Купить Telegram Stars", url=f'{BOT_BUY_STARS}')])
    rows.append([InlineKeyboardButton("<- Назад", callback_data=f"squad:{squad}")])
    return InlineKeyboardMarkup(rows)


def kb_active_user(show_traffic: bool = True):
    rows = [
        [InlineKeyboardButton("⬆️ Продлить на 1 месяц", callback_data="menu:quick_renew")],
        [InlineKeyboardButton("🔄 Сменить тип / другой период", callback_data="menu:renew_sub")],
    ]
    if show_traffic:
        rows.append([InlineKeyboardButton("⚡ Купить трафик", callback_data="menu:buy_traffic")])
    rows.append([InlineKeyboardButton("<- Назад", callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


def kb_buy_traffic():
    one_gb_cost = db.get_or_update_admin_settings('one_gigabyte_cost') or 1.5
    amounts = [10, 20, 50, 100]
    rows = []
    for gb in amounts:
        cost = round(one_gb_cost * gb, 1)
        rows.append([InlineKeyboardButton(f"+{gb} ГБ - {cost} ₽", callback_data=f"traffic_method:{gb}:{cost}")])
    rows.append([InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")])
    return InlineKeyboardMarkup(rows)


def kb_traffic_payment_method(gb_amount, cost):
    rows = []
    if platega_pay.is_configured():
        rows.append([InlineKeyboardButton("🔥 Оплатить через СБП", callback_data=f"pay_platega_traffic_sbp:{gb_amount}:{cost}")])
        rows.append([InlineKeyboardButton("₿ Оплатить криптой", callback_data=f"pay_platega_traffic_crypto:{gb_amount}:{cost}")])
    rows.append([InlineKeyboardButton("⭐ Оплатить Telegram Stars", callback_data=f"pay_stars_traffic:{gb_amount}:{cost}")])
    rows.append([InlineKeyboardButton("Купить Telegram Stars", url=f'{BOT_BUY_STARS}')])
    rows.append([InlineKeyboardButton("<- Назад", callback_data="menu:buy_traffic")])
    return InlineKeyboardMarkup(rows)


def kb_subscribe_gate():
    rows = []
    if CHANNEL_URL:
        rows.append([InlineKeyboardButton("Подписаться на канал", url=CHANNEL_URL)])
    rows.append([InlineKeyboardButton("✅ Я подписался", callback_data="check_sub")])
    return InlineKeyboardMarkup(rows)


def kb_terms_gate():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Условия использования", url=f"{terms_of_use}")],
        [InlineKeyboardButton("Политика конфиденциальности", url=f"{polite_confidential}")],
        [InlineKeyboardButton("✅ Согласен, продолжить", callback_data="terms:accept")],
    ])


async def render_screen(update_or_query, context: ContextTypes.DEFAULT_TYPE, text: str, reply_markup=None, photo_id: str = None):
    if hasattr(update_or_query, "message") and update_or_query.message and not hasattr(update_or_query, "data"):
        msg = update_or_query.message
        if photo_id:
            try:
                await msg.reply_photo(photo=photo_id, caption=text, reply_markup=reply_markup, parse_mode="HTML")
                return
            except Exception as e:
                logger.warning(f"Could not send photo {photo_id}: {e}")

        await msg.reply_text(text, reply_markup=reply_markup, parse_mode="HTML")
        return

    query = update_or_query
    msg = query.message

    if photo_id:
        try:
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
            return
        except Exception as e:
            logger.warning(f"Failed to edit photo media: {e}")

    if msg.photo:
        try:
            await msg.delete()
        except Exception:
            pass
        await context.bot.send_message(
            chat_id=query.from_user.id,
            text=text,
            reply_markup=reply_markup,
            parse_mode="HTML"
        )
    else:
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode="HTML")


async def _show_main_menu(target, context: ContextTypes.DEFAULT_TYPE):
    await render_screen(target, context, "<b>Главное меню:</b>", kb_main_menu(), photo_id=IMG_MAIN_MENU)


async def is_subscribed(bot, user_id: int, context: ContextTypes.DEFAULT_TYPE = None) -> bool:
    if not CHANNEL_CHAT_ID:
        return True

    if context is not None:
        cached_at = context.user_data.get('_sub_ok_at')
        if cached_at and (time.time() - cached_at) < SUB_CHECK_CACHE_SECONDS:
            return True

    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_CHAT_ID, user_id=user_id)
        ok = member.status not in ("left", "kicked")
    except Exception as e:
        logger.warning(f"Не удалось проверить подписку на канал для {user_id}: {e}")
        return True

    if ok and context is not None:
        context.user_data['_sub_ok_at'] = time.time()
    return ok


async def _run_onboarding_gates(target, context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    if admin.is_admin(user_id):
        return True

    if not await is_subscribed(context.bot, user_id, context):
        text = (
            "Чтобы пользоваться ботом, сначала подпишись на наш канал с новостями, "
            "а потом нажми «Я подписался».\n\n"
            "Подписку мы будем время от времени перепроверять."
        )
        await render_screen(target, context, text, kb_subscribe_gate(), photo_id=IMG_INFO_MENU)
        return False

    if not db.has_accepted_terms(user_id):
        text = (
            "<b>Прежде чем начать</b>\n\n"
            "Ознакомься с правилами и условиями использования сервиса, "
            "и нажми «Согласен», чтобы продолжить."
        )
        await render_screen(target, context, text, kb_terms_gate(), photo_id=IMG_INFO_MENU)
        return False

    return True


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    is_new_user = db.find_user(str(user.id)) is None

    args = context.args
    referrer_id = None
    if args and args[0].startswith("ref_"):
        referrer_id = args[0].split("_")[1]

    db.get_or_create_user(str(user.id), user.username or "unknown", referrer_id=referrer_id)

    if is_new_user and referrer_id and referrer_id != str(user.id):
        await update.message.reply_text(
            "<b>Ты пришёл по приглашению!</b> Когда оформишь первую подписку, "
            "вы с другом получите одинаковый бонус в днях (зависит от периода).",
            parse_mode="HTML"
        )

    if not await _run_onboarding_gates(update, context, user.id):
        return

    await _show_main_menu(update, context)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id
    user = query.from_user

    try:
        await query.answer()
    except Exception:
        pass

    if data == "check_sub":
        if await is_subscribed(context.bot, user_id, context):
            if not db.has_accepted_terms(user_id):
                text = (
                    "<b>Прежде чем начать</b>\n\n"
                    "Ознакомься с правилами и условиями использования сервиса, "
                    "и нажми «Согласен», чтобы продолжить."
                )
                await render_screen(query, context, text, kb_terms_gate(), photo_id=IMG_INFO_MENU)
            else:
                await _show_main_menu(query, context)
        else:
            await query.answer("Похоже, ты ещё не подписался :(", show_alert=True)
        return

    if data == "terms:accept":
        db.set_terms_accepted(user_id)
        await _show_main_menu(query, context)
        return

    if not await _run_onboarding_gates(query, context, user_id):
        return

    if data == "menu:main":
        await render_screen(query, context, "<b>Главное меню:</b>", kb_main_menu(), photo_id=IMG_MAIN_MENU)

    elif data == "menu:help":
        text = "<b>О проекте</b>\nБыстрый доступ и стабильное соединение. \nДелаем проект «от своих для своих» — без корпоративного бреда и накрученных ценникoв. Все деньги с подписок идут строго на аренду и расширение серверов: чем нас больше, тем мощнее железо! \nХочешь помочь проекту или задать вопрос? Напиши в поддержку!)\n<b>И перед стартом обязательно загляни ознакомься с условиями ниже!</b>"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Пользовательское соглашение", url=f"{terms_of_use}")],
            [InlineKeyboardButton("Политика конфиденциальности", url=f"{polite_confidential}")],
            [InlineKeyboardButton("<- Назад", callback_data="menu:main")]
        ])
        await render_screen(query, context, text, kb, photo_id=IMG_INFO_MENU)

    elif data == "menu:invite_friend":
        ref_link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        text = (
            "🎁 <b>Реферальная программа</b>\n\n"
            "Отправь другу свою ссылку:\n"
            f"<code>{ref_link}</code>\n\n"
            "Когда друг оформит первую подписку — <b>вы оба получите одинаковый "
            "бонус в днях</b> (тем больше, чем длиннее период, который он купит: "
            "1 месяц — 3 дня, 3 месяца — 9 дней и так далее)."
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Назад", callback_data="menu:main")]])
        await render_screen(query, context, text, kb, photo_id=IMG_REFERAL_MENU)

    elif data == "menu:tech_support":
        text = (
            "<b>Техническая поддержка</b>\n\n"
            "Если у тебя возникли вопросы по настройке, оплате или что-то работает не так — напиши нам!\n\n"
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

            unlimited = rm.is_unlimited_squad(remna_user)
            if unlimited:
                traffic_line = "• Трафик: <b>безлимит</b>"
            else:
                used_bytes = getattr(remna_user, 'used_traffic_bytes', 0) or 0
                limit_bytes = getattr(remna_user, 'traffic_limit_bytes', 0) or 0
                traffic_used = used_bytes / rm.one_gb
                traffic_limit = limit_bytes / rm.one_gb
                traffic_line = f"• Трафик на обход белых списков: <b>{traffic_used:.1f} / {traffic_limit:.1f} ГБ</b>"

            text = (
                f"<b>ТВОЯ ПОДПИСКА</b>\n"
                f"• Осталось: <b>{days} д. {hours} ч. {minutes} мин.</b>\n"
                f"{traffic_line}\n\n"
                f"<b>Ссылка со всеми инструкциями по подключению:</b>\n{remna_user.subscription_url}\n"
            )
            await render_screen(query, context, text, kb_active_user(show_traffic=not unlimited), photo_id=IMG_CONNECT_USER)

    elif data == "menu:renew_sub":
        await render_screen(query, context, "Выберите тип сервера для продления:", kb_choose_squad(), photo_id=IMG_VIBOR_MENU)

    elif data == "menu:quick_renew":
        remna_user = await rm.get_user(user_id)
        if not remna_user:
            await render_screen(query, context, "У тебя пока нет подписки для продления.", kb_choose_squad(), photo_id=IMG_VIBOR_MENU)
        else:
            squad_key = rm.get_user_squad_key(remna_user) or "with_wl"
            cost = db.get_or_update_cost(squad_key, 'one_month_cost')
            squad_title = "премиум доступ" if squad_key == "with_wl" else "стандартный доступ"
            text = f"Быстрое продление на 1 месяц ({squad_title}) - {cost} ₽.\nВыберите способ оплаты:"
            await render_screen(query, context, text, kb_payment_method(squad_key, "one_month", cost))

    elif data == "menu:buy_traffic":
        await render_screen(query, context, "Приобрести доп. трафик:", kb_buy_traffic(), photo_id=IMG_VIBOR_MENU)

    elif data.startswith("squad:"):
        squad = data.split(":")[1]
        await render_screen(query, context, "Выбери период подписки:", kb_buy_sub(squad, user_id), photo_id=IMG_VIBOR_MENU)

    elif data.startswith("trial_method:"):
        squad = data.split(":")[1]
        cost = db.get_or_update_cost(squad, 'three_day_cost')
        text = f"Пробный период 3 дня - {cost} ₽ (или оплата Stars).\nВыбери способ оплаты:"
        await render_screen(query, context, text, kb_trial_payment_method(squad, cost))

    elif data.startswith("buy_trial:"):
        squad = data.split(":")[1]
        await stars.send_trial_invoice(context, user_id, squad)

    elif data.startswith("buy_method:"):
        _, squad, period, cost = data.split(":")
        period_title = PERIOD_LABELS.get(period, period)
        text = f"Оплата подписки: {period_title} - {cost} ₽.\nВыбери способ оплаты:"
        await render_screen(query, context, text, kb_payment_method(squad, period, cost))

    elif data.startswith("traffic_method:"):
        _, gb_amount, cost = data.split(":")
        text = f"Докупка трафика: +{gb_amount} ГБ - {cost} ₽.\nВыбери способ оплаты:"
        await render_screen(query, context, text, kb_traffic_payment_method(gb_amount, cost))

    elif data.startswith("pay_stars_traffic:"):
        _, gb_amount, cost = data.split(":")
        await stars.send_traffic_invoice(context, user_id, int(gb_amount), float(cost))

    elif data.startswith("pay_platega_traffic_sbp:") or data.startswith("pay_platega_traffic_crypto:"):
        method = platega_pay.SBP if data.startswith("pay_platega_traffic_sbp:") else platega_pay.CRYPTO
        _, gb_amount, cost = data.split(":")
        url = await platega_pay.create_traffic_payment(user_id, int(gb_amount), float(cost), method)
        await _send_platega_link(context, user_id, url)

    elif data.startswith("pay_stars:"):
        _, squad, period, cost = data.split(":")
        await stars.send_subscription_invoice(context, user_id, squad, period, float(cost))

    elif data.startswith("pay_platega_sbp:") or data.startswith("pay_platega_crypto:"):
        method = platega_pay.SBP if data.startswith("pay_platega_sbp:") else platega_pay.CRYPTO
        _, squad, period, cost = data.split(":")
        url = await platega_pay.create_subscription_payment(user_id, squad, period, float(cost), method)
        await _send_platega_link(context, user_id, url)

    elif data.startswith("pay_platega_trial_sbp:") or data.startswith("pay_platega_trial_crypto:"):
        method = platega_pay.SBP if data.startswith("pay_platega_trial_sbp:") else platega_pay.CRYPTO
        _, squad, cost = data.split(":")
        if db.has_used_trial(user_id):
            await context.bot.send_message(user_id, "Пробный период уже был использован ранее.")
        else:
            url = await platega_pay.create_trial_payment(user_id, squad, float(cost), method)
            await _send_platega_link(context, user_id, url)

    elif data.startswith("admin:"):
        await admin.admin_callbacks(update, context)


async def _send_platega_link(context: ContextTypes.DEFAULT_TYPE, user_id: int, url: str | None):
    if not url:
        await context.bot.send_message(
            user_id,
            "Не удалось создать платёж через Platega. Попробуйте позже или выберите другой способ оплаты."
        )
        return
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("💳 Перейти к оплате", url=url)]])
    await context.bot.send_message(
        user_id,
        "Ссылка на оплату готова. После оплаты доступ активируется автоматически - "
        "подождите немного и загляните в «Моя подписка».",
        reply_markup=kb,
    )


async def _send_reminder(context: ContextTypes.DEFAULT_TYPE, chat_id, text: str, kb: InlineKeyboardMarkup, photo_id: str = None):
    if photo_id:
        try:
            await context.bot.send_photo(chat_id, photo=photo_id, caption=text, parse_mode="HTML", reply_markup=kb)
            return
        except Exception as e:
            logger.warning(f"Не удалось отправить фото-напоминание {chat_id}: {e}")
    await context.bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


async def check_expiring_subscriptions(context: ContextTypes.DEFAULT_TYPE) -> None:
    now = datetime.datetime.now(datetime.timezone.utc)

    for user in db.get_all_users():
        chat_id = user['chat_id']
        try:
            remna_user = await rm.get_user(chat_id)
        except Exception as e:
            logger.warning(f"Напоминание: не удалось получить юзера {chat_id}: {e}")
            continue

        if not remna_user or not getattr(remna_user, "expire_at", None):
            continue
        if getattr(remna_user, "status", None) == "DISABLED":
            continue

        remaining = (remna_user.expire_at - now).total_seconds()

        if remaining <= 0:
            if not db.has_reminder_sent(chat_id, "expired"):
                try:
                    await _send_reminder(
                        context, chat_id,
                        "❌ <b>Подписка закончилась.</b>\nПродли, чтобы снова пользоваться VPN.",
                        InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Продлить", callback_data="menu:connect_user")]]),
                        IMG_EXPIRED,
                    )
                except Exception as e:
                    logger.warning(f"Не удалось отправить сообщение об истечении подписки {chat_id}: {e}")
                db.mark_reminder_sent(chat_id, "expired")
            await asyncio.sleep(0.05)
            continue

        thresholds = EXPIRY_THRESHOLDS
        if db.is_trial_period(chat_id):
            thresholds = [t for t in EXPIRY_THRESHOLDS if t[1] not in ("3d", "2d")]

        for secs, key, text in thresholds:
            if remaining <= secs and not db.has_reminder_sent(chat_id, key):
                try:
                    await _send_reminder(
                        context, chat_id, text,
                        InlineKeyboardMarkup([[InlineKeyboardButton("⬆️ Продлить на 1 месяц", callback_data="menu:quick_renew")]]),
                        IMG_END_SOON,
                    )
                except Exception as e:
                    logger.warning(f"Не удалось отправить напоминание '{key}' юзеру {chat_id}: {e}")
                db.mark_reminder_sent(chat_id, key)

        await asyncio.sleep(0.05)


async def post_init(application: Application) -> None:
    if platega_pay.is_configured():
        runner = await platega_pay.run_confirmation_server(application.bot, PLATEGA_SERVER_HOST, PLATEGA_SERVER_PORT)
        application.bot_data["platega_runner"] = runner
    else:
        logger.info("Platega не настроена (не заданы PLATEGA_MERCHANT_ID/PLATEGA_SECRET) - сервер callback не запущен.")

    if not CHANNEL_CHAT_ID:
        logger.info("Обязательная подписка на канал не настроена (CHANNEL_USERNAME/CHANNEL_ID не заданы) - гейт отключён.")


async def post_shutdown(application: Application) -> None:
    runner = application.bot_data.get("platega_runner")
    if runner:
        await runner.cleanup()


def main():
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("admin", admin.admin_panel))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, admin.handle_admin_photo))
    app.add_handler(admin.get_admin_conv_handler())
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(PreCheckoutQueryHandler(stars.handle_pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, stars.handle_successful_payment))

    if app.job_queue:
        app.job_queue.run_repeating(check_expiring_subscriptions, interval=900, first=30)
    else:
        logger.warning(
            "JobQueue недоступен - установи python-telegram-bot[job-queue] "
            "(см. requirements.txt), иначе напоминания об истечении подписки "
            "и таймаут админ-диалогов работать не будут."
        )

    logger.info("Бот успешно запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()