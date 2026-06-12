import database as db
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters
)

ADMIN_CHAT_ID = db

# Состояния для ConversationHandler
CHOOSE_TOPIC, ENTER_TEXT, ADMIN_REPLY_STATE = range(3)

async def support_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):

    keyboard = [
        [InlineKeyboardButton("➕ Создать обращение", callback_data="create_ticket")],
        [InlineKeyboardButton("📁 Список обращений", callback_data="list_tickets")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    text = "⚙️ **Центр поддержки**\n\nЗдесь вы можете создать тикет для решения проблемы или посмотреть старые обращения."

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(text, reply_markup=reply_markup, parse_mode="HTML")
    else:
        await update.message.answer(text, reply_markup=reply_markup, parse_mode="HTML")


# --- СЦЕНАРИЙ: СОЗДАНИЕ ТИКЕТА ---

async def start_create_ticket(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📝 **Шаг 1/2**: Напишите тему вашего обращения.\n_Например: Не работает на iPhone, Проблема с оплатой_")
    return CHOOSE_TOPIC


async def handle_topic(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['ticket_topic'] = update.message.text
    await update.message.answer("💬 **Шаг 2/2**: Опишите вашу ситуацию во всех подробностях:")
    return ENTER_TEXT


async def handle_ticket_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    topic = context.user_data.get('ticket_topic')
    text = update.message.text
    now = datetime.now().strftime("%d.%m.%Y %H:%M")

    # Сохраняем в БД
    conn = sqlite3.connect("tickets.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO tickets (user_id, username, topic, created_at) VALUES (?, ?, ?, ?)",
                   (user.id, user.username, topic, now))
    ticket_id = cursor.lastrowid
    cursor.execute("INSERT INTO messages (ticket_id, sender, text, sent_at) VALUES (?, 'USER', ?, ?)",
                   (ticket_id, text, now))
    conn.commit()
    conn.close()

    await update.message.answer(f"✅ **Обращение №{ticket_id} создано!**\nАдминистрация уже уведомлена. Ожидайте ответ.")

    # Отправляем алерт админу
    await context.bot.send_message(
        chat_id=ADMIN_CHAT_ID,
        text=f"🚨 **Новый тикет №{ticket_id}!**\n**От:** @{user.username}\n**Тема:** {topic}\n\n**Суть:** {text}"
    )
    return ConversationHandler.END


# --- ПРОСМОТР СПИСКА ТИКЕТОВ ЮЗЕРОМ ---

async def list_tickets(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id

    conn = sqlite3.connect("tickets.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, topic, status FROM tickets WHERE user_id = ? AND status != 'ARCHIVED'", (user_id,))
    user_tickets = cursor.fetchall()
    conn.close()

    keyboard = []
    if not user_tickets:
        text = "📭 У вас пока нет активных обращений."
    else:
        text = "📋 **Ваши обращения:**\n Нажмите на любое, чтобы открыть историю."
        for t_id, topic, status in user_tickets:
            status_emoji = "🟢" if status == "OPEN" else "🟡"
            keyboard.append([InlineKeyboardButton(f"{status_emoji} №{t_id}: {topic}", callback_data=f"view_{t_id}")])

    keyboard.append([InlineKeyboardButton("⬅️ Назад", callback_data="support_main")])

    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")


async def view_ticket_details(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает переписку внутри тикета"""
    query = update.callback_query
    await query.answer()
    ticket_id = int(query.data.split("_")[1])

    conn = sqlite3.connect("tickets.db")
    cursor = conn.cursor()
    cursor.execute("SELECT topic, status, created_at FROM tickets WHERE id = ?", (ticket_id,))
    ticket = cursor.fetchone()

    cursor.execute("SELECT sender, text, sent_at FROM messages WHERE ticket_id = ?", (ticket_id,))
    history = cursor.fetchall()
    conn.close()

    if not ticket:
        return

    topic, status, created_at = ticket

    # Рендерим историю диалога по твоей схеме
    history_text = f"📋 **Обращение №{ticket_id}** от {created_at}\n**Тема:** {topic}\n**Статус:** {status}\n"
    history_text += "⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"

    for sender, text, sent_at in history:
        prefix = "👤 **Вы**" if sender == "USER" else "👑 **Админ**"
        history_text += f"{prefix} [{sent_at}]:\n{text}\n\n"

    keyboard = [
        [InlineKeyboardButton("💬 Написать сообщение", callback_data=f"reply_{ticket_id}")],
        [InlineKeyboardButton("📁 В архив", callback_data=f"archive_{ticket_id}")],
        [InlineKeyboardButton("⬅️ К списку", callback_data="list_tickets")]
    ]

    await query.edit_message_text(history_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")


# --- ОСТАЛЬНЫЕ ХЭНДЛЕРЫ АРХИВА И ОТВЕТОВ ---

async def archive_ticket(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    ticket_id = int(query.data.split("_")[1])

    conn = sqlite3.connect("tickets.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE tickets STATUS = 'ARCHIVED' WHERE id = ?", (ticket_id,))
    conn.commit()
    conn.close()

    await query.edit_message_text("📥 Обращение отправлено в архив.",
                                  reply_markup=InlineKeyboardMarkup(
                                      [[InlineKeyboardButton("⬅️ К списку", callback_data="list_tickets")]]))


# Функция сборки всех обработчиков саппорта для подключения в main.py
def get_support_handlers():
    ticket_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_create_ticket, pattern="^create_ticket$")],
        states={
            CHOOSE_TOPIC: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_topic)],
            ENTER_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_ticket_text)]
        },
        fallbacks=[CommandHandler("cancel", support_menu)]
    )

    return [
        CommandHandler("support", support_menu),
        CallbackQueryHandler(support_menu, pattern="^support_main$"),
        CallbackQueryHandler(list_tickets, pattern="^list_tickets$"),
        CallbackQueryHandler(view_ticket_details, pattern="^view_\\d+$"),
        CallbackQueryHandler(archive_ticket, pattern="^archive_\\d+$"),
        ticket_conv
    ]