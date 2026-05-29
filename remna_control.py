import os
import asyncio
import datetime
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
from remnawave import RemnawaveSDK
from remnawave.models import (
    UsersResponseDto,
    UserResponseDto,
    GetAllConfigProfilesResponseDto,
    CreateInternalSquadRequestDto,
    CreateUserRequestDto
)

load_dotenv()

remna_url = os.getenv("REMNA_URL")
remna_token = os.getenv("REMNA_TOKEN")

remnawave = RemnawaveSDK(base_url=remna_url, token=remna_token)

async def create_user(username: str, telegram_id: int, full_name: str, expire: str) -> list:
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

    new_user = CreateUserRequestDto(
        username=username,
        telegram_id=telegram_id,
        status="ACTIVE",
        expire_at=ALLOWED_EXPIRES[expire],
        active_internal_squads=['55b99846-23d7-4421-9168-6e249948fb6e'],
        hwid_device_limit=0,
        traffic_limit_bytes=75161927680,
        traffic_limit_strategy="MONTH",
        description=full_name,
    )

    created_user: CreateUserRequestDto = await remnawave.users.create_user(new_user)

    return list(created_user)

async def renew_sub(telegram_id: int, expire: str):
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

    user: UserResponseDto = await remnawave.users.get_user_by_telegram_id(telegram_id)

    old_expire = user

    update_user = CreateUserRequestDto(
        telegram_id=telegram_id,
        expire_at+=ALLOWED_EXPIRES[expire],
    )

    updated_user: CreateUserRequestDto = await remnawave.users.update_user(update_user)