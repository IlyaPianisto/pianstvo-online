import logging
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
import database as db
import remna_control as rm

logger = logging.getLogger(__name__)

# Referral bonus, scaled by period bought (1 month -> 3 days, 3 months -> 9,
# etc.) - the same amount goes to both the referrer and the referred user,
# once, on the referred user's first purchase only.
REFERRAL_BONUS_DAYS = {
    'one_month': 3,
    'three_month': 9,
    'six_month': 18,
    'one_year': 36,
}
REFERRAL_BONUS_DAYS_DEFAULT = 3


async def _reward_referred_user(user_id: int, period: str) -> None:
    """The referred user's own bonus: on their first successful subscription
    purchase, they get the same number of days as their referrer gets for
    that same purchase (see REFERRAL_BONUS_DAYS). One-time, tracked via
    ref_join_bonus_given."""
    if db.has_join_bonus(user_id):
        return

    u_info = db.get_user_info(str(user_id))
    if not u_info or not u_info.get('referrer_id'):
        return

    bonus_days = REFERRAL_BONUS_DAYS.get(period, REFERRAL_BONUS_DAYS_DEFAULT)

    try:
        rewarded = await rm.extend_user_by_days(user_id, bonus_days)
        if rewarded:
            db.mark_join_bonus_given(user_id)
            db.clear_reminders(str(user_id))
        else:
            logger.error(f"Не удалось начислить бонус приглашённому {user_id}")
    except Exception as e:
        logger.error(f"Ошибка при начислении бонуса приглашённому {user_id}: {e}")


async def _reward_referrer(user_id: int, period: str) -> None:
    """Rewards the referrer every time the referred user (user_id) makes a
    subscription purchase - the amount scales with how long a period they
    bought (3 days of bonus per "month" of subscription)."""
    if db.is_referral_rewarded(user_id):
        return

    u_info = db.get_user_info(str(user_id))
    ref_id = u_info.get('referrer_id') if u_info else None
    if not ref_id:
        return

    bonus_days = REFERRAL_BONUS_DAYS.get(period, REFERRAL_BONUS_DAYS_DEFAULT)

    try:
        ref_remna_user = await rm.get_user(ref_id)
        if ref_remna_user:
            rewarded = await rm.extend_user_by_days(ref_id, bonus_days)
        else:
            # Referrer has no panel account yet (never purchased) - create
            # a starter one instead of silently dropping the reward.
            ref_info = db.get_user_info(str(ref_id))
            ref_username = (ref_info or {}).get('username') or f"user_{ref_id}"
            ref_squad = (ref_info or {}).get('squad') or 'with_wl'
            created = await rm.create_user(ref_username, int(ref_id), ref_username, 'three_day', ref_squad)
            rewarded = bool(created)
            if created:
                db.save_remna_info(str(ref_id), rm.user_pk(created), created.username)
                extra_days = bonus_days - 3
                if extra_days > 0:
                    await rm.extend_user_by_days(ref_id, extra_days)

        if rewarded:
            db.mark_referral_rewarded(user_id)
            db.clear_reminders(str(ref_id))
        else:
            logger.error(f"Не удалось начислить реферальный бонус пригласившему {ref_id}")
    except Exception as e:
        logger.error(f"Ошибка при начислении реферального бонуса {ref_id}: {e}")


async def process_subscription_purchase(user_id: int, username: str, full_name: str, squad: str, period: str, cost) -> tuple[bool, str, InlineKeyboardMarkup]:
    remna_user = await rm.get_user(user_id)
    success = False

    if not remna_user:
        res = await rm.create_user(username, user_id, full_name, period, squad)
        if res:
            db.save_remna_info(str(user_id), rm.user_pk(res), res.username)
            sub_url = getattr(res, 'subscription_url', '')
            success = True
        else:
            sub_url = ""
    else:
        success = await rm.extend_user_sub(user_id, period)
        # Change squad if switching server types
        await rm.change_user_squad(user_id, squad)
        updated_user = await rm.get_user(user_id)
        sub_url = getattr(updated_user, 'subscription_url', '') if updated_user else ""

    if success:
        db.money_insert(str(user_id), cost)
        db.set_user_squad(str(user_id), rm.resolve_squad_name(squad))
        db.clear_reminders(str(user_id))
        db.mark_is_trial(str(user_id), False)
        await _reward_referrer(user_id, period)
        await _reward_referred_user(user_id, period)

        text = (
            "✅ <b>Оплата прошла успешно!</b>\n\n"
            f"Твоя подписка активна!\n"
            f"<b>Ссылка подключения:</b>\n<code>{sub_url}</code>\n\n"
            "Перейди по ссылке для получения инструкций по установке!"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Моя подписка", callback_data="menu:connect_user")],
            [InlineKeyboardButton("<- Главное меню", callback_data="menu:main")]
        ])
        return True, text, kb
    else:
        text = "❌ <b>Произошла ошибка при оформлении подписки.</b>\nОбратитесь в поддержку."
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")]])
        return False, text, kb


async def process_trial_purchase(user_id: int, username: str, full_name: str, squad: str = "with_wl") -> tuple[bool, str, InlineKeyboardMarkup]:
    """3-day trial: only reachable once per user (gated before the Stars
    invoice is even sent - see stars.py), and paid for exclusively in
    Telegram Stars."""
    if db.has_used_trial(user_id):
        text = "Пробный период уже был использован ранее."
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Главное меню", callback_data="menu:main")]])
        return False, text, kb

    remna_user = await rm.get_user(user_id)
    if remna_user:
        # Already has a subscription somehow - just extend by 3 days instead
        # of creating a duplicate panel account.
        success = await rm.extend_user_sub(user_id, 'three_day')
        updated_user = await rm.get_user(user_id) if success else None
        sub_url = getattr(updated_user, 'subscription_url', '') if updated_user else ""
    else:
        res = await rm.create_user(username, user_id, full_name, 'three_day', squad)
        success = bool(res)
        sub_url = getattr(res, 'subscription_url', '') if res else ""
        if res:
            db.save_remna_info(str(user_id), rm.user_pk(res), res.username)

    if success:
        db.mark_trial_used(user_id)
        db.set_user_squad(str(user_id), rm.resolve_squad_name(squad))
        db.clear_reminders(str(user_id))
        db.mark_is_trial(str(user_id), True)
        text = (
            "🎁 <b>Пробный период активирован!</b>\n\n"
            f"Доступ на 3 дня активен.\n"
            f"<b>Ссылка со всеми инструкциями по подключению:</b>\n<code>{sub_url}</code>\n\n"
            "Это разовый пробный период - повторно получить его будет нельзя."
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Моя подписка", callback_data="menu:connect_user")],
            [InlineKeyboardButton("<- Главное меню", callback_data="menu:main")]
        ])
        return True, text, kb
    else:
        text = "❌ <b>Не удалось активировать пробный период.</b> Обратитесь в поддержку."
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Назад", callback_data="menu:main")]])
        return False, text, kb


async def process_traffic_purchase(user_id: int, gb_amount: int) -> tuple[bool, str, InlineKeyboardMarkup]:
    remna_user = await rm.get_user(user_id)

    if not remna_user or remna_user.status != "ACTIVE":
        text = (
            "⚠️ <b>У тебя нет активной подписки VPN!</b>\n\n"
            "Докупка трафика доступна только при наличии активной подписки."
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Купить подписку", callback_data="menu:connect_user")],
            [InlineKeyboardButton("<- Назад", callback_data="menu:main")]
        ])
        return False, text, kb

    if rm.is_unlimited_squad(remna_user):
        text = (
            "✨ <b>У тебя уже безлимитный трафик</b>\n\n"
            "Тариф «без обхода белых списков» не имеет ограничения по трафику - "
            "докупать дополнительные гигабайты не требуется."
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Назад", callback_data="menu:connect_user")]])
        return False, text, kb

    price_per_gb = db.get_or_update_admin_settings('one_gigabyte_cost') or 1.5
    total_cost = round(gb_amount * price_per_gb, 2)

    success = await rm.insert_user_traffic(user_id, gb_amount)

    if success:
        db.money_insert(str(user_id), total_cost)
        text = (
            "🚀 <b>Трафик успешно начислен!</b>\n\n"
            f"• Добавлено: <b>+{gb_amount} ГБ</b>\n"
            f"• Списано: <b>{total_cost} ₽</b>\n\n"
            "Приятного пользования!"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Моя подписка", callback_data="menu:connect_user")],
            [InlineKeyboardButton("<- Главное меню", callback_data="menu:main")]
        ])
        return True, text, kb
    else:
        text = "❌ <b>Не удалось начислить трафик.</b> Обратитесь в тех. поддержку."
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("<- Назад", callback_data="menu:buy_traffic")]])
        return False, text, kb