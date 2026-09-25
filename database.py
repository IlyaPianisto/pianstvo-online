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

    # Миграция существующих баз данных при необходимости
    cursor.execute("PRAGMA table_info(users)")
    columns = [col[1] for col in cursor.fetchall()]
    if "remna_uuid" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN remna_uuid TEXT")
    if "remna_username" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN remna_username TEXT")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
            one_gigabyte_cost REAL DEFAULT 1.5,
            admin_user TEXT NOT NULL DEFAULT "5289269584"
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

    if row is None:
        now = datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO users (chat_id, username, date_registry, referrer_id) VALUES (?, ?, ?, ?) """,
            (str(chat_id), username or "unknown", now, referrer_id))
        conn.commit()

        cursor.execute("SELECT * FROM users WHERE chat_id = ?", (str(chat_id),))
        row = cursor.fetchone()

    conn.close()
    return dict(row)

def save_remna_info(chat_id: str, remna_uuid: str, remna_username: str) -> None:
    """Сохраняет UUID и логинRemnawave в БД для пользователя."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET remna_uuid = ?, remna_username = ? WHERE chat_id = ?", (remna_uuid, remna_username, str(chat_id)))
    conn.commit()
    conn.close()

def get_user_info(chat_id: str) -> dict | None:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE chat_id = ?", (str(chat_id),))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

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

def money_insert(chat_id: str, money_spend: int) -> None:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    user = get_or_create_user(str(chat_id), "")

    new_money_lost = user["money_lost"] + money_spend
    cursor.execute("UPDATE users SET money_lost = ? WHERE chat_id = ?", (new_money_lost, str(chat_id)))

    conn.commit()
    conn.close()

def get_admin_id() -> str:
    """Возвращает Admin ID из .env или БД"""
    admin_env = os.getenv("ADMIN_ID")
    if admin_env:
        return str(admin_env).strip()
    return get_or_update_admin_settings('admin_user', None) or "5289269584"

def get_or_update_admin_settings(field: str, value=None):
    ALLOWED_FIELDS = {'one_gigabyte_cost', 'admin_user'}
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

    cursor.execute(f"UPDATE cost_{squad_name} SET {field} = ?", (value, ))
    conn.commit()
    conn.close()
    return None