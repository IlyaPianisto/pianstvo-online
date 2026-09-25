import os
import datetime
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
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

# Получаем UUID сквадов из .env (без хардкода)
SQUAD_WITH_WL = os.getenv("SQUAD_WITH_WL")
SQUAD_WITHOUT_WL = os.getenv("SQUAD_WITHOUT_WL")

remnawave = RemnawaveSDK(base_url=remna_url, token=remna_token)

async def create_user(username_tg: str, telegram_id: int, full_name: str, expire: str, squad: str) -> CreateUserResponseDto | None:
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

    traffic_limit = {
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

    # Имя пользователя в панели: юзернейм_цифровой_айди
    base_name = username_tg if username_tg else "user"
    panel_username = f"{base_name}_{telegram_id}"

    new_user = CreateUserRequestDto(
        username=panel_username,
        telegram_id=telegram_id,
        status="ACTIVE",
        expire_at=ALLOWED_EXPIRES[expire],
        active_internal_squads=[squads[squad]],
        hwid_device_limit=0,
        traffic_limit_bytes=traffic_limit[expire],
        traffic_limit_strategy="MONTH", # Трафик сбрасывается каждый месяц
        description=f"{full_name} (@{username_tg} / ID: {telegram_id})",
    )

    try:
        created_user: CreateUserResponseDto = await remnawave.users.create_user(new_user)
        return created_user
    except Exception as e:
        print(f'ERROR: не получилось создать юзера: {e}')
        return None

async def get_user(identifier: str | int) -> UserResponseDto | None:
    """Получает пользователя из Remnawave по UUID или username."""
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_uuid_or_username(str(identifier))
        return user
    except NotFoundError:
        print(f"INFO: Юзер '{identifier}' не найден в панели Remnawave.")
        return None
    except Exception as e:
        print(f"ERROR: Ошибка при получении юзера '{identifier}': {e}")
        return None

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

    current_limit = user.traffic_limit_bytes if user.traffic_limit_bytes else 0
    added_traffic = 10 * one_gb if extend_period == 'three_day' else 70 * one_gb
    new_traffic_limit = current_limit + added_traffic

    new_expire_at = periods[extend_period]

    update_data = UpdateUserRequestDto(
        expire_at=new_expire_at,
        status="ACTIVE",
        traffic_limit_bytes=new_traffic_limit
    )

    try:
        await remnawave.users.update_user_by_uuid_or_username(
            id=str(user.uuid),
            payload=update_data
        )
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при продлении подписки: {e}")
        return False

async def insert_user_traffic(identifier: str | int, dop_traffic_gb: int) -> bool:
    user = await get_user(identifier)
    if not user:
        print(f"ERROR: Юзер {identifier} не найден.")
        return False

    old_traffic = user.traffic_limit_bytes if user.traffic_limit_bytes else 0
    new_limit = old_traffic + (one_gb * dop_traffic_gb)

    update_data = UpdateUserRequestDto(
        traffic_limit_bytes=new_limit
    )

    try:
        await remnawave.users.update_user_by_uuid_or_username(
            id=str(user.uuid),
            payload=update_data
        )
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
        updated_user = await remnawave.users.revoke_user_subscription(id=str(user.uuid))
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

    update_data = UpdateUserRequestDto(status=status)

    try:
        await remnawave.users.update_user_by_uuid_or_username(
            id=str(user.uuid),
            payload=update_data
        )
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при изменении статуса: {e}")
        return False

async def change_user_squad(identifier: str | int, squad: str) -> bool:
    """Изменяет сервер (сквад) пользователя"""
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

    update_data = UpdateUserRequestDto(
        active_internal_squads=[squads[squad]]
    )

    try:
        await remnawave.users.update_user_by_uuid_or_username(
            id=str(user.uuid),
            payload=update_data
        )
        return True
    except Exception as e:
        print(f"ERROR: Ошибка при смене сквада: {e}")
        return False