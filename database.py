import os
from datetime import datetime
import sqlite3
from dotenv import load_dotenv

load_dotenv()

DB_FILE = os.getenv("DB_FILE", "database.db")


def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            chat_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            money_lost INTEGER DEFAULT 0,
            date_registry TEXT NOT NULL,
            referrer_id TEXT,
            squad TEXT,
            remna_uuid TEXT,
            remna_username TEXT
        )
    """)

    cursor.execute("PRAGMA table_info(users)")
    columns = [col[1] for col in cursor.fetchall()]
    if "remna_uuid" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN remna_uuid TEXT")
    if "remna_username" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN remna_username TEXT")
    if "trial_used" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN trial_used INTEGER DEFAULT 0")
    if "ref_rewarded" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN ref_rewarded INTEGER DEFAULT 0")
    if "terms_accepted" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN terms_accepted INTEGER DEFAULT 0")
    if "ref_join_bonus_given" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN ref_join_bonus_given INTEGER DEFAULT 0")

    # One row per (chat_id, threshold) reminder already sent for the CURRENT
    # subscription period - cleared whenever that user's subscription is
    # extended/created, so the same thresholds can fire again next cycle.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expiry_reminders_sent (
            chat_id TEXT NOT NULL,
            threshold TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            PRIMARY KEY (chat_id, threshold)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
            one_gigabyte_cost REAL DEFAULT 1.5,
            admin_user TEXT NOT NULL DEFAULT "5289269584",
            trial_stars_price INTEGER DEFAULT 1,
            rub_per_star REAL DEFAULT 2.0
        )
    """)

    cursor.execute("PRAGMA table_info(admin_settings)")
    admin_columns = [col[1] for col in cursor.fetchall()]
    if "trial_stars_price" not in admin_columns:
        cursor.execute("ALTER TABLE admin_settings ADD COLUMN trial_stars_price INTEGER DEFAULT 1")
    if "rub_per_star" not in admin_columns:
        cursor.execute("ALTER TABLE admin_settings ADD COLUMN rub_per_star REAL DEFAULT 2.0")

    # Pending/attempted GGSel (Digiseller) purchases, so a returning buyer or
    # a webhook call can be matched back to what they were trying to buy.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ggsel_orders (
            order_id TEXT PRIMARY KEY,
            chat_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            squad TEXT,
            period TEXT,
            gb_amount INTEGER,
            cost REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            unique_code TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cost_with_wl (
            three_day_cost INTEGER DEFAULT 20,
            one_month_cost INTEGER DEFAULT 200,
            three_month_cost INTEGER DEFAULT 500,
            six_month_cost INTEGER DEFAULT 1200,
            one_year_cost INTEGER DEFAULT 2200
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cost_without_wl (
            three_day_cost INTEGER DEFAULT 10,
            one_month_cost INTEGER DEFAULT 99,
            three_month_cost INTEGER DEFAULT 299,
            six_month_cost INTEGER DEFAULT 550,
            one_year_cost INTEGER DEFAULT 1000
        )
    """)

    admin_env = os.getenv("ADMIN_ID", "5289269584")
    cursor.execute("SELECT COUNT(*) FROM admin_settings")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO admin_settings (one_gigabyte_cost, admin_user) VALUES (1.5, ?)", (admin_env,))

    cursor.execute("SELECT COUNT(*) FROM cost_with_wl")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO cost_with_wl (three_day_cost, one_month_cost, three_month_cost, six_month_cost, one_year_cost) VALUES (20, 200, 500, 1200, 2200)")

    cursor.execute("SELECT COUNT(*) FROM cost_without_wl")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO cost_without_wl (three_day_cost, one_month_cost, three_month_cost, six_month_cost, one_year_cost) VALUES (10, 99, 299, 550, 1000)")

    conn.commit()
    conn.close()


def get_or_create_user(chat_id: str, username: str, referrer_id: str = None) -> dict:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE chat_id = ?", (str(chat_id),))
    row = cursor.fetchone()

    clean_username = (username or "unknown").lstrip("@")

    if row is None:
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO users (chat_id, username, date_registry, referrer_id) VALUES (?, ?, ?, ?) """,
            (str(chat_id), clean_username, now, referrer_id))
        conn.commit()

        cursor.execute("SELECT * FROM users WHERE chat_id = ?", (str(chat_id),))
        row = cursor.fetchone()
    else:
        # Update username if it has changed
        if row['username'] != clean_username and clean_username != "unknown":
            cursor.execute("UPDATE users SET username = ? WHERE chat_id = ?", (clean_username, str(chat_id)))
            conn.commit()
            cursor.execute("SELECT * FROM users WHERE chat_id = ?", (str(chat_id),))
            row = cursor.fetchone()

    conn.close()
    return dict(row)


def find_user(query_str: str) -> dict | None:
    if not query_str:
        return None

    clean_query = str(query_str).strip().lstrip("@")
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE chat_id = ?", (clean_query,))
    row = cursor.fetchone()

    if not row:
        cursor.execute("""
            SELECT * FROM users 
            WHERE LOWER(username) = LOWER(?) OR LOWER(remna_username) = LOWER(?)
        """, (clean_query, clean_query))
        row = cursor.fetchone()

    conn.close()
    return dict(row) if row else None


def save_remna_info(chat_id: str, remna_uuid: str, remna_username: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET remna_uuid = ?, remna_username = ? WHERE chat_id = ?", (remna_uuid, remna_username, str(chat_id)))
    conn.commit()
    conn.close()


def get_user_info(chat_id: str) -> dict | None:
    return find_user(str(chat_id))


def get_all_users() -> list:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT chat_id, username, remna_uuid, remna_username FROM users")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_stats() -> dict:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*), SUM(money_lost) FROM users")
    row = cursor.fetchone()
    conn.close()
    return {
        "total_users": row[0] or 0,
        "total_money": row[1] or 0
    }


def money_insert(chat_id: str, money_spend: float) -> None:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    user = get_or_create_user(str(chat_id), "")

    new_money_lost = (user["money_lost"] or 0) + money_spend
    cursor.execute("UPDATE users SET money_lost = ? WHERE chat_id = ?", (new_money_lost, str(chat_id)))

    conn.commit()
    conn.close()


def get_admin_id() -> str:
    admin_env = os.getenv("ADMIN_ID")
    if admin_env:
        return str(admin_env).strip()
    return str(get_or_update_admin_settings('admin_user', None) or "5289269584")


def has_used_trial(chat_id: str) -> bool:
    """3-day trial can only ever be bought once per user (and only via Stars)."""
    user = find_user(str(chat_id))
    return bool(user and user.get('trial_used'))


def mark_trial_used(chat_id: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET trial_used = 1 WHERE chat_id = ?", (str(chat_id),))
    conn.commit()
    conn.close()


def is_referral_rewarded(chat_id: str) -> bool:
    user = find_user(str(chat_id))
    return bool(user and user.get('ref_rewarded'))


def mark_referral_rewarded(chat_id: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET ref_rewarded = 1 WHERE chat_id = ?", (str(chat_id),))
    conn.commit()
    conn.close()


def set_user_squad(chat_id: str, squad: str) -> None:
    """Keeps the local `squad` cache in sync with Remnawave, so the admin
    panel can show/decide a user's squad without an extra API round trip
    every time, and so a brand-new grant defaults to the squad the admin
    last picked for that user."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET squad = ? WHERE chat_id = ?", (squad, str(chat_id)))
    conn.commit()
    conn.close()


def has_accepted_terms(chat_id: str) -> bool:
    user = find_user(str(chat_id))
    return bool(user and user.get('terms_accepted'))


def set_terms_accepted(chat_id: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET terms_accepted = 1 WHERE chat_id = ?", (str(chat_id),))
    conn.commit()
    conn.close()


def has_join_bonus(chat_id: str) -> bool:
    user = find_user(str(chat_id))
    return bool(user and user.get('ref_join_bonus_given'))


def mark_join_bonus_given(chat_id: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET ref_join_bonus_given = 1 WHERE chat_id = ?", (str(chat_id),))
    conn.commit()
    conn.close()


def has_reminder_sent(chat_id: str, threshold: str) -> bool:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM expiry_reminders_sent WHERE chat_id = ? AND threshold = ?",
        (str(chat_id), threshold),
    )
    row = cursor.fetchone()
    conn.close()
    return row is not None


def mark_reminder_sent(chat_id: str, threshold: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO expiry_reminders_sent (chat_id, threshold, sent_at) VALUES (?, ?, ?)",
        (str(chat_id), threshold, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def clear_reminders(chat_id: str) -> None:
    """Call this whenever a user's subscription is created/extended, so the
    3d/2d/1d/... reminders can fire again for the new expiry date instead of
    staying silenced from the previous subscription period."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM expiry_reminders_sent WHERE chat_id = ?", (str(chat_id),))
    conn.commit()
    conn.close()


def create_ggsel_order(order_id: str, chat_id: str, kind: str, cost: float,
                        squad: str = None, period: str = None, gb_amount: int = None) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ggsel_orders (order_id, chat_id, kind, squad, period, gb_amount, cost, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
    """, (order_id, str(chat_id), kind, squad, period, gb_amount, cost, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_ggsel_order(order_id: str) -> dict | None:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM ggsel_orders WHERE order_id = ?", (order_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def mark_ggsel_order_paid(order_id: str, unique_code: str = None) -> bool:
    """Marks an order as paid, but only if it isn't already - guards against
    a webhook/redirect firing twice and granting the subscription twice."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE ggsel_orders SET status = 'paid', unique_code = ?, completed_at = ?
        WHERE order_id = ? AND status = 'pending'
    """, (unique_code, datetime.now().isoformat(), order_id))
    conn.commit()
    changed = cursor.rowcount > 0
    conn.close()
    return changed


def get_or_update_admin_settings(field: str, value=None):
    ALLOWED_FIELDS = {'one_gigabyte_cost', 'admin_user', 'trial_stars_price', 'rub_per_star'}
    if field not in ALLOWED_FIELDS:
        return None

    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    if value is None:
        cursor.execute(f"SELECT {field} FROM admin_settings LIMIT 1")
        get_field = cursor.fetchone()
        conn.close()
        return get_field[0] if get_field else None

    cursor.execute(f"UPDATE admin_settings SET {field} = ?", (value,))
    conn.commit()
    conn.close()
    return None


def get_or_update_cost(squad: str, field: str, value=None):
    ALLOWED_FIELDS = {'three_day_cost', 'one_month_cost', 'three_month_cost', 'six_month_cost', 'one_year_cost'}
    squad_name = squad.replace('users_', '') if squad.startswith('users_') else squad

    if squad_name not in {'with_wl', 'without_wl'} or field not in ALLOWED_FIELDS:
        return None

    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    if value is None:
        cursor.execute(f"SELECT {field} FROM cost_{squad_name} LIMIT 1")
        get_field = cursor.fetchone()
        conn.close()
        return get_field[0] if get_field else None

    cursor.execute(f"UPDATE cost_{squad_name} SET {field} = ?", (value,))
    conn.commit()
    conn.close()
    return None