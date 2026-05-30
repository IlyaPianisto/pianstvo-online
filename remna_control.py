import os
import asyncio
import datetime
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
from remnawave import RemnawaveSDK
from remnawave.exceptions import NotFoundError
from remnawave.models import (
    UsersResponseDto,
    UserResponseDto,
    GetAllConfigProfilesResponseDto,
    CreateInternalSquadRequestDto,
    CreateUserRequestDto,
    UpdateUserRequestDto, CreateUserResponseDto
)

load_dotenv()

remna_url = os.getenv("REMNA_URL")
remna_token = os.getenv("REMNA_TOKEN")

remnawave = RemnawaveSDK(base_url=remna_url, token=remna_token)

async def create_user(username_tg: str, telegram_id: int, full_name: str, expire: str) -> CreateUserResponseDto | None:
    now = datetime.datetime.now(datetime.timezone.utc)

    ALLOWED_EXPIRES = {
        'three_day': now + relativedelta(days=3),
        'one_week': now + relativedelta(weeks=1),
        'two_week': now + relativedelta(weeks=2),
        'one_month': now + relativedelta(months=1),
        'three_month': now + relativedelta(months=3),
        'six_month': now + relativedelta(months=6),
        'one_year': now + relativedelta(years=1),
    }

    if expire not in ALLOWED_EXPIRES:
        print(f'ERROR: недопустимое поле времени: {expire}')
        return

    base_name = username_tg if username_tg else "user"
    panel_username = f"{base_name}_{telegram_id}"

    new_user = CreateUserRequestDto(
        username=panel_username,
        telegram_id=telegram_id,
        status="ACTIVE",
        expire_at=ALLOWED_EXPIRES[expire],
        active_internal_squads=['55b99846-23d7-4421-9168-6e249948fb6e'],
        hwid_device_limit=0,
        traffic_limit_bytes=75161927680,
        traffic_limit_strategy="MONTH",
        description=full_name,
    )

    try:
        created_user: CreateUserResponseDto = await remnawave.users.create_user(new_user)
        return created_user

    except Exception as e:
        print(f'ERROR: не получилось создать юзера: {e}')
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
        'three_day': base_date + relativedelta(days=3),
        'one_week': base_date + relativedelta(weeks=1),
        'two_week': base_date + relativedelta(weeks=2),
        'one_month': base_date + relativedelta(months=1),
        'three_month': base_date + relativedelta(months=3),
        'six_month': base_date + relativedelta(months=6),
        'one_year': base_date + relativedelta(years=1),
    }

    if extend_period not in periods:
        print(f'ERROR: недопустимое поле времени: {extend_period}')
        return

    new_expire_at = periods[extend_period]

    update_data = UpdateUserRequestDto(
        expire_at=new_expire_at,
        status="ACTIVE"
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

    one_gb=1073741824

    old_traffic = user.traffic_limit_bytes

    update_data = UpdateUserRequestDto(
        traffic_limit_bytes=old_traffic+(one_gb*dop_traffic_gb)
    )

    updated_user = await remnawave.users.update_user_by_uuid_or_username(
        id=str(user.uuid),
        payload=update_data
    )
