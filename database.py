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
    if "is_trial_period" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN is_trial_period INTEGER DEFAULT 0")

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
            one_gigabyte_cost REAL DEFAULT 2.5,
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
        cursor.execute("ALTER TABLE admin_settings ADD COLUMN rub_per_star REAL DEFAULT 2.5")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS platega_orders (
            order_id TEXT PRIMARY KEY,
            chat_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            squad TEXT,
            period TEXT,
            gb_amount INTEGER,
            cost REAL NOT NULL,
            payment_method INTEGER,
            status TEXT NOT NULL DEFAULT 'pending',
            transaction_id TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cost_with_wl (
            three_day_cost INTEGER DEFAULT 20,
            one_month_cost INTEGER DEFAULT 250,
            three_month_cost INTEGER DEFAULT 700,
            six_month_cost INTEGER DEFAULT 1200,
            one_year_cost INTEGER DEFAULT 2200
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cost_without_wl (
            three_day_cost INTEGER DEFAULT 10,
            one_month_cost INTEGER DEFAULT 150,
            three_month_cost INTEGER DEFAULT 400,
            six_month_cost INTEGER DEFAULT 750,
            one_year_cost INTEGER DEFAULT 1300
        )
    """)

    admin_env = os.getenv("ADMIN_ID", "5289269584")
    cursor.execute("SELECT COUNT(*) FROM admin_settings")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO admin_settings (one_gigabyte_cost, admin_user) VALUES (2, ?)", (admin_env,))

    cursor.execute("SELECT COUNT(*) FROM cost_with_wl")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO cost_with_wl (three_day_cost, one_month_cost, three_month_cost, six_month_cost, one_year_cost) VALUES (20, 250, 700, 1200, 2200)")

    cursor.execute("SELECT COUNT(*) FROM cost_without_wl")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO cost_without_wl (three_day_cost, one_month_cost, three_month_cost, six_month_cost, one_year_cost) VALUES (10, 150, 400, 750, 1300)")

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


def is_trial_period(chat_id: str) -> bool:
    user = find_user(str(chat_id))
    return bool(user and user.get('is_trial_period'))


def mark_is_trial(chat_id: str, value: bool) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_trial_period = ? WHERE chat_id = ?", (1 if value else 0, str(chat_id)))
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
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM expiry_reminders_sent WHERE chat_id = ?", (str(chat_id),))
    conn.commit()
    conn.close()


def create_platega_order(order_id: str, chat_id: str, kind: str, cost: float, payment_method: int = None,
                          squad: str = None, period: str = None, gb_amount: int = None) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO platega_orders (order_id, chat_id, kind, squad, period, gb_amount, cost, payment_method, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
    """, (order_id, str(chat_id), kind, squad, period, gb_amount, cost, payment_method, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_platega_order(order_id: str) -> dict | None:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM platega_orders WHERE order_id = ?", (order_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def set_platega_transaction(order_id: str, transaction_id: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE platega_orders SET transaction_id = ? WHERE order_id = ?", (transaction_id, order_id))
    conn.commit()
    conn.close()


def mark_platega_order_paid(order_id: str, transaction_id: str = None) -> bool:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE platega_orders SET status = 'paid', transaction_id = COALESCE(?, transaction_id), completed_at = ?
        WHERE order_id = ? AND status = 'pending'
    """, (transaction_id, datetime.now().isoformat(), order_id))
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