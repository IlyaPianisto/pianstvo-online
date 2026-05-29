import os
import datetime
import sqlite3
from dotenv import load_dotenv

load_dotenv()

DB_FILE = os.getenv("DB_FILE")

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
        chat_id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        money_lost INTEGER DEFAULT 0,
        money_this_month INTEGER DEFAULT 0,
        date_registry TEXT NOT NULL,
        )
        """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
        three_day_cost INTEGER DEFAULT 20,
        one_week_cost INTEGER DEFAULT 50,
        two_week_cost INTEGER DEFAULT 100,
        one_month_cost INTEGER DEFAULT 200,
        three_month_cost INTEGER DEFAULT 500,
        six_month_cost INTEGER DEFAULT 1200,
        one_year_cost INTEGER DEFAULT 2200,
        one_gigabyte_cost INTEGER DEFAULT 1.5,
        support_user TEXT NOT NULL,
        admin_user TEXT NOT NULL DEFAULT "5289269584",
                   """)

    conn.commit()
    conn.close()

def get_or_create_user(chat_id: str, username: str) -> dict:
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,))
    row = cursor.fetchone()

    if row is None:
        now = datetime.datetime.now().isoformat()
        cursor.execute("""
            INSERT INTO users (chat_id, username, date_registry) VALUES (?, ?, ?) """, (chat_id, username, now))
        conn.commit()

        cursor.execute(" SELECT * FROM users WHERE chat_id = ? ", (chat_id,))
        row = cursor.fetchone()

    conn.close()
    return dict(row)

def money_insert(chat_id: str, money_spend: int) -> None:
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    user = get_or_create_user(chat_id, "")

    old_money_lost = user["money_lost"]
    old_money_this_month = user["money_this_month"]

    new_money_lost = old_money_lost + money_spend
    new_money_this_month = old_money_this_month + money_spend

    conn.execute("""
        UPDATE INTO users (money_lost, money_this_month) VALUES (?, ?) """,(new_money_lost, new_money_this_month))

    conn.commit()
    conn.close()

def update_admin_settings(field: str, value) -> None:
    ALLOWED_FIELDS = {
        'three_day_cost', 'one_week_cost', 'two_week_cost', 'one_month_cost',
        'three_month_cost', 'six_month_cost', 'one_year_cost',
        'one_gigabyte_cost', 'support_user', 'admin_user'
    }

    if field not in ALLOWED_FIELDS:
        print(f"ERROR: НЕДОПУСТИМОЕ ПОЛЕ: {field}")
        return

    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()
    cursor.execute(f"""UPDATE admin_settings SET {field} = ?""", (value))
    conn.commit()
    conn.close()

