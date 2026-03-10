import asyncio
import os
import sqlite3
import time
from datetime import datetime
from telethon import TelegramClient, functions, types
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
import logging

# ========== НАСТРОЙКИ ==========
BOT_TOKEN = "8707732504:AAFo57Wgjd7d1Gap37Cht0951c69pkSkmPs"
API_ID = 33437140
API_HASH = "0bf22b651d26f3ce5de389c08161fab1"
ADMIN_ID = 5437842780
SUPPORT_LINK = "https://t.me/yswkm"

# ВАЖНО: Путь для хостинга (относительный)
# Создай папку 'sessions' там же, где лежит bot.py
SESSIONS_PATH = "/storage/emulated/0/BotSnos/session"
# ================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# База данных
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "users.db")
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''CREATE TABLE IF NOT EXISTS users
                  (user_id INTEGER PRIMARY KEY, 
                   username TEXT,
                   subscription_end INTEGER,
                   frozen_count INTEGER DEFAULT 0)''')
conn.commit()

class Database:
    @staticmethod
    def check_sub(user_id):
        cursor.execute("SELECT subscription_end FROM users WHERE user_id=?", (user_id,))
        res = cursor.fetchone()
        return res and res[0] and res[0] > int(time.time())
    
    @staticmethod
    def set_sub(user_id, days):
        cursor.execute("UPDATE users SET subscription_end=? WHERE user_id=?", 
                      (int(time.time()) + days*86400, user_id))
        conn.commit()
    
    @staticmethod
    def add_user(user_id, username):
        cursor.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username))
        conn.commit()
    
    @staticmethod
    def get_stats(user_id):
        cursor.execute("SELECT subscription_end, frozen_count FROM users WHERE user_id=?", (user_id,))
        return cursor.fetchone()
    
    @staticmethod
    def inc_frozen(user_id):
        cursor.execute("UPDATE users SET frozen_count = frozen_count + 1 WHERE user_id=?", (user_id,))
        conn.commit()

# Загрузка сессий
def load_sessions():
    print(f"🔍 Поиск сессий в: {SESSIONS_PATH}")
    
    # Создаём папку, если её нет
    if not os.path.exists(SESSIONS_PATH):
        os.makedirs(SESSIONS_PATH)
        print(f"📁 Создана папка: {SESSIONS_PATH}")
        print(f"⚠️ Положи .session файлы в эту папку")
        return []
    
    sessions = []
    try:
        files = os.listdir(SESSIONS_PATH)
        print(f"📂 Найдено файлов: {len(files)}")
        
        for f in files:
            if f.endswith('.session'):
                session_path = os.path.join(SESSIONS_PATH, f.replace('.session', ''))
                sessions.append({
                    'name': f.replace('.session', ''),
                    'path': session_path
                })
                print(f"   ✅ {f}")
        
        print(f"✅ Загружено сессий: {len(sessions)}")
    except Exception as e:
        print(f"❌ Ошибка: {e}")
    
    return sessions

# Загружаем сессии при старте
SESSIONS = load_sessions()

# Функция заморозки
async def freeze_target(target, user_id, message):
    if not SESSIONS:
        await message.reply_text("❌ Нет сессий для заморозки")
        return
    
    msg = await message.reply_text(f"❄️ Начинаю заморозку @{target}\nПрогресс: 0/{len(SESSIONS)}")
    success = 0
    
    for i, session in enumerate(SESSIONS):
        try:
            client = TelegramClient(session['path'], API_ID, API_HASH)
            await client.connect()
            
            if await client.is_user_authorized():
                try:
                    entity = await client.get_input_entity(target)
                    await client(functions.messages.ReportRequest(
                        peer=entity,
                        id=[],
                        reason=types.InputReportReasonSpam()
                    ))
                    success += 1
                    print(f"✅ {session['name']} - репорт отправлен")
                except Exception as e:
                    print(f"❌ {session['name']} - ошибка: {e}")
            else:
                print(f"⚠️ {session['name']} - не авторизована")
            
            await client.disconnect()
            
            if (i+1) % 5 == 0 or i+1 == len(SESSIONS):
                await msg.edit_text(f"❄️ Заморозка @{target}\nПрогресс: {i+1}/{len(SESSIONS)}\n✅ Успешно: {success}")
            
            await asyncio.sleep(1.5)
        except Exception as e:
            print(f"❌ Ошибка с {session['name']}: {e}")
            continue
    
    await msg.edit_text(f"✅ Заморозка завершена!\nЦель: @{target}\nУспешно: {success}/{len(SESSIONS)}")
    Database.inc_frozen(user_id)

# Команда старт
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    Database.add_user(user.id, user.username)
    
    keyboard = [
        [InlineKeyboardButton("❄️ Морозить", callback_data='freeze')],
        [InlineKeyboardButton("👤 Профиль", callback_data='profile')],
        [InlineKeyboardButton("📩 Поддержка", callback_data='support')]
    ]
    
    # Показываем статус сессий
    status = f"✅ {len(SESSIONS)} сессий" if SESSIONS else "❌ Нет сессий"
    
    await update.message.reply_text(
        f"❄️ *Freezer Bot*\nСтатус: {status}\n\nВыбери действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='Markdown'
    )

# Обработка кнопок
async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == 'freeze':
        # Проверка подписки
        if not Database.check_sub(query.from_user.id) and query.from_user.id != ADMIN_ID:
            await query.edit_message_text(
                "❌ *Нет подписки*\n\nОбратись к @yswkm",
                parse_mode='Markdown'
            )
            return
        
        if not SESSIONS:
            await query.edit_message_text("❌ Сессии не загружены")
            return
        
        context.user_data['waiting'] = True
        await query.edit_message_text("❄️ Введи юзернейм цели (без @):")
    
    elif query.data == 'profile':
        stats = Database.get_stats(query.from_user.id)
        if stats:
            sub_end, frozen = stats
            if sub_end and sub_end > int(time.time()):
                days = (sub_end - int(time.time())) // 86400
                sub = f"✅ Активна (осталось {days} дн.)"
            else:
                sub = "❌ Нет подписки"
            
            await query.edit_message_text(
                f"👤 *Профиль*\n\n"
                f"Подписка: {sub}\n"
                f"Заморожено: {frozen}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Назад", callback_data='back')]]),
                parse_mode='Markdown'
            )
        else:
            await query.edit_message_text("❌ Ошибка профиля")
    
    elif query.data == 'support':
        keyboard = [[InlineKeyboardButton("📩 Написать", url=SUPPORT_LINK)]]
        await query.edit_message_text(
            "📩 *Поддержка*\n\nПо всем вопросам:",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode='Markdown'
        )
    
    elif query.data == 'back':
        keyboard = [
            [InlineKeyboardButton("❄️ Морозить", callback_data='freeze')],
            [InlineKeyboardButton("👤 Профиль", callback_data='profile')],
            [InlineKeyboardButton("📩 Поддержка", callback_data='support')]
        ]
        await query.edit_message_text(
            f"❄️ *Главное меню*\n\nСессий: {len(SESSIONS)}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode='Markdown'
        )

# Ввод цели
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('waiting'):
        context.user_data['waiting'] = False
        target = update.message.text.strip().replace('@', '')
        if target:
            await freeze_target(target, update.effective_user.id, update.message)
        else:
            await update.message.reply_text("❌ Неверный юзернейм")

# Админ команда выдачи подписки
async def give(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("❌ Нет прав")
        return
    
    try:
        user_id = int(context.args[0])
        days = int(context.args[1])
        Database.set_sub(user_id, days)
        await update.message.reply_text(f"✅ Подписка выдана на {days} дней")
        
        try:
            await context.bot.send_message(
                user_id,
                f"✅ *Подписка активирована!*\n\nСрок: {days} дней",
                parse_mode='Markdown'
            )
        except:
            pass
    except:
        await update.message.reply_text("❌ Используй: /give ID дни")

# Команда проверки сессий
async def check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    
    text = f"📁 *Проверка сессий*\n\n"
    text += f"Путь: `{SESSIONS_PATH}`\n"
    text += f"Папка существует: {'✅' if os.path.exists(SESSIONS_PATH) else '❌'}\n"
    text += f"Сессий загружено: {len(SESSIONS)}\n\n"
    
    if os.path.exists(SESSIONS_PATH):
        files = os.listdir(SESSIONS_PATH)
        text += f"Файлы в папке ({len(files)}):\n"
        for f in files[:10]:  # Показываем первые 10
            text += f"• {f}\n"
    
    await update.message.reply_text(text, parse_mode='Markdown')

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("give", give))
    app.add_handler(CommandHandler("check", check))  # Проверка сессий для админа
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    
    print("✅ Бот запущен!")
    print(f"📁 Путь к сессиям: {SESSIONS_PATH}")
    print(f"📊 Сессий загружено: {len(SESSIONS)}")
    
    app.run_polling()

if __name__ == '__main__':
    main()