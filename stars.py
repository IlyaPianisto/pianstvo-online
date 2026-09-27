import logging
import math
from telegram import Update, LabeledPrice, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import database as db
import oplata

logger = logging.getLogger(__name__)

# Telegram Stars use currency code "XTR". Unlike normal fiat currencies,
# amounts for XTR are passed as whole Stars (no *100 for "cents" - the
# smallest unit for XTR is 1 Star).
STARS_CURRENCY = "XTR"

PERIOD_LABELS = {
    'three_day': '3 дня',
    'one_month': '1 месяц',
    'three_month': '3 месяца',
    'six_month': '6 месяцев',
    'one_year': '1 год',
}


def rub_to_stars(rub_amount: float) -> int:
    """Converts a RUB price into a whole number of Telegram Stars using the
    admin-configured rate. Set the right rate for `rub_per_star` yourself in
    the admin/DB - Telegram's Stars exchange rate isn't fixed and shouldn't
    be hard-coded here."""
    rate = db.get_or_update_admin_settings('rub_per_star') or 2.0
    stars = math.ceil(float(rub_amount) / float(rate))
    return max(stars, 1)


def build_payload(kind: str, a: str = "-", b: str = "-") -> str:
    return f"stars|{kind}|{a}|{b}"


def parse_payload(payload: str) -> dict | None:
    parts = (payload or "").split("|")
    if len(parts) != 4 or parts[0] != "stars":
        return None
    _, kind, a, b = parts
    return {"kind": kind, "a": a, "b": b}


async def send_trial_invoice(context: ContextTypes.DEFAULT_TYPE, chat_id: int, squad: str = "with_wl"):
    if db.has_used_trial(chat_id):
        await context.bot.send_message(
            chat_id,
            "Пробный 3-дневный период уже был использован и доступен только один раз."
        )
        return

    stars_price = int(db.get_or_update_admin_settings('trial_stars_price') or 1)

    await context.bot.send_invoice(
        chat_id=chat_id,
        title="Пробная подписка на 3 дня",
        description="Разовый пробный доступ на 3 дня. Доступен только один раз и оплачивается только Telegram Stars.",
        payload=build_payload("trial", squad),
        provider_token="",  # empty for Telegram Stars
        currency=STARS_CURRENCY,
        prices=[LabeledPrice("Пробная подписка (3 дня)", stars_price)],
    )


async def send_subscription_invoice(context: ContextTypes.DEFAULT_TYPE, chat_id: int, squad: str, period: str, rub_cost: float):
    stars_price = rub_to_stars(rub_cost)
    squad_title = "с обходом белых списков" if squad == "with_wl" else "без обхода"
    period_title = PERIOD_LABELS.get(period, period)

    await context.bot.send_invoice(
        chat_id=chat_id,
        title=f"Подписка: {period_title} ({squad_title})",
        description=f"Оплата подписки VPN на период: {period_title}, тип: {squad_title}.",
        payload=build_payload("sub", squad, period),
        provider_token="",
        currency=STARS_CURRENCY,
        prices=[LabeledPrice(f"Подписка {period_title}", stars_price)],
    )


async def send_traffic_invoice(context: ContextTypes.DEFAULT_TYPE, chat_id: int, gb_amount: int, rub_cost: float):
    stars_price = rub_to_stars(rub_cost)

    await context.bot.send_invoice(
        chat_id=chat_id,
        title=f"Докупка трафика: +{gb_amount} ГБ",
        description=f"Разовая докупка {gb_amount} ГБ трафика к текущей подписке.",
        payload=build_payload("traffic", str(gb_amount)),
        provider_token="",
        currency=STARS_CURRENCY,
        prices=[LabeledPrice(f"+{gb_amount} ГБ", stars_price)],
    )


async def handle_pre_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.pre_checkout_query
    data = parse_payload(query.invoice_payload)

    if not data:
        await query.answer(ok=False, error_message="Некорректный платёж, попробуйте оформить заказ заново.")
        return

    if data["kind"] == "trial" and db.has_used_trial(query.from_user.id):
        await query.answer(ok=False, error_message="Пробный период уже был использован ранее.")
        return

    await query.answer(ok=True)


async def handle_successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment = update.message.successful_payment
    data = parse_payload(payment.invoice_payload)
    user = update.effective_user

    if not data:
        logger.warning(f"Не удалось разобрать payload платежа Stars: {payment.invoice_payload!r}")
        return

    if data["kind"] == "trial":
        if db.has_used_trial(user.id):
            # Shouldn't normally happen (pre-checkout already blocks this),
            # but never grant a second trial no matter what.
            await update.message.reply_text("Пробный период уже был использован ранее.")
            return

        squad = data["a"] if data["a"] in ("with_wl", "without_wl") else "with_wl"
        success, text, kb = await oplata.process_trial_purchase(
            user_id=user.id,
            username=user.username or f"user_{user.id}",
            full_name=user.full_name or "Пользователь",
            squad=squad,
        )
        await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")

    elif data["kind"] == "sub":
        squad, period = data["a"], data["b"]
        cost_rub = payment.total_amount  # informational only; actual RUB price already fixed at invoice time
        success, text, kb = await oplata.process_subscription_purchase(
            user_id=user.id,
            username=user.username or f"user_{user.id}",
            full_name=user.full_name or "Пользователь",
            squad=squad,
            period=period,
            cost=db.get_or_update_cost(squad, f"{period}_cost") or 0,
        )
        await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")

    elif data["kind"] == "traffic":
        gb_amount = int(data["a"])
        success, text, kb = await oplata.process_traffic_purchase(user.id, gb_amount)
        await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")

    else:
        logger.warning(f"Неизвестный тип Stars-платежа: {data['kind']!r}")
