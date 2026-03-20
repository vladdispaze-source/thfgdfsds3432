
import asyncio
import logging
import re
import os
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.enums import ParseMode
from aiogram.client.bot import DefaultBotProperties
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# Авто-установка asyncpg, если не найдена
try:
    import asyncpg
except ModuleNotFoundError:
    import subprocess, sys
    logging.info("asyncpg не найден — пытаюсь установить через pip...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "asyncpg"])
    import asyncpg

# ================= КОНФИГУРАЦИЯ =================
TOKEN = os.getenv("TOKEN")
if not TOKEN:
    raise RuntimeError("8556222128:AAF7mK4XsW9kVbkee61f5DMqxr5dFkVcnZk")

MANAGER_CHAT_ID = int(os.getenv("8783731724", "0"))

# Явные параметры базы данных (можно задать через env: DB_USER, DB_PASSWORD, DB_HOST, DB_PORT, DB_NAME)
DB_USER = os.getenv("DB_USER", "bothost_db_a576ca6d2539")
DB_PASSWORD = os.getenv("DB_PASSWORD", "405RFff2wPDL-0CNO--1yAViyEFGJobahkbiq7LTFJc")
DB_HOST = os.getenv("DB_HOST", "node1.pghost.ru")
DB_PORT = os.getenv("DB_PORT", "32856")
DB_NAME = os.getenv("DB_NAME", "bothost_db_a576ca6d2539")

# Если задан DATABASE_URL — он имеет приоритет, иначе собираем из отдельных полей
DATABASE_URL = os.getenv("DATABASE_URL",
                         f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}")
# =================================================

bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

user_discounts = {}

db_pool: asyncpg.pool.Pool | None = None

async def init_db(pool: asyncpg.pool.Pool):
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS promos (
                code TEXT PRIMARY KEY,
                percent INTEGER NOT NULL
            )
        """)
        row = await conn.fetchrow("SELECT COUNT(*) AS cnt FROM promos")
        if row and row["cnt"] == 0:
            await conn.execute("INSERT INTO promos(code, percent) VALUES($1, $2), ($3, $4)",
                               "TEST", 10, "ЮМИКО", 10)

async def get_promo_percent(code: str):
    global db_pool
    if not db_pool:
        return None
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT percent FROM promos WHERE code = $1", code)
        return row["percent"] if row else None

async def add_promo_db(code: str, percent: int):
    global db_pool
    async with db_pool.acquire() as conn:
        await conn.execute("INSERT INTO promos(code, percent) VALUES($1, $2) ON CONFLICT (code) DO UPDATE SET percent = EXCLUDED.percent", code, percent)

async def del_promo_db(code: str):
    global db_pool
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM promos WHERE code = $1", code)

async def list_promos_db():
    global db_pool
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT code, percent FROM promos ORDER BY code")
        return [(r["code"], r["percent"]) for r in rows]

class PromoStates(StatesGroup):
    waiting_for_promo = State()

def get_discounted_text(text: str, user_id: int):
    discount = user_discounts.get(user_id, 0)
    if discount == 0:
        return text

    def replace_price(match):
        price_str = match.group(1).replace(" ", "").replace(",", "")
        try:
            price = int(price_str)
        except ValueError:
            return match.group(0)
        new_price = int(price * (1 - discount / 100))
        return f"{new_price} ₽"

    return re.sub(r'([\d\s,]+)\s*₽', replace_price, text)

def main_menu(user_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="🕹 Metro Royale (Буст/Карты)", callback_data="metro"))
    builder.row(types.InlineKeyboardButton(text="🛒 Магазин Предметов", callback_data="metro_shop"))
    if user_id not in user_discounts:
        builder.row(types.InlineKeyboardButton(text="🎟 Ввести промокод", callback_data="enter_promo"))
    RULES_URL = os.getenv("RULES_URL", "https://t.me/+SUlaqxQaZzdmZWZh")
    MANAGER_URL = os.getenv("MANAGER_URL", "https://t.me/nn_mng")
    builder.row(types.InlineKeyboardButton(text="‼️ ПРАВИЛА НН ШОПА ‼️", url=RULES_URL))
    builder.row(types.InlineKeyboardButton(text="📞 Связь с менеджером", url=MANAGER_URL))
    return builder.as_markup()

def metro_menu():
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="🗺 Сопровождение (Карты 5-8)", callback_data="metro_maps"))
    builder.row(types.InlineKeyboardButton(text="💰 Буст Балика (Валюта)", callback_data="boost_palik"))
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="start"))
    return builder.as_markup()

@dp.callback_query(F.data == "enter_promo")
async def promo_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("⌨️ Введите промокод:")
    await state.set_state(PromoStates.waiting_for_promo)
    await callback.answer()

@dp.message(PromoStates.waiting_for_promo)
async def promo_check(message: types.Message, state: FSMContext):
    code = message.text.strip().upper()
    percent = await get_promo_percent(code)
    if percent:
        user_discounts[message.from_user.id] = percent
        admin_msg = (f"🔔 <b>Активирован промокод!</b>\n\n"
                     f"Юзер: {message.from_user.full_name}\n"
                     f"ID: <code>{message.from_user.id}</code>\n"
                     f"Username: @{message.from_user.username}\n"
                     f"Код: {code} ({percent}%)")
        try:
            await bot.send_message(MANAGER_CHAT_ID, admin_msg)
        except Exception as e:
            logging.error(f"Ошибка при отправке сообщения менеджеру: {e}")

        await message.answer(f"✅ Промокод активирован! Все цены снижены на {percent}%.", reply_markup=main_menu(message.from_user.id))
        await state.clear()
    else:
        await message.answer("❌ Неверный промокод. Попробуйте еще раз или нажмите /start для отмены.")

@dp.message(Command("addpromo"))
async def cmd_addpromo(message: types.Message):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    parts = message.text.split()
    if len(parts) < 3:
        await message.answer("Использование: /addpromo КОД процент (напр. /addpromo SPRING10 15)")
        return
    code = parts[1].strip().upper()
    try:
        percent = int(parts[2])
    except ValueError:
        await message.answer("Процент должен быть числом.")
        return
    await add_promo_db(code, percent)
    await message.answer(f"Промокод {code} добавлен: {percent}%")

@dp.message(Command("delpromo"))
async def cmd_delpromo(message: types.Message):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer("Использование: /delpromo КОД")
        return
    code = parts[1].strip().upper()
    await del_promo_db(code)
    await message.answer(f"Промокод {code} удалён (если он был).")

@dp.message(Command("listpromos"))
async def cmd_listpromos(message: types.Message):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    rows = await list_promos_db()
    if not rows:
        await message.answer("Промокодов нет.")
        return
    txt = "Текущие промокоды:\n" + "\n".join(f"{k} — {v}%" for k,v in rows)
    await message.answer(txt)

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "👋 <b>Добро пожаловать в буст сервис MetroRoyale \"NoName\"</b>\n\nВыбирай нужную категорию услуг ниже:",
        reply_markup=main_menu(message.from_user.id)
    )

@dp.callback_query(F.data == "start")
async def back_to_start_callback(callback: types.CallbackQuery):
    await callback.message.edit_text("Выбирай категорию услуг:", reply_markup=main_menu(callback.from_user.id))
    await callback.answer()

@dp.callback_query(F.data == "metro")
async def metro_section(callback: types.CallbackQuery):
    await callback.message.edit_text("🕹 <b>УСЛУГИ METRO ROYALE</b>", reply_markup=metro_menu())
    await callback.answer()

@dp.callback_query(F.data == "metro_maps")
async def metro_maps_section(callback: types.CallbackQuery):
    catalog_text = """
🦅 <b>быстрое сопровождение - 200 ₽ 🦅</b>
⚔️ <b>GOLD сопровождение - 1000 ₽ ⚔️</b>
"""
    catalog_text = get_discounted_text(catalog_text, callback.from_user.id)

    builder = InlineKeyboardBuilder()
    items = [
        "🥷🏿 5-7карта: 7кк (250₽)", "🥷🏿 5-7карта: 10кк (300₽)",
        "🥷🏿 5-7карта: 15кк (400₽)", "🥷🏿 5-7карта: 20кк (500₽)",
        "──────────────",
        "🥷🏿 8карта: 7кк (300₽)", "🥷🏿 8карта: 10кк (350₽)",
        "🥷🏿 8карта: 12кк (400₽)", "🥷🏿 8карта: 15кк (500₽)",
        "🥷🏿 8карта: 20кк (600₽)",
        "──────────────",
        "🦅 Быстрое сопрвождение (200₽)", "⚔️ GOLD сопровождение (1000₽)"
    ]

    for item in items:
        if "──" in item:
            builder.row(types.InlineKeyboardButton(text=item, callback_data="none"))
        else:
            discounted_item = get_discounted_text(item, callback.from_user.id)
            builder.row(types.InlineKeyboardButton(text=discounted_item, callback_data=f"order:{discounted_item}"))

    RULES_URL = os.getenv("RULES_URL", "https://t.me/+ZgZfmYhbl_k5M2I1")
    builder.row(types.InlineKeyboardButton(text="‼️ ПРАВИЛА НН ШОПА ‼️", url=RULES_URL))
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="metro"))
    builder.adjust(1)

    full_text = f"{catalog_text}\n🗺 <b>Выберите вариант сопровождения:</b>"
    await callback.message.edit_text(full_text, reply_markup=builder.as_markup())
    await callback.answer()

@dp.callback_query(F.data == "boost_palik")
async def palik_section(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder()
    items = [
        "💵 6кк — 200 ₽", "💵 12кк — 300 ₽", "💵 18кк — 400 ₽",
        "💵 20кк — 550 ₽", "💵 50кк — 1150 ₽", "💵 100кк — 2200 ₽"
    ]

    for item in items:
        discounted_item = get_discounted_text(item, callback.from_user.id)
        builder.row(types.InlineKeyboardButton(text=discounted_item, callback_data=f"order:{discounted_item}"))

    RULES_URL = os.getenv("RULES_URL", "https://t.me/+ZgZfmYhbl_k5M2I1")
    builder.row(types.InlineKeyboardButton(text="‼️ ПРАВИЛА НН ШОПА ‼️", url=RULES_URL))
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="metro"))
    builder.adjust(1)

    await callback.message.edit_text("💰 <b>Выберите количество валюты:</b>", reply_markup=builder.as_markup())
    await callback.answer()

@dp.callback_query(F.data == "metro_shop")
async def shop_section(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder()
    items = [
        "🦋 Бабочка дубликат — 1600₽", "🦋 Бабочка — 2400₽",
        "🦋 Бабочка (подарок) — 5500₽", "🗡 Меч — 12000₽",
        "🛡 Золотой фулл 6 — 350₽", "🔫 МКА14 — 300₽",
        "🔫 Др. золотое оружие — 250₽"
    ]

    for item in items:
        discounted_item = get_discounted_text(item, callback.from_user.id)
        builder.row(types.InlineKeyboardButton(text=discounted_item, callback_data=f"order:{discounted_item}"))

    RULES_URL = os.getenv("RULES_URL", "https://t.me/+ZgZfmYhbl_k5M2I1")
    builder.row(types.InlineKeyboardButton(text="‼️ ПРАВИЛА НН ШОПА ‼️", url=RULES_URL))
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="start"))
    builder.adjust(1)

    await callback.message.edit_text("🛒 <b>Выберите предмет для покупки:</b>", reply_markup=builder.as_markup())
    await callback.answer()

@dp.callback_query(F.data.startswith("order:"))
async def handle_purchase(callback: types.CallbackQuery):
    product_name = callback.data.split(":", 1)[1]
    user = callback.from_user

    has_discount = f" (С КУПОНОМ {user_discounts.get(user.id)}%)" if user.id in user_discounts else ""

    manager_text = (
        f"🛍 <b>Новый заказ!{has_discount}</b>\n\n"
        f"<b>Товар:</b> {product_name}\n"
        f"<b>Пользователь:</b> {user.full_name}\n"
        f"<b>Username:</b> @{user.username if user.username else 'нет'}\n"
        f"<b>ID:</b> <code>{user.id}</code>"
    )

    try:
        await bot.send_message(MANAGER_CHAT_ID, manager_text)
    except Exception as e:
        logging.error(f"Ошибка при отправке сообщения менеджеру: {e}")

    MANAGER_URL = os.getenv("MANAGER_URL", "https://t.me/nn_mng")
    user_builder = InlineKeyboardBuilder()
    user_builder.row(types.InlineKeyboardButton(text="👨‍💻 Написать менеджеру", url=MANAGER_URL))
    user_builder.row(types.InlineKeyboardButton(text="⬅️ В меню", callback_data="start"))
    user_builder.adjust(1)

    await callback.message.edit_text(
        f"✅ <b>Запрос на «{product_name}» отправлен!</b>\n\n"
        "Менеджер получил ваше уведомление. Напишите менеджеру лично для завершения сделки.",
        reply_markup=user_builder.as_markup()
    )
    await callback.answer()

@dp.callback_query(F.data == "none")
async def handle_none(callback: types.CallbackQuery):
    await callback.answer()

async def main():
    global db_pool
    logging.basicConfig(level=logging.INFO)
    db_pool = await asyncpg.create_pool(DATABASE_URL)
    await init_db(db_pool)
    try:
        await dp.start_polling(bot)
    finally:
        if db_pool:
            await db_pool.close()
        await bot.session.close()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот остановлен")
