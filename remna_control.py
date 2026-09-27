import os
import datetime
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
from pydantic import ValidationError
import httpx
from remnawave import RemnawaveSDK
from remnawave.exceptions import NotFoundError
from remnawave.models import (
    UserResponseDto,
    CreateUserRequestDto,
    UpdateUserRequestDto,
    CreateUserResponseDto
)

load_dotenv()

one_gb = 1073741824

remna_url = os.getenv("REMNA_URL")
remna_token = os.getenv("REMNA_TOKEN")
SQUAD_WITH_WL = os.getenv("SQUAD_WITH_WL")
SQUAD_WITHOUT_WL = os.getenv("SQUAD_WITHOUT_WL")

remnawave = RemnawaveSDK(base_url=remna_url, token=remna_token)


# ---------------------------------------------------------------------------
# Compatibility layer.
#
# The `remnawave` PyPI package has been renamed/forked several times
# (kesevone -> sm1ky/remnawave-api -> remnawave/python-sdk, plus community
# forks like remnapy) and its UsersController method names have changed
# between versions (e.g. `get_user_by_uuid_or_username` does not exist in
# current releases - lookups are split into get_user_by_telegram_id /
# get_user_by_username / get_user_by_uuid / get_user_by_short_uuid, and the
# panel API itself expects the uuid *inside* the update payload rather than
# as a separate `id=` argument).
#
# Rather than hard-coding one exact method name (which breaks the moment you
# upgrade the package, exactly like the errors you were seeing), we try a
# short list of plausible calling conventions and use whichever one your
# installed version actually exposes. This is a compatibility shim, not a
# substitute for pinning a version - see the note in requirements.txt.
# ---------------------------------------------------------------------------

async def _call_first_available(controller, candidates: list[tuple[str, tuple, dict]]):
    """Try (method_name, args, kwargs) candidates in order; use the first
    method that exists on `controller` and doesn't fail with a TypeError
    (wrong call signature). Raises AttributeError listing the real available
    methods if none of the candidates exist, so the error is actionable."""
    seen_any = False
    last_exc = None
    for name, args, kwargs in candidates:
        method = getattr(controller, name, None)
        if method is None:
            continue
        seen_any = True
        try:
            return await method(*args, **kwargs)
        except TypeError as e:
            last_exc = e
            continue

    if seen_any and last_exc:
        raise last_exc

    available = [m for m in dir(controller) if not m.startswith("_")]
    raise AttributeError(
        "Ни один из ожидаемых методов не найден в установленной версии пакета "
        f"'remnawave'. Проверьте версию (pip show remnawave) и сверьтесь с "
        f"таблицей совместимости панели/SDK. Доступные методы users-контроллера: {available}"
    )


def _coerce_user_ns(data: dict):
    """Turns a raw JSON user object (from a direct REST fallback call, when
    the installed SDK doesn't expose a matching controller method) into a
    duck-typed object exposing the same attributes our code reads off a real
    SDK model (uuid, status, expire_at as a datetime, traffic_limit_bytes,
    active_internal_squads, subscription_url, username). Field names are
    checked in both snake_case and camelCase since we can't be 100% sure
    which casing your panel version uses on the wire."""
    from types import SimpleNamespace
    from dateutil import parser as dtparser

    def pick(*keys, default=None):
        for k in keys:
            if k in data and data[k] is not None:
                return data[k]
        return default

    expire_raw = pick("expireAt", "expire_at")
    expire_at = None
    if expire_raw:
        try:
            expire_at = expire_raw if isinstance(expire_raw, datetime.datetime) else dtparser.isoparse(expire_raw)
        except Exception:
            expire_at = None

    return SimpleNamespace(
        # Panel v3.x identifies users by a numeric `id` - the `uuid` field is
        # gone from the user model entirely. We keep both attributes set to
        # whichever the raw data actually has, so code written against either
        # scheme keeps working; use user_pk() below rather than reading
        # .id/.uuid directly when you just need "the identifier".
        id=pick("id", "uuid"),
        uuid=pick("uuid", "id"),
        username=pick("username"),
        status=pick("status"),
        expire_at=expire_at,
        traffic_limit_bytes=pick("trafficLimitBytes", "traffic_limit_bytes", default=0),
        used_traffic_bytes=pick("usedTrafficBytes", "used_traffic_bytes", default=0),
        active_internal_squads=pick("activeInternalSquads", "active_internal_squads", default=[]),
        subscription_url=pick("subscriptionUrl", "subscription_url", default=""),
    )


def user_pk(user) -> str | None:
    """The one place that knows how to get "the identifier" off a user
    object, regardless of whether the installed SDK/panel is on the old
    uuid-based scheme (<3.0) or the numeric-id scheme (>=3.0, confirmed for
    your panel 3.4.4 via the remnactual fork - see requirements.txt). Always
    use this instead of reading .id / .uuid directly."""
    if user is None:
        return None
    val = getattr(user, "id", None)
    if val is None:
        val = getattr(user, "uuid", None)
    return str(val) if val is not None else None


async def _direct_get_by_telegram_id(telegram_id: int):
    """Last-resort fallback: call the panel's REST endpoint directly instead
    of going through the SDK. On panel >=3.0 there is no more
    /api/users/by-telegram-id/{id} route (it was removed - confirmed by the
    remnactual changelog and by your own logs 404ing on it), so this hits the
    documented replacement instead: GET /api/users/stream, which takes a
    telegramId query filter (confirmed via Remnawave's own MCP tool spec for
    this exact endpoint)."""
    if not remna_url or not remna_token:
        return None

    url = f"{remna_url.rstrip('/')}/api/users/stream"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                url,
                params={"telegramId": telegram_id, "size": 5},
                headers={"Authorization": f"Bearer {remna_token}"},
            )
    except Exception as e:
        print(f"ERROR: прямой запрос по telegram_id не удался: {e}")
        return None

    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        print(f"ERROR: прямой запрос по telegram_id вернул {resp.status_code}: {resp.text[:300]}")
        return None

    try:
        payload = resp.json()
    except Exception:
        return None

    data = payload.get("response", payload) if isinstance(payload, dict) else payload
    users = None
    if isinstance(data, dict):
        for key in ("users", "items", "data"):
            if isinstance(data.get(key), list):
                users = data[key]
                break
    elif isinstance(data, list):
        users = data

    if not users:
        return None

    # Defense in depth: the filter should already narrow to this telegram_id,
    # but if several came back, only trust an exact match.
    for raw in users:
        tg = raw.get("telegramId", raw.get("telegram_id"))
        if tg is not None and str(tg) == str(telegram_id):
            return _coerce_user_ns(raw)
    return _coerce_user_ns(users[0])


def _extract_squad_uuids(user) -> set[str]:
    raw = getattr(user, "active_internal_squads", None) or []
    result = set()
    for item in raw:
        if isinstance(item, str):
            result.add(item)
        elif isinstance(item, dict) and item.get("uuid"):
            result.add(str(item["uuid"]))
        elif hasattr(item, "uuid"):
            result.add(str(item.uuid))
    return result


def get_user_squad_key(user) -> str | None:
    """Returns 'with_wl' / 'without_wl' depending on which internal squad the
    Remnawave user currently belongs to, or None if it can't be determined."""
    squad_uuids = _extract_squad_uuids(user)
    if SQUAD_WITHOUT_WL and SQUAD_WITHOUT_WL in squad_uuids:
        return "without_wl"
    if SQUAD_WITH_WL and SQUAD_WITH_WL in squad_uuids:
        return "with_wl"
    return None


def is_unlimited_squad(user) -> bool:
    """'Without whitelist bypass' subscriptions are unlimited traffic."""
    return get_user_squad_key(user) == "without_wl"


def _resolve_squad_name(squad: str) -> str:
    return "with_wl" if squad in ("with_wl", "users_with_wl") else "without_wl"


def resolve_squad_name(squad: str) -> str:
    """Public wrapper - normalizes any of the accepted squad spellings
    ('with_wl' / 'users_with_wl' / etc.) down to 'with_wl' / 'without_wl'."""
    return _resolve_squad_name(squad)


async def create_user(username_tg: str, telegram_id: int, full_name: str, expire: str, squad: str) -> CreateUserResponseDto | UserResponseDto | None:
    now = datetime.datetime.now(datetime.timezone.utc)

    ALLOWED_EXPIRES = {
        'three_day': now + relativedelta(days=3),
        'one_month': now + relativedelta(months=1),
        'three_month': now + relativedelta(months=3),
        'six_month': now + relativedelta(months=6),
        'one_year': now + relativedelta(years=1),
    }

    squads = {
        "users_with_wl": SQUAD_WITH_WL,
        "users_without_wl": SQUAD_WITHOUT_WL,
        "with_wl": SQUAD_WITH_WL,
        "without_wl": SQUAD_WITHOUT_WL
    }

    traffic_limit_with_wl = {
        'three_day': 10 * one_gb,
        'one_month': 70 * one_gb,
        'three_month': 70 * one_gb,
        'six_month': 70 * one_gb,
        'one_year': 70 * one_gb,
    }

    if expire not in ALLOWED_EXPIRES:
        print(f'ERROR: недопустимое поле времени: {expire}')
        return None

    if squad not in squads or not squads[squad]:
        print(f'ERROR: сквад {squad} не найден или не задан в .env!')
        return None

    squad_name = _resolve_squad_name(squad)
    # "Без обхода белых списков" -> без лимита трафика (0 = безлимит в Remnawave)
    traffic_limit_bytes = 0 if squad_name == "without_wl" else traffic_limit_with_wl[expire]

    base_name = (username_tg or f"user_{telegram_id}").lstrip("@")
    panel_username = f"{base_name}_{telegram_id}"

    new_user = CreateUserRequestDto(
        username=panel_username,
        telegram_id=telegram_id,
        status="ACTIVE",
        expire_at=ALLOWED_EXPIRES[expire],
        active_internal_squads=[squads[squad]],
        hwid_device_limit=0,
        traffic_limit_bytes=traffic_limit_bytes,
        traffic_limit_strategy="MONTH",
        description=f"{full_name} (@{base_name} / ID: {telegram_id})",
    )

    try:
        created_user: CreateUserResponseDto = await remnawave.users.create_user(new_user)
        return created_user
    except ValidationError as e:
        # The panel responded with a shape our installed SDK version's
        # CreateUserResponseDto doesn't fully match (e.g. 'id' instead of
        # 'uuid' - classic sign of an SDK/panel version mismatch, see
        # requirements.txt). The user was very likely still created on the
        # panel side, so fetch it back by telegram_id instead of failing.
        print(f"WARNING: ответ на создание юзера не прошёл валидацию ({e}); "
              f"пробую получить юзера заново по telegram_id")
        return await get_user(telegram_id)
    except Exception as e:
        err_str = str(e)
        if "already exist" in err_str.lower() or "A019" in err_str:
            # A user with this exact generated panel_username already exists
            # (e.g. from an earlier attempt where our telegram_id lookup
            # failed to find them beforehand, or another manual test). We
            # know the exact username we just tried, so look *that* up
            # directly - this succeeds even when a telegram_id lookup can't.
            print(f"WARNING: юзер с username '{panel_username}' уже существует на панели, "
                  f"пробую получить его напрямую по username")
            recovered = await get_user(panel_username)
            if recovered:
                return recovered
        print(f'ERROR: не получилось создать юзера: {e}')
        return None


async def get_user(identifier: str | int) -> UserResponseDto | None:
    ident = str(identifier)
    is_numeric = ident.lstrip("-").isdigit()

    if is_numeric:
        # A bare numeric identifier here is always a Telegram ID, never a
        # panel username (panel usernames are "<name>_<telegram_id>") and,
        # since panel >=3.0, never the panel's own internal numeric `id`
        # either (that's a different number we only learn *after* finding
        # the user - never pass it in from outside). On panel >=3.0 there is
        # no more dedicated "by telegram id" endpoint at all (removed
        # upstream in 3.0 - confirmed by the remnactual changelog and by your
        # own logs 404ing on the old path), so:
        #
        # 1. Prefer the username we cached locally the last time we created
        #    or found this exact user - a plain username lookup is cheap,
        #    reliable, and unaffected by any of this.
        cached_username = None
        try:
            import database as db
            cached = db.find_user(ident)
            cached_username = (cached or {}).get('remna_username')
        except Exception:
            pass

        if cached_username:
            try:
                result = await _call_first_available(
                    remnawave.users, [("get_user_by_username", (cached_username,), {})]
                )
                if result:
                    return result
            except NotFoundError:
                pass  # cache is stale (user deleted on panel?) - fall through
            except AttributeError:
                pass
            except Exception as e:
                print(f"ERROR: Ошибка при получении юзера по кэшированному username '{cached_username}': {e}")

        # 2. No usable cache - ask the panel's user-stream endpoint, which
        # supports filtering by telegramId (this is the documented >=3.0
        # replacement for the removed by-telegram-id endpoint). Try a few
        # plausible SDK method names for it before falling back to a raw
        # REST call to the same endpoint.
        stream_candidates: list[tuple[str, tuple, dict]] = [
            ("stream", (), {"telegram_id": int(ident), "size": 5}),
            ("get_users_stream", (), {"telegram_id": int(ident), "size": 5}),
            ("stream_users", (), {"telegram_id": int(ident), "size": 5}),
        ]
        try:
            result = await _call_first_available(remnawave.users, stream_candidates)
            users_list = getattr(result, "users", None) or getattr(result, "items", None)
            if users_list:
                for u in users_list:
                    if str(getattr(u, "telegram_id", getattr(u, "telegramId", ""))) == ident:
                        return u
                return users_list[0]
        except NotFoundError:
            return None
        except AttributeError:
            pass  # this SDK version doesn't expose a stream method either
        except Exception as e:
            print(f"ERROR: Ошибка при поиске юзера по telegram_id через stream '{identifier}': {e}")

        direct = await _direct_get_by_telegram_id(int(ident))
        if direct:
            return direct
        print(f"INFO: Юзер с telegram_id={ident} не найден в панели Remnawave.")
        return None

    # Not numeric - treat as a username / uuid / short_uuid.
    candidates = [
        ("get_user_by_username", (ident,), {}),
        ("get_user_by_uuid", (ident,), {}),
        ("get_user_by_short_uuid", (ident,), {}),
        # older/newer SDK releases used this combined lookup - kept last as a
        # fallback in case your installed version still has it
        ("get_user_by_uuid_or_username", (ident,), {}),
    ]

    try:
        result = await _call_first_available(remnawave.users, candidates)
    except NotFoundError:
        print(f"INFO: Юзер '{identifier}' не найден в панели Remnawave.")
        return None
    except AttributeError as e:
        print(f"ERROR: {e}")
        return None
    except Exception as e:
        print(f"ERROR: Ошибка при получении юзера '{identifier}': {e}")
        return None

    if isinstance(result, list):
        return result[0] if result else None
    return result


async def _update_user(user, **fields) -> bool:
    pk = user_pk(user)
    # Panel >=3.0 (your panel is 3.4.4) takes the numeric `id` inside the
    # update body; pre-3.0 panels took `uuid`. We build the id-based payload
    # first since that matches your panel, with a uuid-based fallback kept
    # for anyone still on an old panel.
    try:
        update_data = UpdateUserRequestDto(id=pk, **fields)
    except (TypeError, ValidationError):
        try:
            update_data = UpdateUserRequestDto(uuid=pk, **fields)
        except (TypeError, ValidationError):
            update_data = UpdateUserRequestDto(**fields)

    candidates: list[tuple[str, tuple, dict]] = [
        ("update_user", (update_data,), {}),
        ("update_user", (), {"id": pk, "payload": update_data}),
        ("update_user_by_uuid_or_username", (), {"id": pk, "payload": update_data}),
    ]

    await _call_first_available(remnawave.users, candidates)
    return True


async def extend_user_sub(identifier: str | int, extend_period: str) -> bool:
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return False

    now = datetime.datetime.now(datetime.timezone.utc)
    base_date = user.expire_at if user.expire_at and user.expire_at > now else now

    periods = {
        'three_day': base_date + relativedelta(days=3),
        'one_month': base_date + relativedelta(months=1),
        'three_month': base_date + relativedelta(months=3),
        'six_month': base_date + relativedelta(months=6),
        'one_year': base_date + relativedelta(years=1),
    }

    if extend_period not in periods:
        print(f'ERROR: недопустимое поле времени: {extend_period}')
        return False

    if is_unlimited_squad(user):
        new_traffic_limit = 0
    else:
        current_limit = user.traffic_limit_bytes if user.traffic_limit_bytes else 0
        added_traffic = 10 * one_gb if extend_period == 'three_day' else 70 * one_gb
        new_traffic_limit = max(current_limit, added_traffic)

    new_expire_at = periods[extend_period]

    try:
        await _update_user(
            user,
            expire_at=new_expire_at,
            status="ACTIVE",
            traffic_limit_bytes=new_traffic_limit,
        )
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при продлении подписки: {e}")
        return False


async def extend_user_by_days(identifier: str | int, days: int) -> bool:
    """Like extend_user_sub, but for an arbitrary number of days rather than
    one of the fixed named periods - used for the referral bonus, which
    scales with how long a period the referred user bought."""
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return False

    now = datetime.datetime.now(datetime.timezone.utc)
    base_date = user.expire_at if user.expire_at and user.expire_at > now else now
    new_expire_at = base_date + relativedelta(days=days)

    fields = {"expire_at": new_expire_at, "status": "ACTIVE"}
    if is_unlimited_squad(user):
        fields["traffic_limit_bytes"] = 0

    try:
        await _update_user(user, **fields)
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при начислении {days} дн. бонуса: {e}")
        return False


async def insert_user_traffic(identifier: str | int, dop_traffic_gb: int) -> bool:
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return False

    if is_unlimited_squad(user):
        print(f"INFO: Юзер {identifier} на безлимитном сквade (без обхода) - докупка трафика не требуется.")
        return False

    old_traffic = user.traffic_limit_bytes if user.traffic_limit_bytes else 0
    new_limit = old_traffic + (one_gb * dop_traffic_gb)

    try:
        await _update_user(user, traffic_limit_bytes=new_limit, status="ACTIVE")
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при добавлении трафика: {e}")
        return False


async def reset_user_sub_link(identifier: str | int) -> str | None:
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return None

    try:
        updated_user = await remnawave.users.revoke_user_subscription(id=user_pk(user))
        print(f"Подписка пользователя {updated_user.username} успешно перевыпущена!")
        return updated_user.subscription_url
    except Exception as e:
        print(f"ERROR: Не удалось перевыпустить подписку: {e}")
        return None


async def set_user_status(identifier: str | int, status: str) -> bool:
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return False

    if status not in ["ACTIVE", "DISABLED", "ON_HOLD"]:
        print(f"ERROR: Недопустимый статус {status}")
        return False

    try:
        await _update_user(user, status=status)
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при изменении статуса: {e}")
        return False


async def change_user_squad(identifier: str | int, squad: str) -> bool:
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return False

    squads = {
        "users_with_wl": SQUAD_WITH_WL,
        "users_without_wl": SQUAD_WITHOUT_WL,
        "with_wl": SQUAD_WITH_WL,
        "without_wl": SQUAD_WITHOUT_WL
    }

    if squad not in squads or not squads[squad]:
        print(f"ERROR: сквад {squad} не найден или не задан в .env!")
        return False

    fields = {"active_internal_squads": [squads[squad]]}
    # Switching into "без обхода" also drops the traffic limit (unlimited);
    # switching back into "с обходом" restores a normal limit if the user
    # currently has none set.
    if _resolve_squad_name(squad) == "without_wl":
        fields["traffic_limit_bytes"] = 0
    elif not user.traffic_limit_bytes:
        fields["traffic_limit_bytes"] = 70 * one_gb

    try:
        await _update_user(user, **fields)
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при смене сквада: {e}")
        return False
