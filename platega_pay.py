import asyncio
import logging
import os
import uuid

from aiohttp import web

from platega import Platega, PlategaCallback, PlategaAPIError

import database as db
import oplata

logger = logging.getLogger(__name__)

MERCHANT_ID = os.getenv("PLATEGA_MERCHANT_ID")
SECRET = os.getenv("PLATEGA_SECRET")
RETURN_URL = os.getenv("PLATEGA_RETURN_URL")  # optional - e.g. https://t.me/your_bot

SBP = Platega.METHOD_SBP_QR
CRYPTO = Platega.METHOD_CRYPTO

_client = Platega(MERCHANT_ID, SECRET) if MERCHANT_ID and SECRET else None


def is_configured() -> bool:
    return _client is not None


async def _create_payment(order_id: str, cost: float, method: int, description: str) -> str | None:
    try:
        result = await asyncio.to_thread(
            _client.create_payment,
            amount=cost,
            currency="RUB",
            payment_method=method,
            description=description,
            return_url=RETURN_URL,
            failed_url=RETURN_URL,
            payload=order_id,
        )
    except PlategaAPIError as e:
        logger.error(f"Platega: не удалось создать платёж ({description}): {e}")
        return None
    except Exception as e:
        logger.error(f"Platega: ошибка соединения при создании платежа: {e}")
        return None

    transaction_id = result.get("transactionId")
    if transaction_id:
        db.set_platega_transaction(order_id, transaction_id)
    return result.get("redirect")


async def create_subscription_payment(chat_id: int, squad: str, period: str, cost: float, method: int) -> str | None:
    order_id = uuid.uuid4().hex
    db.create_platega_order(order_id, chat_id, kind="sub", cost=cost, payment_method=method, squad=squad, period=period)
    return await _create_payment(order_id, cost, method, f"Подписка pianstvo-online: {period}")


async def create_traffic_payment(chat_id: int, gb_amount: int, cost: float, method: int) -> str | None:
    order_id = uuid.uuid4().hex
    db.create_platega_order(order_id, chat_id, kind="traffic", cost=cost, payment_method=method, gb_amount=gb_amount)
    return await _create_payment(order_id, cost, method, f"Докупка трафика +{gb_amount} ГБ")


async def create_trial_payment(chat_id: int, squad: str, cost: float, method: int) -> str | None:
    if db.has_used_trial(chat_id):
        return None
    order_id = uuid.uuid4().hex
    db.create_platega_order(order_id, chat_id, kind="trial", cost=cost, payment_method=method, squad=squad)
    return await _create_payment(order_id, cost, method, "Пробная подписка pianstvo-online (3 дня)")


async def _callback_handler(request: web.Request) -> web.Response:
    body = await request.text()
    callback = PlategaCallback(MERCHANT_ID, SECRET)

    if not callback.validate_raw(dict(request.headers), body):
        logger.warning(f"Platega: отклонён невалидный callback: {callback.get_validation_error()}")
        return web.Response(text="Invalid", status=401)

    order_id = callback.get_order_id()
    order = db.get_platega_order(order_id) if order_id else None
    if not order:
        logger.warning(f"Platega: callback по неизвестному заказу {order_id!r}")
        return web.Response(text="Unknown order", status=404)

    if not callback.is_success():
        logger.info(f"Platega: заказ {order_id} получил статус {callback.get_status()}")
        return web.Response(text="OK")

    if not db.mark_platega_order_paid(order_id, callback.get_transaction_id()):
        return web.Response(text="Already processed")

    bot = request.app["bot"]
    user = db.find_user(order["chat_id"])
    username = (user or {}).get("username") or f"user_{order['chat_id']}"

    if order["kind"] == "sub":
        success, text, kb = await oplata.process_subscription_purchase(
            user_id=int(order["chat_id"]), username=username, full_name=username,
            squad=order["squad"], period=order["period"], cost=order["cost"],
        )
    elif order["kind"] == "trial":
        # process_trial_purchase re-checks has_used_trial itself, so a
        # duplicate/late callback can never grant it twice.
        success, text, kb = await oplata.process_trial_purchase(
            user_id=int(order["chat_id"]), username=username, full_name=username, squad=order["squad"],
        )
    else:
        success, text, kb = await oplata.process_traffic_purchase(int(order["chat_id"]), order["gb_amount"])

    try:
        await bot.send_message(chat_id=int(order["chat_id"]), text=text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Platega: не удалось отправить сообщение юзеру {order['chat_id']}: {e}")

    return web.Response(text="OK")


async def run_confirmation_server(bot, host: str = "0.0.0.0", port: int = 8080) -> web.AppRunner:
    """Starts the small HTTP server that receives Platega's payment callback.
    Put a reverse proxy (nginx/caddy) with a real domain + TLS in front of
    this, and set that public URL + /platega/callback as the callback URL in
    your Platega dashboard."""
    app = web.Application()
    app["bot"] = bot
    app.router.add_post("/platega/callback", _callback_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    logger.info(f"Platega: сервер callback запущен на {host}:{port} (маршрут /platega/callback)")
    return runner
