"""
GGSel (Digiseller) payment integration.

GGSel (ggsel.net / ggsel.market, formerly oplata.info / Plati.Market) runs on
the Digiseller platform and shares its seller API (https://my.digiseller.com/inside/api.asp).

How this is wired up, and what you must configure on the Digiseller/GGSel
side (there is no way to do this purely from code - it's dashboard setup):

1. In your Digiseller/GGSel seller dashboard, create ONE product per
   (squad, period) combination you want to sell through GGSel, as type
   "Unique item with fixed price -> unique code". That gives you 8 products
   (with_wl/without_wl x one_month/three_month/six_month/one_year) - the
   3-day trial is intentionally excluded, since it's Stars-only (see main.py).
2. For each product, turn on "Unique Code Verification" and set the
   confirmation URL to `<your public base URL>/ggsel/confirm` (the aiohttp
   route this module registers - see run_confirmation_server()).
3. Copy each product's payment link (from the product's "HTML code" tab) into
   the matching GGSEL_LINK_* environment variable (see .env.example).
4. Get your API key at https://my.digiseller.com/inside/api_keys.asp and your
   seller ID from https://my.digiseller.com/ - put them in DIGISELLER_SELLER_ID
   / DIGISELLER_API_KEY.

Confirmed against Digiseller's own docs (https://my.digiseller.com/inside/api_general.asp):
  - POST https://api.digiseller.com/api/apilogin
    body: {"seller_id": <int>, "timestamp": <unix ts>, "sign": sha256(api_key + str(timestamp))}
    -> returns an access token.

NOT independently confirmed (the docs page for this section didn't render
for us, only its table of contents did) - verify these two against
https://api.digiseller.com/swagger/ui/index or by testing once before relying
on this in production:
  - The exact path for "search/verify a unique code" - we use
    GET https://api.digiseller.com/api/purchases/unique-code/{code}?token=...
    following the same /api/... + ?token= pattern as every other documented
    endpoint, but this specific path is inferred, not copy-pasted from docs.
  - The exact shape of a successful token response (we accept either a
    top-level "token" field or one nested under "content").
"""

import hashlib
import logging
import os
import time
import uuid
from urllib.parse import urlencode

import httpx
from aiohttp import web

import database as db
import oplata

logger = logging.getLogger(__name__)

DIGISELLER_SELLER_ID = os.getenv("DIGISELLER_SELLER_ID")
DIGISELLER_API_KEY = os.getenv("DIGISELLER_API_KEY")

GGSEL_LINKS = {
    ("with_wl", "one_month"): os.getenv("GGSEL_LINK_WITH_WL_ONE_MONTH"),
    ("with_wl", "three_month"): os.getenv("GGSEL_LINK_WITH_WL_THREE_MONTH"),
    ("with_wl", "six_month"): os.getenv("GGSEL_LINK_WITH_WL_SIX_MONTH"),
    ("with_wl", "one_year"): os.getenv("GGSEL_LINK_WITH_WL_ONE_YEAR"),
    ("without_wl", "one_month"): os.getenv("GGSEL_LINK_WITHOUT_WL_ONE_MONTH"),
    ("without_wl", "three_month"): os.getenv("GGSEL_LINK_WITHOUT_WL_THREE_MONTH"),
    ("without_wl", "six_month"): os.getenv("GGSEL_LINK_WITHOUT_WL_SIX_MONTH"),
    ("without_wl", "one_year"): os.getenv("GGSEL_LINK_WITHOUT_WL_ONE_YEAR"),
}

CONFIRM_PARAM = "our_order_id"

_token_cache = {"token": None, "expires_at": 0}


def is_configured() -> bool:
    return bool(DIGISELLER_SELLER_ID and DIGISELLER_API_KEY)


def has_link(squad: str, period: str) -> bool:
    return bool(GGSEL_LINKS.get((squad, period)))


async def _get_token() -> str | None:
    if _token_cache["token"] and _token_cache["expires_at"] > time.time():
        return _token_cache["token"]

    timestamp = int(time.time())
    sign = hashlib.sha256(f"{DIGISELLER_API_KEY}{timestamp}".encode()).hexdigest()

    async with httpx.AsyncClient(timeout=15) as client:
        try:
            resp = await client.post(
                "https://api.digiseller.com/api/apilogin",
                json={"seller_id": int(DIGISELLER_SELLER_ID), "timestamp": timestamp, "sign": sign},
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.error(f"GGSel: не удалось получить токен apilogin: {e}")
            return None

    token = data.get("token") or (data.get("content") or {}).get("token")
    if not token:
        logger.error(f"GGSel: ответ apilogin не содержит token: {data}")
        return None

    # Tokens are valid roughly a day per Digiseller docs; refresh a bit early.
    _token_cache["token"] = token
    _token_cache["expires_at"] = time.time() + 20 * 3600
    return token


async def verify_unique_code(code: str) -> dict | None:
    token = await _get_token()
    if not token:
        return None

    async with httpx.AsyncClient(timeout=15) as client:
        try:
            resp = await client.get(
                f"https://api.digiseller.com/api/purchases/unique-code/{code}",
                params={"token": token},
                headers={"Accept": "application/json"},
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"GGSel: ошибка проверки уникального кода '{code}': {e}")
            return None


def build_subscription_order(chat_id: int, squad: str, period: str, cost: float) -> str | None:
    """Creates a pending order and returns a purchase URL, or None if no
    GGSel product link is configured for this squad/period."""
    base_link = GGSEL_LINKS.get((squad, period))
    if not base_link:
        return None

    order_id = uuid.uuid4().hex
    db.create_ggsel_order(order_id, chat_id, kind="sub", squad=squad, period=period, cost=cost)

    separator = "&" if "?" in base_link else "?"
    return f"{base_link}{separator}{urlencode({CONFIRM_PARAM: order_id})}"


async def _confirm_handler(request: web.Request) -> web.Response:
    order_id = request.query.get(CONFIRM_PARAM)
    unique_code = request.query.get("uniquecode") or request.query.get("code")

    if not order_id or not unique_code:
        return web.Response(text="Отсутствуют обязательные параметры.", status=400)

    order = db.get_ggsel_order(order_id)
    if not order:
        return web.Response(text="Заказ не найден.", status=404)

    if order["status"] == "paid":
        return web.Response(text="Оплата уже подтверждена, можно возвращаться в Telegram.", content_type="text/html")

    purchase = await verify_unique_code(unique_code)
    if not purchase:
        return web.Response(text="Не удалось подтвердить оплату через Digiseller API. "
                                  "Обратитесь в поддержку и сообщите номер заказа: " + order_id, status=502)

    # mark_ggsel_order_paid is guarded against double-processing (only flips
    # pending -> paid once), so a duplicate confirm hitting this route twice
    # (e.g. a refreshed page) won't grant the subscription twice.
    if not db.mark_ggsel_order_paid(order_id, unique_code):
        return web.Response(text="Оплата уже была обработана ранее.", content_type="text/html")

    bot = request.app["bot"]
    user = db.find_user(order["chat_id"])
    username = (user or {}).get("username") or f"user_{order['chat_id']}"

    success, text, kb = await oplata.process_subscription_purchase(
        user_id=int(order["chat_id"]),
        username=username,
        full_name=username,
        squad=order["squad"],
        period=order["period"],
        cost=order["cost"],
    )

    try:
        await bot.send_message(chat_id=int(order["chat_id"]), text=text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"GGSel: не удалось отправить сообщение об оплате юзеру {order['chat_id']}: {e}")

    return web.Response(
        text="<html><body><h2>Оплата подтверждена ✅</h2><p>Можно вернуться в Telegram-бота.</p></body></html>",
        content_type="text/html",
    )


async def run_confirmation_server(bot, host: str = "0.0.0.0", port: int = 8080) -> web.AppRunner:
    """Starts the small HTTP server that receives GGSel's post-payment
    redirect. Put a reverse proxy (nginx/caddy) with a real domain + TLS in
    front of this - Digiseller needs a public https:// URL, not a bare IP:port.
    Call this once from main.py's post_init, and keep the returned runner
    alive for the lifetime of the bot process."""
    app = web.Application()
    app["bot"] = bot
    app.router.add_get("/ggsel/confirm", _confirm_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    logger.info(f"GGSel: сервер подтверждения оплаты запущен на {host}:{port} (маршрут /ggsel/confirm)")
    return runner
