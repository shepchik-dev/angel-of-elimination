import asyncio
import logging
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.storage.memory import MemoryStorage
import sqlite3
import os

# Настройка логов
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Инициализация бота
BOT_TOKEN = "8589615830:AAFtjQQCBeWdI7R4WgBu3kgDoZsIDLvDqxE"
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# База данных
class Database:
    def __init__(self):
        self.conn = sqlite3.connect('users.db')
        self.cursor = self.conn.cursor()
        self.create_tables()
    
    def create_tables(self):
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                is_premium INTEGER DEFAULT 0,
                is_admin INTEGER DEFAULT 0,
                daily_used INTEGER DEFAULT 0,
                last_used_date DATE,
                registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS complaint_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                complaint_type TEXT,
                target TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        ''')
        self.conn.commit()
    
    def add_user(self, user_id, username):
        self.cursor.execute('''
            INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)
        ''', (user_id, username))
        self.conn.commit()
    
    def get_user(self, user_id):
        self.cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        return self.cursor.fetchone()
    
    def update_daily_usage(self, user_id):
        today = datetime.now().strftime('%Y-%m-%d')
        user = self.get_user(user_id)
        
        if user:
            last_date = user[5] if user[5] else '2000-01-01'
            
            if last_date != today:
                self.cursor.execute('''
                    UPDATE users SET daily_used = 1, last_used_date = ? WHERE user_id = ?
                ''', (today, user_id))
            else:
                self.cursor.execute('''
                    UPDATE users SET daily_used = daily_used + 1 WHERE user_id = ?
                ''', (user_id,))
            self.conn.commit()
    
    def can_send_complaint(self, user_id):
        user = self.get_user(user_id)
        if not user:
            return False
        
        is_premium = user[2]
        is_admin = user[3]
        daily_used = user[4]
        last_date = user[5]
        today = datetime.now().strftime('%Y-%m-%d')
        
        if is_premium or is_admin:
            return True
        
        if last_date != today:
            return True
        
        return daily_used < 5
    
    def add_to_premium(self, user_id):
        self.cursor.execute('UPDATE users SET is_premium = 1 WHERE user_id = ?', (user_id,))
        self.conn.commit()
    
    def remove_from_premium(self, user_id):
        self.cursor.execute('UPDATE users SET is_premium = 0 WHERE user_id = ?', (user_id,))
        self.conn.commit()
    
    def add_admin(self, user_id):
        self.cursor.execute('UPDATE users SET is_admin = 1 WHERE user_id = ?', (user_id,))
        self.conn.commit()
    
    def remove_admin(self, user_id):
        self.cursor.execute('UPDATE users SET is_admin = 0 WHERE user_id = ?', (user_id,))
        self.conn.commit()
    
    def get_all_users(self):
        self.cursor.execute('SELECT * FROM users')
        return self.cursor.fetchall()
    
    def log_complaint(self, user_id, complaint_type, target):
        self.cursor.execute('''
            INSERT INTO complaint_logs (user_id, complaint_type, target) VALUES (?, ?, ?)
        ''', (user_id, complaint_type, target))
        self.conn.commit()

db = Database()

# Состояния FSM
class Form(StatesGroup):
    waiting_for_username = State()
    waiting_for_id = State()
    waiting_for_channel = State()
    waiting_for_link = State()
    waiting_for_repeats = State()
    admin_add_user = State()
    admin_add_premium = State()
    admin_remove_premium = State()

# Клавиатуры
def get_main_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🩸 Начать ликвидацию", callback_data="send_complaint")],
        [InlineKeyboardButton(text="🩸 Профиль", callback_data="my_profile")],
        [InlineKeyboardButton(text="🩸 Админ-панель", callback_data="admin_panel")],
        [InlineKeyboardButton(text="🩸 Помощь", callback_data="help")]
    ])
    return keyboard

def get_complaint_types_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=" Виртуальный номер", callback_data="comp_1")],
        [InlineKeyboardButton(text=" Премиум", callback_data="comp_2")],
        [InlineKeyboardButton(text=" Оскорбление", callback_data="comp_3")],
        [InlineKeyboardButton(text=" Нарушение правил", callback_data="comp_4")],
        [InlineKeyboardButton(text=" Сессия", callback_data="comp_5")],
        [InlineKeyboardButton(text=" Спам", callback_data="comp_6")],
        [InlineKeyboardButton(text=" Прайс", callback_data="comp_7")],
        [InlineKeyboardButton(text=" Накрутка", callback_data="comp_8")],
        [InlineKeyboardButton(text=" Микс всех жалоб", callback_data="comp_9")],
        [InlineKeyboardButton(text=" Канал/Чат", callback_data="comp_10")],
        [InlineKeyboardButton(text=" Назад", callback_data="back_to_main")]
    ])
    return keyboard

def get_admin_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🩸 Добавить пользователя", callback_data="admin_add")],
        [InlineKeyboardButton(text="🩸 Добавить подписку", callback_data="admin_add_premium")],
        [InlineKeyboardButton(text="🚫 Удалить подписку", callback_data="admin_remove_premium")],
        [InlineKeyboardButton(text="🩸 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text=" Назад", callback_data="back_to_main")]
    ])
    return keyboard

def get_back_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=" Назад", callback_data="back_to_main")]
    ])
    return keyboard

# Обработчики команд
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or message.from_user.first_name
    
    # Добавляем пользователя в БД
    db.add_user(user_id, username)
    
    # Отправляем приветственное фото с меню
    try:
        photo = FSInputFile("welcome.jpg")
        await message.answer_photo(
            photo=photo,
            caption=f"🩸 Добро пожаловать, {username}!\n\n"
                    f"🩸 <b>angel of elimination</b> 🩸\n"
                    f"Создатель: @Jeremy_Fidgerald\n\n"
                    f"🩸 <b>Ваш статус:</b> {' Premium' if db.get_user(user_id)[2] else ' Free'}\n"
                    f"🩸 <b>Использовано сегодня:</b> {db.get_user(user_id)[4]}/5\n\n"
                    f"Выберите действие в меню ниже:",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )
    except:
        # Если фото нет, отправляем текстовое сообщение
        await message.answer(
            f"🩸 Добро пожаловать, {username}!\n\n"
            f"🩸 <b>angel of elimination</b> 🩸\n"
            f"Создатель: @Jeremy_Fidgerald\n\n"
            f"🩸 <b>Ваш статус:</b> {' Premium' if db.get_user(user_id)[2] else ' Free'}\n"
            f"🩸 <b>Использовано сегодня:</b> {db.get_user(user_id)[4]}/5\n\n"
            f"Выберите действие в меню ниже:",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )

@dp.callback_query(F.data == "back_to_main")
async def back_to_main(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user = db.get_user(user_id)
    
    await callback.message.edit_caption(
        caption=f"🩸 Добро пожаловать, {callback.from_user.username or callback.from_user.first_name}!\n\n"
                f"🩸 <b>angel of elimination</b> 🩸\n"
                f"Создатель: @Jeremy_Fidgerald\n\n"
                f"🩸 <b>Ваш статус:</b> {' Premium' if user[2] else ' Free'}\n"
                f"🩸 <b>Использовано сегодня:</b> {user[4]}/5\n\n"
                f"Выберите действие в меню ниже:",
        parse_mode="HTML",
        reply_markup=get_main_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "send_complaint")
async def send_complaint(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    
    # Проверка лимита
    if not db.can_send_complaint(user_id):
        await callback.message.edit_caption(
            caption="❌ <b>Лимит исчерпан!</b>\n\n"
                    "Вы использовали все 5 бесплатных репортов за сегодня.\n"
                    "🔄 Лимит обновится завтра\n"
                    "🩸 Или приобретите Premium для безлимитного использования",
            parse_mode="HTML",
            reply_markup=get_back_keyboard()
        )
        return
    
    await callback.message.edit_caption(
        caption="🩸 <b>Выберите тип жалобы:</b>\n\n", 
        parse_mode="HTML",
        reply_markup=get_complaint_types_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("comp_"))
async def select_complaint_type(callback: types.CallbackQuery, state: FSMContext):
    comp_type = callback.data.split("_")[1]
    await state.update_data(comp_type=comp_type)
    
    if comp_type == "10":
        await callback.message.edit_caption(
            caption="🩸 <b>Введите ссылку на канал/группу:</b>\n\n"
                    "Формат: https://t.me/username",
            parse_mode="HTML",
            reply_markup=get_back_keyboard()
        )
        await state.set_state(Form.waiting_for_channel)
    else:
        await callback.message.edit_caption(
            caption="🩸 <b>Введите username нарушителя:</b>\n\n"
                    "Например: @username",
            parse_mode="HTML",
            reply_markup=get_back_keyboard()
        )
        await state.set_state(Form.waiting_for_username)
    
    await callback.answer()

@dp.message(Form.waiting_for_username)
async def process_username(message: types.Message, state: FSMContext):
    await state.update_data(username=message.text)
    await message.answer(
        "🩸 <b>Введите Telegram ID нарушителя:</b>",
        parse_mode="HTML",
        reply_markup=get_back_keyboard()
    )
    await state.set_state(Form.waiting_for_id)

@dp.message(Form.waiting_for_id)
async def process_id(message: types.Message, state: FSMContext):
    await state.update_data(telegram_id=message.text)
    await message.answer(
        "🩸 <b>Введите ссылку на канал (если есть):</b>\n"
        "Или напишите 'нет'",
        parse_mode="HTML",
        reply_markup=get_back_keyboard()
    )
    await state.set_state(Form.waiting_for_channel)

@dp.message(Form.waiting_for_channel)
async def process_channel(message: types.Message, state: FSMContext):
    channel = message.text if message.text.lower() != 'нет' else None
    await state.update_data(channel=channel)
    
    data = await state.get_data()
    if data.get('comp_type') == '10':
        await message.answer(
            "🩸 <b>Введите ссылку на нарушение:</b>\n"
            "Или напишите 'нет'",
            parse_mode="HTML",
            reply_markup=get_back_keyboard()
        )
        await state.set_state(Form.waiting_for_link)
    else:
        await message.answer(
            "🩸 <b>Введите ссылку на нарушение (если есть):</b>\n"
            "Или напишите 'нет'",
            parse_mode="HTML",
            reply_markup=get_back_keyboard()
        )
        await state.set_state(Form.waiting_for_link)

@dp.message(Form.waiting_for_link)
async def process_link(message: types.Message, state: FSMContext):
    violation_link = message.text if message.text.lower() != 'нет' else None
    await state.update_data(violation_link=violation_link)
    
    data = await state.get_data()
    
    # Логируем жалобу
    if data.get('comp_type') == '10':
        target = data.get('channel')
    else:
        target = data.get('username')
    
    db.log_complaint(message.from_user.id, data.get('comp_type'), target)
    db.update_daily_usage(message.from_user.id)
    
    # Отправляем сообщение об успехе
    user = db.get_user(message.from_user.id)
    remaining = 5 - user[4] if not user[2] else '∞'
    
    await message.answer(
        f"🩸 <b>Запросы успешно отправлены!</b>\n\n"
        f"🩸 <b>Статус:</b> {' Premium' if user[2] else ' Free'}\n"
        f"🩸 <b>Осталось жалоб сегодня:</b> {remaining}\n\n"
        f"Спасибо за использование бота!",
        parse_mode="HTML",
        reply_markup=get_main_keyboard()
    )
    await state.clear()

@dp.callback_query(F.data == "my_profile")
async def my_profile(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user = db.get_user(user_id)
    
    if not user:
        await callback.answer("Пользователь не найден!")
        return
    
    status = " Premium" if user[2] else " Free"
    admin_status = " Администратор" if user[3] else " Пользователь"
    remaining = 5 - user[4] if not user[2] else '∞'
    
    try:
        photo = FSInputFile("profile.jpg")
        await callback.message.answer_photo(
            photo=photo,
            caption=f"🩸 <b>Ваш профиль</b>\n\n"
                    f"🩸 ID: {user[0]}\n"
                    f"🩸 Имя: {user[1]}\n"
                    f"🩸 Статус: {status}\n"
                    f"🩸 Роль: {admin_status}\n"
                    f"🩸 Дата регистрации: {user[6]}\n\n"
                    f"🩸 <b>Статистика использования:</b>\n"
                    f"🩸 Использовано сегодня: {user[4]}/5\n"
                    f"🩸 Осталось: {remaining}",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )
    except:
        await callback.message.edit_caption(
            caption=f"🩸 <b>Ваш профиль</b>\n\n"
                    f"🩸 ID: {user[0]}\n"
                    f"🩸 Имя: {user[1]}\n"
                    f"🩸 Статус: {status}\n"
                    f"🩸 Роль: {admin_status}\n"
                    f"🩸 Дата регистрации: {user[6]}\n\n"
                    f"🩸 <b>Статистика использования:</b>\n"
                    f"🩸 Использовано сегодня: {user[4]}/5\n"
                    f"🩸 Осталось: {remaining}",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )
    await callback.answer()

@dp.callback_query(F.data == "admin_panel")
async def admin_panel(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user = db.get_user(user_id)
    
    if not user or not user[3]:  # Проверка админки
        await callback.answer("❌ У вас нет доступа к админ-панели!")
        return
    
    try:
        photo = FSInputFile("admin.jpg")
        await callback.message.answer_photo(
            photo=photo,
            caption="🩸 <b>Админ-панель</b>\n\n"
                    "Управление пользователями и настройками бота",
            parse_mode="HTML",
            reply_markup=get_admin_keyboard()
        )
    except:
        await callback.message.edit_caption(
            caption="🩸 <b>Админ-панель</b>\n\n"
                    "Управление пользователями и настройками бота",
            parse_mode="HTML",
            reply_markup=get_admin_keyboard()
        )
    await callback.answer()

@dp.callback_query(F.data == "admin_add")
async def admin_add_user(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_caption(
        caption="🩸 <b>Добавление пользователя</b>\n\n"
                "Введите ID пользователя для добавления в базу:",
        parse_mode="HTML",
        reply_markup=get_back_keyboard()
    )
    await state.set_state(Form.admin_add_user)
    await callback.answer()

@dp.message(Form.admin_add_user)
async def process_admin_add_user(message: types.Message, state: FSMContext):
    try:
        user_id = int(message.text)
        db.add_user(user_id, f"admin_added_{user_id}")
        
        await message.answer(
            f"✅ Пользователь {user_id} успешно добавлен!",
            reply_markup=get_admin_keyboard()
        )
    except ValueError:
        await message.answer(
            "❌ Неверный ID пользователя!",
            reply_markup=get_admin_keyboard()
        )
    await state.clear()

@dp.callback_query(F.data == "admin_add_premium")
async def admin_add_premium(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_caption(
        caption="🩸 <b>Добавление Premium</b>\n\n"
                "Введите ID пользователя для выдачи Premium:",
        parse_mode="HTML",
        reply_markup=get_back_keyboard()
    )
    await state.set_state(Form.admin_add_premium)
    await callback.answer()

@dp.message(Form.admin_add_premium)
async def process_admin_add_premium(message: types.Message, state: FSMContext):
    try:
        user_id = int(message.text)
        db.add_to_premium(user_id)
        
        await message.answer(
            f"✅ Пользователю {user_id} выдан Premium!",
            reply_markup=get_admin_keyboard()
        )
    except ValueError:
        await message.answer(
            "❌ Неверный ID пользователя!",
            reply_markup=get_admin_keyboard()
        )
    await state.clear()

@dp.callback_query(F.data == "admin_remove_premium")
async def admin_remove_premium(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_caption(
        caption="🚫 <b>Удаление Premium</b>\n\n"
                "Введите ID пользователя для удаления Premium:",
        parse_mode="HTML",
        reply_markup=get_back_keyboard()
    )
    await state.set_state(Form.admin_remove_premium)
    await callback.answer()

@dp.message(Form.admin_remove_premium)
async def process_admin_remove_premium(message: types.Message, state: FSMContext):
    try:
        user_id = int(message.text)
        db.remove_from_premium(user_id)
        
        await message.answer(
            f"✅ У пользователя {user_id} удален Premium!",
            reply_markup=get_admin_keyboard()
        )
    except ValueError:
        await message.answer(
            "❌ Неверный ID пользователя!",
            reply_markup=get_admin_keyboard()
        )
    await state.clear()

@dp.callback_query(F.data == "admin_stats")
async def admin_stats(callback: types.CallbackQuery):
    users = db.get_all_users()
    total_users = len(users)
    premium_users = sum(1 for user in users if user[2])
    active_today = sum(1 for user in users if user[5] == datetime.now().strftime('%Y-%m-%d'))
    
    await callback.message.edit_caption(
        caption=f"🩸 <b>Статистика бота</b>\n\n"
                f"🩸 Всего пользователей: {total_users}\n"
                f"🩸 Premium пользователей: {premium_users}\n"
                f"🩸 Активных сегодня: {active_today}\n"
                f"🩸 Дата: {datetime.now().strftime('%Y-%m-%d')}",
        parse_mode="HTML",
        reply_markup=get_admin_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "help")
async def help_command(callback: types.CallbackQuery):
    try:
        photo = FSInputFile("help.jpg")
        await callback.message.answer_photo(
            photo=photo,
            caption="🩸 <b>Помощь и инструкции</b>\n\n"
                    "🩸 <b>Как использовать:</b>\n"
                    "1. Выберите 'Отправить жалобу'\n"
                    "2. Выберите тип жалобы\n"
                    "3. Введите данные нарушителя\n"
                    "4. Подтвердите отправку\n\n"
                    "🩸 <b>Лимиты:</b>\n"
                    "• Бесплатный тариф: 5 жалоб в день\n"
                    "• Premium: безлимитно\n\n"
                    "🩸 <b>Админ-панель:</b>\n"
                    "Доступна только администраторам\n\n"
                    "🩸 Поддержка: @Jeremy_Fidgerald",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )
    except:
        await callback.message.edit_caption(
            caption="🩸 <b>Помощь и инструкции</b>\n\n"
                    "🩸 <b>Как использовать:</b>\n"
                    "1. Выберите 'Отправить жалобу'\n"
                    "2. Выберите тип жалобы\n"
                    "3. Введите данные нарушителя\n"
                    "4. Подтвердите отправку\n\n"
                    "🩸 <b>Лимиты:</b>\n"
                    "• Бесплатный тариф: 5 жалоб в день\n"
                    "• Premium: безлимитно\n\n"
                    "🩸 <b>Админ-панель:</b>\n"
                    "Доступна только администраторам\n\n"
                    "🩸 Поддержка: @Jeremy_Fidgerald",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )
    await callback.answer()

# Команда для добавления админа (только через прямое сообщение)
@dp.message(Command("add_admin"))
async def cmd_add_admin(message: types.Message):
    if message.from_user.id not in [8368405880]:  # ID главного админа
        return
    
    try:
        user_id = int(message.text.split()[1])
        db.add_admin(user_id)
        await message.answer(f"✅ Пользователь {user_id} добавлен как администратор!")
    except:
        await message.answer("❌ Использование: /add_admin <user_id>")

# Запуск бота
async def main():
    # Создаем необходимые файлы изображений, если их нет
    image_files = ['welcome.jpg', 'profile.jpg', 'admin.jpg', 'help.jpg']
    for file in image_files:
        if not os.path.exists(file):
            # Создаем заглушки или оставляем для пользовательской замены
            open(file, 'a').close()
    
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())