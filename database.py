import os
from datetime import datetime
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
        date_registry TEXT NOT NULL
        )
        """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
        support_user TEXT NOT NULL,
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
    """)

    cursor.execute("""
            CREATE TABLE IF NOT EXISTS cost_without_wl (
            three_day_cost INTEGER DEFAULT 10,
            one_month_cost INTEGER DEFAULT 99,
            three_month_cost INTEGER DEFAULT 299,
            six_month_cost INTEGER DEFAULT 550,
            one_year_cost INTEGER DEFAULT 1000
        """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        topic TEXT NOT NULL,
        status TEXT DEFAULT "OPEN",
        created_at TEXT NOT NULL
        )
                    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL,
        sender TEXT NOT NULL,
        text TEXT NOT NULL,
        sent_at TEXT NOT NULL
        )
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
        now = datetime.now().isoformat()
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

    cursor.execute("""
        UPDATE users set (money_lost, money_this_month) VALUES (?, ?) """,(new_money_lost, new_money_this_month))

    conn.commit()
    conn.close()

def update_admin_settings(field: str, value) -> None:
    ALLOWED_FIELDS = {
        'three_day_cost', 'one_month_cost',
        'three_month_cost', 'six_month_cost', 'one_year_cost',
        'one_gigabyte_cost', 'support_user', 'admin_user'
    }

    if field not in ALLOWED_FIELDS:
        print(f"ERROR: НЕДОПУСТИМОЕ ПОЛЕ: {field}")
        return

    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()
    cursor.execute(f"""UPDATE admin_settings SET {field} = ?""", (value,))
    conn.commit()
    conn.close()

def create_user_ticket(chat_id: str, topic: str, text: str) -> None:
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()

    now = datetime.now().strftime("%d.%m.%Y %H:%M")

    cursor.execute("""INSERT INTO tickets (user_id, topic, created_at) VALUES (?, ?, ?)""", (chat_id, topic, now))
    ticket_id = cursor.lastrowid
    cursor.execute("""INSERT INTO messages (ticket_id, sender, text, sent_at) VALUES (?, 'USER', ?, ?)""", (ticket_id, text, now))

    conn.commit()
    conn.close()

def list_tickets(chat_id: str) -> list:
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()

    cursor.execute("""SELECT id, topic, status FROM tickets WHERE user_id = ? AND status != 'ARCHIVED'""", (chat_id,))
    user_tickets = cursor.fetchall()

    conn.commit()
    conn.close()
    return user_tickets

def view_ticket(ticket_id: int):
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()

    cursor.execute("""SELECT topic, status, created_at FROM tickets WHERE id = ?""", (ticket_id,))
    ticket = cursor.fetchone()

    if not ticket:
        return

    cursor.execute("""SELECT sender, text, sent_at FROM messages WHERE ticket_id = ?""", (ticket_id,))
    history = cursor.fetchall()
    conn.commit()
    conn.close()

def archive_ticket(ticket_id: int):
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()
    cursor.execute("UPDATE tickets STATUS = 'ARCHIVED' WHERE id = ?", (ticket_id,))
    conn.commit()
    conn.close()
