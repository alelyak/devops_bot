import logging
import re
import os
from dotenv import load_dotenv
import paramiko
import psycopg2
from psycopg2 import pool
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Updater,
    CommandHandler,
    MessageHandler,
    Filters,
    ConversationHandler,
    CallbackQueryHandler
)

# 1. Загружаем переменные из .env
load_dotenv()
TOKEN = os.getenv('TOKEN')
RM_HOST = os.getenv('RM_HOST')
RM_PORT = int(os.getenv('RM_PORT', 22))
RM_USER = os.getenv('RM_USER')
RM_PASSWORD = os.getenv('RM_PASSWORD')

DB_USER = os.getenv('DB_USER', 'postgres')
DB_PASSWORD = os.getenv('DB_PASSWORD', 'postgres')
DB_HOST = os.getenv('DB_HOST', 'db')
DB_PORT = int(os.getenv('DB_PORT', 5432))
DB_DATABASE = os.getenv('DB_DATABASE', 'db_customers')

# 2. Настройка логирования
logging.basicConfig(
    filename='bot.log',
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# 3. Состояния для ConversationHandler
WAIT_EMAIL_TEXT = 1
WAIT_PHONE_TEXT = 2
WAIT_PASSWORD = 3
WAIT_PACKAGE_NAME = 4

# БАЗА ДАННЫХ


class Database:
    def __init__(self):
        self.pool = None

    def connect(self):
        """Создание пула соединений с БД"""
        try:
            self.pool = psycopg2.pool.SimpleConnectionPool(
                1, 20,
                user=DB_USER,
                password=DB_PASSWORD,
                host=DB_HOST,
                port=DB_PORT,
                database=DB_DATABASE
            )
            logger.info(f"✅ Пул соединений с БД создан (host={DB_HOST})")
            return True
        except Exception as e:
            logger.error(f"❌ Ошибка подключения к БД: {e}")
            return False

    def get_emails(self):
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, email, created_at FROM emails ORDER BY id")
            rows = cursor.fetchall()
            cursor.close()
            self.pool.putconn(conn)
            return rows
        except Exception as e:
            logger.error(f"Ошибка получения email: {e}")
            return []

    def get_phone_numbers(self):
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, phone_number, created_at FROM phone_numbers ORDER BY id")
            rows = cursor.fetchall()
            cursor.close()
            self.pool.putconn(conn)
            return rows
        except Exception as e:
            logger.error(f"Ошибка получения телефонов: {e}")
            return []

    def insert_email(self, email):
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO emails (email) VALUES (%s) ON CONFLICT (email) DO NOTHING RETURNING id",
                (email,)
            )
            result = cursor.fetchone()
            conn.commit()
            cursor.close()
            self.pool.putconn(conn)
            return result is not None
        except Exception as e:
            logger.error(f"Ошибка добавления email: {e}")
            return False

    def insert_phone(self, phone):
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO phone_numbers (phone_number) VALUES (%s) ON CONFLICT (phone_number) DO NOTHING RETURNING id",
                (phone,)
            )
            result = cursor.fetchone()
            conn.commit()
            cursor.close()
            self.pool.putconn(conn)
            return result is not None
        except Exception as e:
            logger.error(f"Ошибка добавления телефона: {e}")
            return False

    def email_exists(self, email):
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM emails WHERE email = %s", (email,))
            result = cursor.fetchone()
            cursor.close()
            self.pool.putconn(conn)
            return result is not None
        except:
            return False

    def phone_exists(self, phone):
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM phone_numbers WHERE phone_number = %s", (phone,))
            result = cursor.fetchone()
            cursor.close()
            self.pool.putconn(conn)
            return result is not None
        except:
            return False


db = Database()

# SSH


def ssh_execute(command):
    """Выполнение команды по SSH на VM3 (мониторинг)"""
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            hostname=RM_HOST,
            port=RM_PORT,
            username=RM_USER,
            password=RM_PASSWORD,
            timeout=10
        )
        stdin, stdout, stderr = client.exec_command(command, timeout=30)
        output = stdout.read().decode('utf-8', errors='ignore')
        error = stderr.read().decode('utf-8', errors='ignore')
        client.close()

        if error and 'WARNING' not in error:
            logger.warning(f"SSH warning: {error}")

        return output.strip() if output else "Нет данных"
    except Exception as e:
        logger.error(f"SSH error: {e}")
        return f"❌ Ошибка подключения: {e}"

# БАЗОВЫЕ КОМАНДЫ


def start(update: Update, context):
    user = update.effective_user
    logger.info(f"Пользователь {user.id} запустил бота")

    message = (
        f"🤖 <b>Многофункциональный бот (Docker)</b>\n\n"
        f"👋 Привет, {user.first_name}!\n\n"
        f"<b>🔍 Анализ текста:</b>\n"
        f"/find_email - Найти и сохранить email\n"
        f"/find_phone_number - Найти и сохранить телефоны\n"
        f"/verify_password - Проверить сложность пароля\n\n"
        f"<b>🗄️ База данных:</b>\n"
        f"/get_emails - Все email из БД\n"
        f"/get_phone_numbers - Все телефоны из БД\n"
        f"/get_repl_logs - Логи репликации\n\n"
        f"<b>📊 Мониторинг Linux (VM3):</b>\n"
        f"/get_release - Релиз системы\n"
        f"/get_uname - Информация о системе\n"
        f"/get_uptime - Время работы\n"
        f"/get_df - Файловая система\n"
        f"/get_free - Оперативная память\n"
        f"/get_mpstat - Производительность CPU\n"
        f"/get_w - Активные пользователи\n"
        f"/get_auths - Последние входы\n"
        f"/get_critical - Критические события\n"
        f"/get_ps - Процессы\n"
        f"/get_ss - Сетевые порты\n"
        f"/get_apt_list - Пакеты\n"
        f"/get_services - Сервисы\n\n"
        f"📝 Логи записываются в bot.log"
    )
    update.message.reply_text(message, parse_mode='HTML')


def help_command(update: Update, context):
    start(update, context)

#  EMAIL


def find_email_start(update: Update, context):
    logger.info("Поиск email запущен")
    update.message.reply_text(
        "📧 Отправьте текст для поиска email-адресов:\n"
        "<i>Например: Контакты: user@example.com и admin@site.ru</i>",
        parse_mode='HTML'
    )
    return WAIT_EMAIL_TEXT


def find_email_text(update: Update, context):
    text = update.message.text
    email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
    emails = list(set(re.findall(email_pattern, text)))

    logger.info(f"Найдено email: {len(emails)}")

    if not emails:
        update.message.reply_text("❌ Email-адреса не найдены")
        return ConversationHandler.END

    result = f"✅ <b>Найдено email-адресов: {len(emails)}</b>\n\n"
    for i, email in enumerate(emails, 1):
        result += f"{i}. {email}\n"
    result += "\n<b>Сохранить в базу данных?</b>"

    context.user_data['found_emails'] = emails

    keyboard = [[
        InlineKeyboardButton("✅ Да, сохранить", callback_data='save_emails'),
        InlineKeyboardButton("❌ Нет", callback_data='cancel_save')
    ]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    update.message.reply_text(
        result, parse_mode='HTML', reply_markup=reply_markup)
    return ConversationHandler.END

# ТЕЛЕФОНЫ


def find_phone_start(update: Update, context):
    logger.info("Поиск телефонов запущен")
    update.message.reply_text(
        "📱 Отправьте текст для поиска номеров телефонов:\n"
        "<i>Форматы: +7(999)123-45-67, 8-800-555-35-35, 89991234567 и др.</i>",
        parse_mode='HTML'
    )
    return WAIT_PHONE_TEXT


def find_phone_text(update: Update, context):
    text = update.message.text
    phone_pattern = r'(?:\+7|8)[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}'
    phones = list(set(re.findall(phone_pattern, text)))

    logger.info(f"Найдено телефонов: {len(phones)}")

    if not phones:
        update.message.reply_text("❌ Номера телефонов не найдены")
        return ConversationHandler.END

    result = f"✅ <b>Найдено номеров: {len(phones)}</b>\n\n"
    for i, phone in enumerate(phones, 1):
        result += f"{i}. {phone}\n"
    result += "\n<b>Сохранить в базу данных?</b>"

    context.user_data['found_phones'] = phones

    keyboard = [[
        InlineKeyboardButton("✅ Да, сохранить", callback_data='save_phones'),
        InlineKeyboardButton("❌ Нет", callback_data='cancel_save')
    ]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    update.message.reply_text(
        result, parse_mode='HTML', reply_markup=reply_markup)
    return ConversationHandler.END

# КНОПКИ


def button_handler(update: Update, context):
    query = update.callback_query
    query.answer()

    if query.data == 'save_emails':
        emails = context.user_data.get('found_emails', [])
        results = []

        for email in emails:
            if db.email_exists(email):
                results.append(f"⚠️ {email} - УЖЕ СУЩЕСТВУЕТ в БД")
            elif db.insert_email(email):
                results.append(f"✅ {email} - УСПЕШНО СОХРАНЕН")
            else:
                results.append(f"❌ {email} - ОШИБКА при сохранении")

        message = "📧 <b>Результаты сохранения email:</b>\n\n" + \
            "\n".join(results)
        query.edit_message_text(message, parse_mode='HTML')

    elif query.data == 'save_phones':
        phones = context.user_data.get('found_phones', [])
        results = []

        for phone in phones:
            if db.phone_exists(phone):
                results.append(f"⚠️ {phone} - УЖЕ СУЩЕСТВУЕТ в БД")
            elif db.insert_phone(phone):
                results.append(f"✅ {phone} - УСПЕШНО СОХРАНЕН")
            else:
                results.append(f"❌ {phone} - ОШИБКА при сохранении")

        message = "📱 <b>Результаты сохранения телефонов:</b>\n\n" + \
            "\n".join(results)
        query.edit_message_text(message, parse_mode='HTML')

    elif query.data == 'cancel_save':
        query.edit_message_text("🚫 Сохранение отменено")

# ВЫВОД ИЗ БД


def get_emails(update: Update, context):
    logger.info("Запрошены email из БД")
    emails = db.get_emails()

    if not emails:
        update.message.reply_text("📧 База данных email пуста")
        return

    result = f"📧 <b>Email-адреса в базе данных ({len(emails)}):</b>\n\n"
    for row in emails:
        result += f"<b>ID:</b> {row[0]} | <b>Email:</b> {row[1]}\n"
        result += f"<b>Добавлен:</b> {row[2].strftime('%Y-%m-%d %H:%M:%S')}\n"
        result += "─" * 40 + "\n"

    update.message.reply_text(result[:4000], parse_mode='HTML')


def get_phone_numbers(update: Update, context):
    logger.info("Запрошены телефоны из БД")
    phones = db.get_phone_numbers()

    if not phones:
        update.message.reply_text("📱 База данных телефонов пуста")
        return

    result = f"📱 <b>Номера телефонов в базе данных ({len(phones)}):</b>\n\n"
    for row in phones:
        result += f"<b>ID:</b> {row[0]} | <b>Номер:</b> {row[1]}\n"
        result += f"<b>Добавлен:</b> {row[2].strftime('%Y-%m-%d %H:%M:%S')}\n"
        result += "─" * 40 + "\n"

    update.message.reply_text(result[:4000], parse_mode='HTML')

# ЛОГИ РЕПЛИКАЦИИ

def get_repl_logs(update: Update, context):
    """Получение логов репликации"""
    logger.info("Запрошены логи репликации")
    update.message.reply_text("🔍 Читаю логи репликации...")

    # Используем прямой SSH на Master БД
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            hostname=DB_HOST,  # Подключаемся к Master БД!
            port=22,
            username=RM_USER,
            password=RM_PASSWORD,
            timeout=10
        )

        # Команды для чтения логов
        commands = [
            'sudo cat /var/log/postgresql/postgresql-*.log 2>/dev/null | grep -i replication | tail -20',
            'sudo journalctl -u postgresql --no-pager 2>/dev/null | grep -i replication | tail -20',
        ]

        output = None
        for cmd in commands:
            stdin, stdout, stderr = client.exec_command(cmd, timeout=30)
            result = stdout.read().decode('utf-8', errors='ignore').strip()
            if result and len(result) > 10:
                output = result
                break

        client.close()

        if output:
            result = (
                "🔄 <b>ЛОГИ РЕПЛИКАЦИИ PostgreSQL</b>\n"
                f"<b>Сервер:</b> {DB_HOST}\n\n"
                f"<pre>{output[:3500]}</pre>"
            )
        else:
            result = "❌ Логи репликации не найдены"

    except Exception as e:
        result = f"❌ Ошибка: {e}"

    update.message.reply_text(result[:4000], parse_mode='HTML')

# ПРОВЕРКА ПАРОЛЯ


def verify_password_start(update: Update, context):
    logger.info("Проверка пароля запущена")
    update.message.reply_text(
        "🔐 <b>Проверка сложности пароля</b>\n\n"
        "Требования:\n"
        "• Минимум 8 символов\n"
        "• Заглавные буквы (A-Z)\n"
        "• Строчные буквы (a-z)\n"
        "• Цифры (0-9)\n"
        "• Спецсимволы (!@#$%^&*())\n\n"
        "Отправьте пароль для проверки:",
        parse_mode='HTML'
    )
    return WAIT_PASSWORD


def verify_password_text(update: Update, context):
    password = update.message.text

    has_length = len(password) >= 8
    has_upper = bool(re.search(r'[A-Z]', password))
    has_lower = bool(re.search(r'[a-z]', password))
    has_digit = bool(re.search(r'\d', password))
    has_special = bool(re.search(r'[!@#$%^&*()]', password))

    is_strong = all([has_length, has_upper, has_lower, has_digit, has_special])

    logger.info(f"Пароль проверен: {'сложный' if is_strong else 'простой'}")

    if is_strong:
        result = "✅ <b>Пароль сложный!</b>\n\nСоответствует всем требованиям безопасности."
    else:
        result = "❌ <b>Пароль простой</b>\n\nНе выполнены требования:\n"
        if not has_length:
            result += "• Минимум 8 символов\n"
        if not has_upper:
            result += "• Нужна заглавная буква\n"
        if not has_lower:
            result += "• Нужна строчная буква\n"
        if not has_digit:
            result += "• Нужна цифра\n"
        if not has_special:
            result += "• Нужен спецсимвол (!@#$%^&*())\n"

    update.message.reply_text(result, parse_mode='HTML')
    return ConversationHandler.END

# МОНИТОРИНГ


def get_release(update: Update, context):
    logger.info("Запрошен релиз системы")
    update.message.reply_text("🔍 Получаю информацию о релизе...")
    output = ssh_execute('lsb_release -a 2>/dev/null || cat /etc/os-release')
    result = f"<b>📀 Релиз системы (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_uname(update: Update, context):
    logger.info("Запрошена информация о системе")
    update.message.reply_text("🔍 Собираю информацию о системе...")
    output = ssh_execute('uname -a && echo "---" && hostname')
    result = f"<b>💻 Система (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_uptime(update: Update, context):
    logger.info("Запрошено время работы")
    update.message.reply_text("🔍 Проверяю время работы...")
    output = ssh_execute('uptime')
    result = f"<b>⏱️ Время работы (VM3):</b>\n\n<pre>{output}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_df(update: Update, context):
    logger.info("Запрошена информация о дисках")
    update.message.reply_text("🔍 Анализирую файловую систему...")
    output = ssh_execute('df -h')
    result = f"<b>💾 Файловая система (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_free(update: Update, context):
    logger.info("Запрошена информация о памяти")
    update.message.reply_text("🔍 Проверяю память...")
    output = ssh_execute('free -h')
    result = f"<b>🧠 Память (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_mpstat(update: Update, context):
    logger.info("Запрошена производительность")
    update.message.reply_text("🔍 Измеряю производительность...")
    output = ssh_execute('mpstat 1 1 2>/dev/null || vmstat 1 2 | tail -1')
    result = f"<b>📊 Производительность CPU (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_w(update: Update, context):
    logger.info("Запрошены активные пользователи")
    update.message.reply_text("🔍 Проверяю пользователей...")
    output = ssh_execute('w')
    result = f"<b>👥 Активные пользователи (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_auths(update: Update, context):
    logger.info("Запрошены логи входов")
    update.message.reply_text("🔍 Получаю логи входов...")
    output = ssh_execute('last -n 10')
    result = f"<b>🔑 Последние 10 входов (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_critical(update: Update, context):
    logger.info("Запрошены критические события")
    update.message.reply_text("🔍 Ищу критические события...")
    output = ssh_execute(
        'journalctl -p err -n 5 --no-pager 2>/dev/null || '
        'grep -i "error\|fail\|critical" /var/log/syslog 2>/dev/null | tail -n 5 || '
        'echo "Логи не найдены"'
    )
    result = f"<b>⚠️ Критические события (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_ps(update: Update, context):
    logger.info("Запрошен список процессов")
    update.message.reply_text("🔍 Получаю список процессов...")
    output = ssh_execute('ps aux --sort=-%mem | head -n 15')
    result = f"<b>📋 Процессы (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_ss(update: Update, context):
    logger.info("Запрошены сетевые порты")
    update.message.reply_text("🔍 Сканирую порты...")
    output = ssh_execute('ss -tuln')
    result = f"<b>🌐 Открытые порты (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def get_apt_list_start(update: Update, context):
    logger.info("Запрошен список пакетов")
    update.message.reply_text(
        "📦 Введите название пакета для поиска\n"
        "или отправьте 'all' для вывода всех пакетов:"
    )
    return WAIT_PACKAGE_NAME


def get_apt_list_text(update: Update, context):
    package_name = update.message.text.strip()
    logger.info(f"Поиск пакета: {package_name}")

    if package_name.lower() == 'all':
        output = ssh_execute('dpkg -l 2>/dev/null | tail -n +6 | head -n 50')
        result = f"<b>📦 Пакеты (первые 50):</b>\n\n<pre>{output[:3000]}</pre>"
    else:
        output = ssh_execute(
            f'dpkg -l | grep -i {package_name} 2>/dev/null || '
            f'rpm -qa | grep -i {package_name} 2>/dev/null || '
            f'echo "Пакет не найден"'
        )
        result = f"<b>📦 Поиск '{package_name}':</b>\n\n<pre>{output[:3000]}</pre>"

    update.message.reply_text(result, parse_mode='HTML')
    return ConversationHandler.END


def get_services(update: Update, context):
    logger.info("Запрошены сервисы")
    update.message.reply_text("🔍 Проверяю сервисы...")
    output = ssh_execute(
        'systemctl list-units --type=service --state=running 2>/dev/null | head -n 20')
    result = f"<b>🔧 Запущенные сервисы (VM3):</b>\n\n<pre>{output[:3000]}</pre>"
    update.message.reply_text(result, parse_mode='HTML')


def cancel(update: Update, context):
    logger.info("Операция отменена")
    update.message.reply_text("🚫 Операция отменена")
    return ConversationHandler.END

# MAIN


def main():
    logger.info("🤖 Запуск бота в Docker...")

    # Ждем готовности БД
    import time
    retries = 10
    while retries > 0:
        if db.connect():
            break
        logger.info(f"Ожидание БД... попыток осталось: {retries}")
        time.sleep(3)
        retries -= 1

    if retries == 0:
        print("❌ Не удалось подключиться к БД!")
        return

    print("✅ БД подключена")

    updater = Updater(TOKEN, use_context=True)
    dp = updater.dispatcher

    # ConversationHandler для поиска email
    dp.add_handler(ConversationHandler(
        entry_points=[CommandHandler('find_email', find_email_start)],
        states={
            WAIT_EMAIL_TEXT: [MessageHandler(
                Filters.text & ~Filters.command, find_email_text)]
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    ))

    # ConversationHandler для поиска телефонов
    dp.add_handler(ConversationHandler(
        entry_points=[CommandHandler('find_phone_number', find_phone_start)],
        states={
            WAIT_PHONE_TEXT: [MessageHandler(
                Filters.text & ~Filters.command, find_phone_text)]
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    ))

    # ConversationHandler для проверки пароля
    dp.add_handler(ConversationHandler(
        entry_points=[CommandHandler(
            'verify_password', verify_password_start)],
        states={
            WAIT_PASSWORD: [MessageHandler(
                Filters.text & ~Filters.command, verify_password_text)]
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    ))

    # ConversationHandler для поиска пакетов
    dp.add_handler(ConversationHandler(
        entry_points=[CommandHandler('get_apt_list', get_apt_list_start)],
        states={
            WAIT_PACKAGE_NAME: [MessageHandler(
                Filters.text & ~Filters.command, get_apt_list_text)]
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    ))

    dp.add_handler(CommandHandler('start', start))
    dp.add_handler(CommandHandler('help', help_command))
    dp.add_handler(CallbackQueryHandler(button_handler))

    # Мониторинг (SSH на VM3)
    for cmd, func in [
        ('get_release', get_release), ('get_uname', get_uname),
        ('get_uptime', get_uptime), ('get_df', get_df),
        ('get_free', get_free), ('get_mpstat', get_mpstat),
        ('get_w', get_w), ('get_auths', get_auths),
        ('get_critical', get_critical), ('get_ps', get_ps),
        ('get_ss', get_ss), ('get_services', get_services)
    ]:
        dp.add_handler(CommandHandler(cmd, func))

    # БД
    dp.add_handler(CommandHandler('get_emails', get_emails))
    dp.add_handler(CommandHandler('get_phone_numbers', get_phone_numbers))
    dp.add_handler(CommandHandler('get_repl_logs', get_repl_logs))

    print("✅ Бот запущен в Docker!")
    logger.info("✅ Бот работает в контейнере!")

    updater.start_polling()
    updater.idle()


if __name__ == '__main__':
    main()
