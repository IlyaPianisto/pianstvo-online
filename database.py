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
        date_registry TEXT NOT NULL
        )
        """)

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
        one_year_cost INTEGER DEFAULT 2200 )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cost_without_wl (
        three_day_cost INTEGER DEFAULT 10,
        one_month_cost INTEGER DEFAULT 99,
        three_month_cost INTEGER DEFAULT 299,
        six_month_cost INTEGER DEFAULT 550,
        one_year_cost INTEGER DEFAULT 1000 )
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

    new_money_lost = old_money_lost + money_spend

    cursor.execute("""
        UPDATE users SET money_lost = ? WHERE chat_id = ?""", (new_money_lost, chat_id))

    conn.commit()
    conn.close()

def get_or_update_admin_settings(field: str, value):
    ALLOWED_FIELDS = {
        'one_gigabyte_cost', 'admin_user'
    }

    if field not in ALLOWED_FIELDS:
        print(f"ERROR: НЕДОПУСТИМОЕ ПОЛЕ: {field}")
        return

    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()

    if value is None:
        cursor.execute(f"""SELECT {field} FROM admin_settings """)
        get_field = cursor.fetchone()
        conn.commit()
        conn.close()
        return get_field[0] if get_field else None

    cursor.execute(f"""UPDATE admin_settings SET {field} = ?""", (value,))
    conn.commit()
    conn.close()

    return None

def get_or_update_cost(squad: str, field: str, value):
    ALLOWED_FIELDS = {
        'three_day_cost', 'one_month_cost',
        'three_month_cost', 'six_month_cost', 'one_year_cost',
    }

    squads = {
        'with_wl', 'without_wl',
    }

    if squad not in squads:
        print(f"ERROR: НЕСУЩЕСТВУЮЩИЙ СКВАД: {squad}")
        return None

    if field not in ALLOWED_FIELDS:
        print(f"ERROR: НЕДОПУСТИМОЕ ПОЛЕ: {field}")
        return None

    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()

    if value is None:
        cursor.execute(f"""SELECT {field} FROM cost_{squad} """)
        get_field = cursor.fetchone()
        conn.commit()
        conn.close()
        return get_field[0] if get_field else None

    cursor.execute(f"""UPDATE cost_{squad} SET {field} = ?""", (value,))
    conn.commit()
    conn.close()
    return None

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

def add_message_to_ticket(ticket_id: int, sender: str, text: str) -> str | None:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    now = datetime.now().strftime("%d.%m.%Y %H:%M")

    cursor.execute("""INSERT INTO messages (ticket_id, sender, text, sent_at) VALUES (?, ?, ?, ?)""", (ticket_id, sender, text, now))

    new_status = "IN_PROGRESS" if sender == "ADMIN" else "OPEN"

    cursor.execute("UPDATE tickets SET status = ? WHERE id = ?", (new_status, ticket_id))

    cursor.execute("SELECT user_id FROM tickets WHERE id = ?", (ticket_id,))
    row = cursor.fetchone()
    conn.commit()
    conn.close()
    return row[0] if row else None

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
    return ticket, history

def archive_ticket(ticket_id: int):
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""PRAGMA foreign_keys = ON""")
    cursor = conn.cursor()
    cursor.execute("UPDATE tickets SET STATUS = 'ARCHIVED' WHERE id = ?", (ticket_id,))
    conn.commit()
    conn.close()
