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
        "users_with_wl": "51aacd8d-f11e-4eeb-9f5f-a8773420ce71",
        "users_without_wl": "55b99846-23d7-4421-9168-6e249948fb6e"
    }

    traffic_limit = {
        'three_day': 10*one_gb,
        'one_month': 70*one_gb,
        'three_month': 70*one_gb,
        'six_month': 70*one_gb,
        'one_year': 70*one_gb,
    }

    if expire not in ALLOWED_EXPIRES:
        print(f'ERROR: недопустимое поле времени: {expire}')
        return None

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
        traffic_limit_strategy="MONTH",
        description=full_name,
    )

    try:
        created_user: CreateUserResponseDto = await remnawave.users.create_user(new_user)
        return created_user

    except Exception as e:
        print(f'ERROR: не получилось создать юзера: {e}')
        return None

async def get_user(telegram_id: int) -> UserResponseDto | None:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
        return user
    except NotFoundError:
        print(f"ERROR: Юзер с ТГ ID {telegram_id} не найден.")
        return None

async def extend_user_sub(telegram_id: int, extend_period: str) -> None:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
    except NotFoundError:
        print(f"ERROR: Юзер с ТГ ID {telegram_id} не найден.")
        return

    now = datetime.datetime.now(datetime.timezone.utc)
    base_date = user.expire_at if user.expire_at > now else now

    periods = {
        'one_month': base_date + relativedelta(months=1),
        'three_month': base_date + relativedelta(months=3),
        'six_month': base_date + relativedelta(months=6),
        'one_year': base_date + relativedelta(years=1),
    }

    if extend_period not in periods:
        print(f'ERROR: недопустимое поле времени: {extend_period}')
        return

    new_traffic_limit = 70 * one_gb

    new_expire_at = periods[extend_period]

    update_data = UpdateUserRequestDto(
        expire_at=new_expire_at,
        status="ACTIVE",
        traffic_limit_bytes=new_traffic_limit
    )

    updated_user = await remnawave.users.update_user_by_uuid_or_username(
        id=str(user.uuid),
        payload=update_data
    )

async def insert_user_traffic(telegram_id: int, dop_traffic_gb: int) -> None:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
    except NotFoundError:
        print(f"ERROR: Юзер с ТГ ID {telegram_id} не найден.")
        return

    old_traffic = user.traffic_limit_bytes

    update_data = UpdateUserRequestDto(
        traffic_limit_bytes=old_traffic+(one_gb*dop_traffic_gb)
    )

    updated_user = await remnawave.users.update_user_by_uuid_or_username(
        id=str(user.uuid),
        payload=update_data
    )

async def reset_user_sub_link(telegram_id: int) -> str | None:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
    except NotFoundError:
        print(f"ERROR: Юзер с ТГ ID {telegram_id} не найден.")
        return None

    try:
        updated_user = await remnawave.users.revoke_user_subscription(id=str(user.uuid))
        print(f"Подписка пользователя {updated_user.username} успешно перевыпущена!")
        return updated_user.subscription_url
    except Exception as e:
        print(f"ERROR: Не удалось перевыпустить подписку: {e}")
        return None

async def set_user_status(telegram_id: int, status: str) -> bool:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
    except NotFoundError:
        print(f"ERROR: юзер с TG ID {telegram_id} не найден!")
        return False

    if status not in ["ACTIVE", "DISABLED"]:
        print(f"ERROR: статус {status} некорректен!")
        return False

    update_data = UpdateUserRequestDto(status=status)
    updated_user = await remnawave.users.update_user_by_uuid_or_username(id=str(user.uuid), payload=update_data)

    return True

async def delete_user(telegram_id: int) -> bool:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
    except NotFoundError:
        print(f"ERROR: Юзер с ТГ ID {telegram_id} не найден.")
        return False

    try:
        await remnawave.users.delete_user(id=str(user.uuid))
        print(f"Юзер {user.username} успешно стёр нафиг с панели!")
        return True

    except Exception as e:
        print(f"ERROR: не удалось удалить юзера: {e}")
        return False

async def change_user_squad(telegram_id: int, squad: str) -> bool:
    try:
        user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)
    except NotFoundError:
        print(f"ERROR: Юзер с ТГ ID {telegram_id} не найден.")
        return False

    squads = {
        "users_with_wl": "51aacd8d-f11e-4eeb-9f5f-a8773420ce71",
        "users_without_wl": "55b99846-23d7-4421-9168-6e249948fb6e"
    }

    if squad not in squads:
        print(f"ERROR: Недопустимый тип сквада: {squad}")
        return False

    update_data = UpdateUserRequestDto(
        active_internal_squads=[squads[squad]],
    )

    updated_user = await remnawave.users.update_user_by_uuid_or_username(
        id=str(user.uuid),
        payload=update_data
    )
    return True