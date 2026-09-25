import database as db
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters
)

# Состояния
CHOOSE_TOPIC, ENTER_TEXT = range(2)
ADMIN_REPLY_TEXT = 3


def kb_support_menu():
    kb = [
        [InlineKeyboardButton("Создать обращение", callback_data="support:create_ticket")],
        [InlineKeyboardButton("Список обращений", callback_data="support:list_tickets")],
        [InlineKeyboardButton('<- Назад', callback_data="menu:main")]
    ]
    return InlineKeyboardMarkup(kb)


async def support_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = "⚙️ **Центр поддержки**\n\nЗдесь вы можете создать обращение для решения проблемы или посмотреть старые."

    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=kb_support_menu(), parse_mode="Markdown")
    else:
        await update.message.reply_text(text, reply_markup=kb_support_menu(), parse_mode="Markdown")


async def start_create_ticket(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📝 **Шаг 1/2**: Напишите тему вашего обращения.\n_Например: Проблема с подключением, Вопрос по оплате_",
        parse_mode="Markdown"
    )
    return CHOOSE_TOPIC


async def handle_topic(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['ticket_topic'] = update.message.text
    await update.message.reply_text(
        "💬 **Шаг 2/2**: Опишите вашу ситуацию во всех подробностях. Пришлите текст:",
        parse_mode="Markdown"
    )
    return ENTER_TEXT


async def handle_ticket_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    topic = context.user_data.get('ticket_topic')
    text = update.message.text

    # Создаем тикет через database.py
    db.create_user_ticket(str(user.id), topic, text)

    await update.message.reply_text(
        "✅ **Обращение создано!**\nАдминистрация уже уведомлена. Ожидайте ответ.",
        reply_markup=kb_support_menu(),
        parse_mode="Markdown"
    )

    # Алерт админу
    admin_id = db.get_or_update_admin_settings('admin_user', None)
    if admin_id:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=f"🚨 **Новый тикет!**\nОт: @{user.username} ({user.id})\nТема: {topic}\n\nТекст: {text}",
                parse_mode="Markdown"
            )
        except:
            pass  # Админ не запустил бота

    return ConversationHandler.END


async def cancel_support(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await support_menu(update, context)
    return ConversationHandler.END


async def list_tickets(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = str(update.effective_user.id)

    tickets = db.list_tickets(user_id)

    keyboard = []
    if not tickets:
        text = "📭 У вас пока нет активных обращений."
    else:
        text = "📋 **Ваши обращения:**\nНажмите на любое, чтобы открыть историю."
        for t_id, topic, status in tickets:
            status_emoji = "🟢" if status == "OPEN" else ("🟡" if status == "IN_PROGRESS" else "🔴")
            keyboard.append(
                [InlineKeyboardButton(f"{status_emoji} №{t_id}: {topic}", callback_data=f"support:view_{t_id}")])

    keyboard.append([InlineKeyboardButton("<- Назад", callback_data="menu:tech_support")])
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")


async def view_ticket(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    ticket_id = int(query.data.split("_")[1])

    data = db.view_ticket(ticket_id)
    if not data:
        await query.answer("Тикет не найден!", show_alert=True)
        return

    ticket, history = data
    topic, status, created_at = ticket

    history_text = f"📋 **Обращение №{ticket_id}** от {created_at}\n**Тема:** {topic}\n**Статус:** {status}\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"

    for sender, text, sent_at in history:
        prefix = "👤 **Вы**" if sender == "USER" else "👑 **Админ**"
        history_text += f"{prefix} [{sent_at}]:\n{text}\n\n"

    keyboard = [
        [InlineKeyboardButton("💬 Написать сообщение", callback_data=f"support:reply_{ticket_id}")],
        [InlineKeyboardButton("📁 В архив", callback_data=f"support:archive_{ticket_id}")],
        [InlineKeyboardButton("<- Назад", callback_data="support:list_tickets")]
    ]

    await query.edit_message_text(history_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")


async def archive_ticket(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    ticket_id = int(query.data.split("_")[1])
    db.archive_ticket(ticket_id)
    await query.answer("Обращение перенесено в архив!")
    await list_tickets(update, context)


# Обработчик ответов юзера внутри тикета
async def start_reply_ticket(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    ticket_id = int(query.data.split("_")[1])
    context.user_data['reply_ticket_id'] = ticket_id
    await query.answer()
    await query.edit_message_text("Введите ваше сообщение (или нажмите /cancel для отмены):")
    return CHOOSE_TOPIC  # Переиспользуем стейт


async def handle_reply_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    ticket_id = context.user_data.get('reply_ticket_id')
    text = update.message.text

    db.add_message_to_ticket(ticket_id, "USER", text)
    await update.message.reply_text("✅ Сообщение добавлено в тикет!")

    admin_id = db.get_or_update_admin_settings('admin_user', None)
    if admin_id:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=f"📨 **Новое сообщение в тикете №{ticket_id}**:\n{text}",
                parse_mode="Markdown"
            )
        except:
            pass

    return ConversationHandler.END


def get_support_conv_handler():
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_create_ticket, pattern="^support:create_ticket$"),
            CallbackQueryHandler(start_reply_ticket, pattern="^support:reply_\\d+$")
        ],
        states={
            CHOOSE_TOPIC: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_topic)],
            ENTER_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_ticket_text)]
        },
        fallbacks=[CommandHandler("cancel", cancel_support)]
    )