"""
Єдиний канал звернень ХНУВС ННІ №5 — Telegram-бот.
aiogram 3.x + SQLite. Мови: українська (за замовчуванням) та англійська.
"""
import asyncio
import hashlib
import logging
import os
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime
from html import escape

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, FSInputFile, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message)
from aiogram.exceptions import TelegramMigrateToChat
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "10"))      # звернень на годину
RATE_WINDOW = 3600
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "complaints.db")
LOGO_PATH = os.path.join(BASE_DIR, "assets", "logo.png")
LINE = "━━━━━━━━━━━━━━━━━━"

# ---------------------------------------------------------------- Довідники
KINDS = {  # тип: (uk, en)
    "complaint": ("⚠️ Скарга", "⚠️ Complaint"),
    "appeal": ("📨 Звернення", "📨 Appeal"),
    "proposal": ("💡 Пропозиція", "💡 Proposal"),
}

CATS = {  # категорія: (uk, en)
    "teacher": ("👨‍🏫 Викладачі", "👨‍🏫 Teachers"),
    "student": ("🎓 Студенти / курсанти", "🎓 Students / cadets"),
    "dorm": ("🏢 Гуртожиток", "🏢 Dormitory"),
    "dean": ("🗂 Деканат / адміністрація", "🗂 Dean's office / administration"),
    "study": ("📚 Навчальний процес", "📚 Studies"),
    "infra": ("🛠 Матеріально-технічна база", "🛠 Facilities and equipment"),
    "docs": ("📄 Документи / довідки", "📄 Documents / certificates"),
    "events": ("🎉 Дозвілля та заходи", "🎉 Leisure and events"),
    "corruption": ("⚖️ Корупція / зловживання", "⚖️ Corruption / abuse"),
    "other": ("📝 Інше", "📝 Other"),
}

KIND_CATS = {
    "complaint": ["teacher", "student", "dorm", "dean", "study", "infra", "corruption", "other"],
    "appeal": ["dean", "study", "docs", "dorm", "infra", "other"],
    "proposal": ["study", "events", "dorm", "infra", "other"],
}

STATUSES = {
    "new": ("🆕 Нове", "🆕 New"),
    "work": ("🔄 На розгляді", "🔄 In review"),
    "done": ("✅ Розглянуто", "✅ Resolved"),
    "rejected": ("❌ Відхилено", "❌ Rejected"),
}

# ---------------------------------------------------------------- Тексти
T = {
    "welcome": (
        "🛡 <b>Єдиний канал звернень</b>\n"
        "<b>ХНУВС · ННІ №5</b>\n"
        f"{LINE}\n"
        "Тут ти можеш подати <b>скаргу</b>, <b>звернення</b> або <b>пропозицію</b> — "
        "<b>анонімно</b> або від свого імені.\n\n"
        "Кожне звернення отримує номер і розглядається відповідальними особами.\n"
        f"{LINE}\n"
        "<i>Знання. Закон. Честь.</i>",
        "🛡 <b>Unified Appeals Channel</b>\n"
        "<b>KhNUIA · Educational and Scientific Institute No. 5</b>\n"
        f"{LINE}\n"
        "Here you can submit a <b>complaint</b>, an <b>appeal</b> or a <b>proposal</b> — "
        "<b>anonymously</b> or under your name.\n\n"
        "Every submission gets a number and is reviewed by the responsible staff.\n"
        f"{LINE}\n"
        "<i>Knowledge. Law. Honor.</i>",
    ),
    "info": (
        "ℹ️ <b>Як це працює</b>\n\n"
        "1️⃣ Обираєш тип: <b>скарга</b>, <b>звернення</b> чи <b>пропозиція</b>.\n"
        "2️⃣ Обираєш категорію та формат — <b>анонімно</b> чи <b>з підписом</b>.\n"
        "3️⃣ Описуєш ситуацію, за бажанням додаєш фото чи файл.\n"
        "4️⃣ Отримуєш номер та <b>секретний код</b>.\n\n"
        "🔒 <b>Анонімність</b>\n"
        "Для анонімних звернень бот <b>не зберігає</b> твій Telegram ID, ім'я чи нікнейм. "
        "Відповідь можна переглянути лише за секретним кодом — збережи його.\n\n"
        "✍️ <b>З підписом</b>\n"
        "Відповідь прийде тобі прямо в цей чат.\n\n"
        "⏱ Не більше {limit} звернень на годину.\n"
        "⚠️ Завідомо неправдиві звернення, образи та спам не розглядаються.",
        "ℹ️ <b>How it works</b>\n\n"
        "1️⃣ Choose the type: <b>complaint</b>, <b>appeal</b> or <b>proposal</b>.\n"
        "2️⃣ Choose a category and the format — <b>anonymous</b> or <b>signed</b>.\n"
        "3️⃣ Describe the situation, optionally attach a photo or file.\n"
        "4️⃣ Get a number and a <b>secret code</b>.\n\n"
        "🔒 <b>Anonymity</b>\n"
        "For anonymous submissions the bot <b>does not store</b> your Telegram ID, name or username. "
        "The reply can only be viewed with the secret code — keep it.\n\n"
        "✍️ <b>Signed</b>\n"
        "The reply will come straight to this chat.\n\n"
        "⏱ No more than {limit} submissions per hour.\n"
        "⚠️ Knowingly false submissions, insults and spam are not considered.",
    ),
    "btn_my": ("📂 Мої звернення", "📂 My submissions"),
    "btn_check": ("🔎 Статус за кодом", "🔎 Status by code"),
    "btn_info": ("ℹ️ Як це працює", "ℹ️ How it works"),
    "btn_lang": ("🌐 English", "🌐 Українська"),
    "btn_menu": ("⬅️ Головне меню", "⬅️ Main menu"),
    "btn_back": ("⬅️ Назад", "⬅️ Back"),
    "btn_cancel": ("✖️ Скасувати", "✖️ Cancel"),
    "btn_anon": ("🕶 Анонімно", "🕶 Anonymous"),
    "btn_signed": ("✍️ З підписом", "✍️ Signed"),
    "btn_skip": ("⏭ Пропустити", "⏭ Skip"),
    "btn_send": ("✅ Надіслати", "✅ Send"),
    "cancelled": ("✖️ Скасовано.", "✖️ Cancelled."),
    "rate": ("⏳ Ліміт: {limit} звернень на годину. Спробуйте через {m} хв.",
             "⏳ Limit: {limit} submissions per hour. Try again in {m} min."),
    "step_cat": ("<b>{kind}</b>\n\nКрок 1/4 — оберіть категорію:",
                 "<b>{kind}</b>\n\nStep 1/4 — choose a category:"),
    "step_anon": ("Крок 2/4 — як подати?\n\n"
                  "🕶 <b>Анонімно</b> — ваші дані не зберігаються.\n"
                  "✍️ <b>З підписом</b> — відповідь прийде в цей чат.",
                  "Step 2/4 — how to submit?\n\n"
                  "🕶 <b>Anonymous</b> — your data is not stored.\n"
                  "✍️ <b>Signed</b> — the reply will come to this chat."),
    "ask_name": ("Вкажіть ваше <b>ПІБ</b>:", "Enter your <b>full name</b>:"),
    "ask_grp": ("Вкажіть вашу <b>групу / курс</b>:", "Enter your <b>group / year</b>:"),
    "too_long": ("Занадто довго, вкажіть коротше.", "Too long, please shorten it."),
    "step_text": ("Крок 3/4 — детально опишіть ситуацію:\n<i>що сталося, коли, де, хто причетний.</i>",
                  "Step 3/4 — describe the situation in detail:\n<i>what happened, when, where, who was involved.</i>"),
    "step_text_prop": ("Крок 3/4 — опишіть вашу пропозицію:\n<i>що змінити, навіщо і як це можна зробити.</i>",
                       "Step 3/4 — describe your proposal:\n<i>what to change, why, and how it could be done.</i>"),
    "text_short": ("Опишіть детальніше (мінімум 15 символів).", "Please add more detail (at least 15 characters)."),
    "text_long": ("Максимум 3000 символів. Скоротіть, будь ласка.", "Maximum 3000 characters. Please shorten it."),
    "step_attach": ("Крок 4/4 — за бажанням надішліть <b>фото або файл</b>.\nАбо натисніть «Пропустити».",
                    "Step 4/4 — optionally send a <b>photo or file</b>.\nOr press «Skip»."),
    "confirm": ("🔍 <b>Перевірте перед надсиланням</b>", "🔍 <b>Check before sending</b>"),
    "f_type": ("Тип", "Type"),
    "f_cat": ("Категорія", "Category"),
    "f_author": ("Автор", "Author"),
    "f_attach": ("Вкладення", "Attachment"),
    "f_status": ("Статус", "Status"),
    "f_date": ("Дата", "Date"),
    "f_answer": ("💬 <b>Відповідь:</b>", "💬 <b>Reply:</b>"),
    "anon": ("🕶 Анонімно", "🕶 Anonymous"),
    "grp": ("гр.", "gr."),
    "att_photo": ("📷 фото", "📷 photo"),
    "att_doc": ("📎 файл", "📎 file"),
    "sent": ("✅ <b>{kind} №{cid} прийнято!</b>\n\n"
             "🔑 Ваш секретний код: <code>{code}</code>\n<i>(натисніть, щоб скопіювати)</i>\n\n",
             "✅ <b>{kind} No. {cid} received!</b>\n\n"
             "🔑 Your secret code: <code>{code}</code>\n<i>(tap to copy)</i>\n\n"),
    "sent_anon": ("Збережіть код — лише за ним можна дізнатися статус і відповідь.",
                  "Keep the code — it is the only way to see the status and reply."),
    "sent_signed": ("Відповідь прийде в цей чат. Статус також є в розділі «Мої звернення».",
                    "The reply will come to this chat. The status is also in «My submissions»."),
    "sent_toast": ("Надіслано", "Sent"),
    "my_empty": ("📂 У вас немає звернень з підписом.\n\n"
                 "<i>Анонімні звернення тут не відображаються — перевіряйте їх за секретним кодом.</i>",
                 "📂 You have no signed submissions.\n\n"
                 "<i>Anonymous submissions are not shown here — check them by secret code.</i>"),
    "my_title": ("📂 <b>Мої звернення</b>", "📂 <b>My submissions</b>"),
    "open": ("Відкрити №{cid}", "Open No. {cid}"),
    "not_found": ("Не знайдено", "Not found"),
    "ask_code": ("🔎 Надішліть <b>секретний код</b>:", "🔎 Send the <b>secret code</b>:"),
    "code_bad": ("❌ Звернення з таким кодом не знайдено.", "❌ No submission found with this code."),
    "status_changed": ("🔔 Статус звернення №{cid} змінено: <b>{st}</b>",
                       "🔔 Status of submission No. {cid} changed: <b>{st}</b>"),
    "reply_title": ("💬 <b>Відповідь на звернення №{cid}</b>", "💬 <b>Reply to submission No. {cid}</b>"),
    "wrong": ("⚠️ Очікую інший тип даних. Дотримуйтесь підказки вище або натисніть «Скасувати».",
              "⚠️ Unexpected input. Follow the hint above or press «Cancel»."),
}


def tr(lang, key, **kw):
    s = T[key][1 if lang == "en" else 0]
    return s.format(**kw) if kw else s


def nm(table, key, lang):
    v = table.get(key)
    return (v[1] if lang == "en" else v[0]) if v else key


# ---------------------------------------------------------------- БД
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS complaints (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            kind        TEXT NOT NULL DEFAULT 'complaint',
            category    TEXT NOT NULL,
            anonymous   INTEGER NOT NULL,
            user_id     INTEGER,          -- NULL для анонімних
            username    TEXT,
            full_name   TEXT,
            grp         TEXT,
            text        TEXT NOT NULL,
            file_id     TEXT,
            file_type   TEXT,
            secret      TEXT NOT NULL,
            status      TEXT NOT NULL DEFAULT 'new',
            answer      TEXT,
            lang        TEXT NOT NULL DEFAULT 'uk',
            created_at  TEXT NOT NULL,
            updated_at  TEXT
        )""")
        cols = {r[1] for r in con.execute("PRAGMA table_info(complaints)")}
        if "kind" not in cols:
            con.execute("ALTER TABLE complaints ADD COLUMN kind TEXT NOT NULL DEFAULT 'complaint'")
        if "lang" not in cols:
            con.execute("ALTER TABLE complaints ADD COLUMN lang TEXT NOT NULL DEFAULT 'uk'")
        con.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, lang TEXT NOT NULL)")


def now():
    return datetime.now().strftime("%d.%m.%Y %H:%M")


_lang_cache: dict[int, str] = {}


def get_lang(uid: int) -> str:
    if uid not in _lang_cache:
        with db() as con:
            r = con.execute("SELECT lang FROM users WHERE user_id=?", (uid,)).fetchone()
        _lang_cache[uid] = r["lang"] if r else "uk"   # українська за замовчуванням
    return _lang_cache[uid]


def set_lang(uid: int, lang: str):
    _lang_cache[uid] = lang
    with db() as con:
        con.execute("INSERT INTO users (user_id, lang) VALUES (?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang", (uid, lang))


# Антиспам: не більше RATE_LIMIT звернень за годину (лише в пам'яті, без прив'язки до звернень)
_sent_times: dict[int, deque] = defaultdict(deque)


def rate_left(uid: int) -> int:
    """0 — можна подавати; інакше скільки секунд чекати."""
    q = _sent_times[uid]
    t = time.time()
    while q and t - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) < RATE_LIMIT:
        return 0
    return int(RATE_WINDOW - (t - q[0])) + 1


# ---------------------------------------------------------------- Стани
class Form(StatesGroup):
    category = State()
    anon = State()
    full_name = State()
    grp = State()
    text = State()
    attach = State()
    confirm = State()


class Check(StatesGroup):
    code = State()


class AdminReply(StatesGroup):
    text = State()


# ---------------------------------------------------------------- Клавіатури
def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows
    ])


def main_kb(lang):
    return kb([
        [(nm(KINDS, "complaint", lang), "new:complaint")],
        [(nm(KINDS, "appeal", lang), "new:appeal"), (nm(KINDS, "proposal", lang), "new:proposal")],
        [(tr(lang, "btn_my"), "my"), (tr(lang, "btn_check"), "check")],
        [(tr(lang, "btn_info"), "info"), (tr(lang, "btn_lang"), "lang")],
    ])


def back_kb(lang):
    return kb([[(tr(lang, "btn_menu"), "menu")]])


def cancel_kb(lang):
    return kb([[(tr(lang, "btn_cancel"), "cancel")]])


def cats_kb(kind, lang):
    rows = [[(nm(CATS, c, lang), f"cat:{c}")] for c in KIND_CATS[kind]]
    rows.append([(tr(lang, "btn_cancel"), "cancel")])
    return kb(rows)


def admin_kb(cid, anonymous):
    return kb([
        [("🔄 Взяти в роботу", f"st:work:{cid}")],
        [("✅ Розглянуто", f"st:done:{cid}"), ("❌ Відхилити", f"st:rejected:{cid}")],
        [("💬 Відповісти" + (" (анонім)" if anonymous else ""), f"reply:{cid}")],
    ])


def card(c, lang="uk", for_admin=False):
    if c["anonymous"]:
        who = tr(lang, "anon")
    else:
        who = f"👤 {escape(c['full_name'] or '')}, {tr(lang, 'grp')} {escape(c['grp'] or '')}"
        if for_admin and c["username"]:
            who += f" (@{escape(c['username'])})"
    t = (
        f"{nm(KINDS, c['kind'], lang)} <b>№{c['id']}</b>\n"
        f"{LINE}\n"
        f"<b>{tr(lang, 'f_cat')}:</b> {nm(CATS, c['category'], lang)}\n"
        f"<b>{tr(lang, 'f_author')}:</b> {who}\n"
        f"<b>{tr(lang, 'f_status')}:</b> {nm(STATUSES, c['status'], lang)}\n"
        f"<b>{tr(lang, 'f_date')}:</b> {c['created_at']}\n"
    )
    if for_admin:
        t += f"<b>Мова автора:</b> {'🇬🇧 EN' if c['lang'] == 'en' else '🇺🇦 UA'}\n"
    t += f"{LINE}\n{escape(c['text'])}"
    if c["answer"]:
        t += f"\n{LINE}\n{tr(lang, 'f_answer')}\n{escape(c['answer'])}"
    return t


# ---------------------------------------------------------------- Роутер
router = Router()


async def send_menu(m: Message, lang):
    if os.path.exists(LOGO_PATH):
        await m.answer_photo(FSInputFile(LOGO_PATH), caption=tr(lang, "welcome"), reply_markup=main_kb(lang))
    else:
        await m.answer(tr(lang, "welcome"), reply_markup=main_kb(lang))


async def show(cb: CallbackQuery, text, markup):
    """Новий екран: редагуємо текстове повідомлення або шлемо нове."""
    if cb.message.photo:
        await cb.message.answer(text, reply_markup=markup)
    else:
        try:
            await cb.message.edit_text(text, reply_markup=markup)
        except Exception:
            await cb.message.answer(text, reply_markup=markup)
    await cb.answer()


@router.message(CommandStart(), F.chat.type == "private")
async def start(m: Message, state: FSMContext):
    await state.clear()
    await send_menu(m, get_lang(m.from_user.id))


@router.callback_query(F.data == "menu")
async def menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    lang = get_lang(cb.from_user.id)
    await show(cb, tr(lang, "welcome"), main_kb(lang))


@router.callback_query(F.data == "lang")
async def switch_lang(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    lang = "uk" if get_lang(cb.from_user.id) == "en" else "en"
    set_lang(cb.from_user.id, lang)
    await show(cb, tr(lang, "welcome"), main_kb(lang))


@router.callback_query(F.data == "cancel")
async def cancel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    lang = get_lang(cb.from_user.id)
    await show(cb, tr(lang, "cancelled") + "\n\n" + tr(lang, "welcome"), main_kb(lang))


@router.callback_query(F.data == "info")
async def info(cb: CallbackQuery):
    lang = get_lang(cb.from_user.id)
    await show(cb, tr(lang, "info", limit=RATE_LIMIT), back_kb(lang))


# ---------- Подання
@router.callback_query(F.data.startswith("new:"))
async def new(cb: CallbackQuery, state: FSMContext):
    lang = get_lang(cb.from_user.id)
    kind = cb.data.split(":")[1]
    if kind not in KINDS:
        return await cb.answer()
    wait = rate_left(cb.from_user.id)
    if wait:
        return await cb.answer(tr(lang, "rate", limit=RATE_LIMIT, m=wait // 60 + 1), show_alert=True)
    await state.clear()
    await state.update_data(kind=kind)
    await state.set_state(Form.category)
    await show(cb, tr(lang, "step_cat", kind=nm(KINDS, kind, lang)), cats_kb(kind, lang))


@router.callback_query(Form.category, F.data.startswith("cat:"))
async def pick_cat(cb: CallbackQuery, state: FSMContext):
    lang = get_lang(cb.from_user.id)
    await state.update_data(category=cb.data.split(":")[1])
    await state.set_state(Form.anon)
    await show(cb, tr(lang, "step_anon"),
               kb([[(tr(lang, "btn_anon"), "anon:1"), (tr(lang, "btn_signed"), "anon:0")],
                   [(tr(lang, "btn_cancel"), "cancel")]]))


def text_prompt(lang, kind):
    return tr(lang, "step_text_prop" if kind == "proposal" else "step_text")


@router.callback_query(Form.anon, F.data.startswith("anon:"))
async def pick_anon(cb: CallbackQuery, state: FSMContext):
    lang = get_lang(cb.from_user.id)
    anon = cb.data.endswith("1")
    await state.update_data(anonymous=anon)
    if anon:
        await state.set_state(Form.text)
        await show(cb, text_prompt(lang, (await state.get_data())["kind"]), cancel_kb(lang))
    else:
        await state.set_state(Form.full_name)
        await show(cb, tr(lang, "ask_name"), cancel_kb(lang))


@router.message(Form.full_name, F.text)
async def get_name(m: Message, state: FSMContext):
    lang = get_lang(m.from_user.id)
    if len(m.text) > 100:
        return await m.answer(tr(lang, "too_long"))
    await state.update_data(full_name=m.text.strip())
    await state.set_state(Form.grp)
    await m.answer(tr(lang, "ask_grp"), reply_markup=cancel_kb(lang))


@router.message(Form.grp, F.text)
async def get_grp(m: Message, state: FSMContext):
    lang = get_lang(m.from_user.id)
    if len(m.text) > 50:
        return await m.answer(tr(lang, "too_long"))
    await state.update_data(grp=m.text.strip())
    await state.set_state(Form.text)
    await m.answer(text_prompt(lang, (await state.get_data())["kind"]), reply_markup=cancel_kb(lang))


@router.message(Form.text, F.text)
async def get_text(m: Message, state: FSMContext):
    lang = get_lang(m.from_user.id)
    if len(m.text) < 15:
        return await m.answer(tr(lang, "text_short"))
    if len(m.text) > 3000:
        return await m.answer(tr(lang, "text_long"))
    await state.update_data(text=m.text.strip())
    await state.set_state(Form.attach)
    await m.answer(tr(lang, "step_attach"),
                   reply_markup=kb([[(tr(lang, "btn_skip"), "skip")], [(tr(lang, "btn_cancel"), "cancel")]]))


async def ask_confirm(target: Message, state: FSMContext, lang):
    d = await state.get_data()
    who = tr(lang, "anon") if d["anonymous"] else \
        f"👤 {escape(d['full_name'])}, {tr(lang, 'grp')} {escape(d['grp'])}"
    att = {"photo": tr(lang, "att_photo"), "document": tr(lang, "att_doc")}.get(d.get("file_type"), "—")
    await state.set_state(Form.confirm)
    await target.answer(
        f"{tr(lang, 'confirm')}\n{LINE}\n"
        f"<b>{tr(lang, 'f_type')}:</b> {nm(KINDS, d['kind'], lang)}\n"
        f"<b>{tr(lang, 'f_cat')}:</b> {nm(CATS, d['category'], lang)}\n"
        f"<b>{tr(lang, 'f_author')}:</b> {who}\n"
        f"<b>{tr(lang, 'f_attach')}:</b> {att}\n"
        f"{LINE}\n{escape(d['text'])}",
        reply_markup=kb([[(tr(lang, "btn_send"), "send")], [(tr(lang, "btn_cancel"), "cancel")]]))


@router.message(Form.attach, F.photo)
async def get_photo(m: Message, state: FSMContext):
    await state.update_data(file_id=m.photo[-1].file_id, file_type="photo")
    await ask_confirm(m, state, get_lang(m.from_user.id))


@router.message(Form.attach, F.document)
async def get_doc(m: Message, state: FSMContext):
    await state.update_data(file_id=m.document.file_id, file_type="document")
    await ask_confirm(m, state, get_lang(m.from_user.id))


@router.callback_query(Form.attach, F.data == "skip")
async def skip(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    await ask_confirm(cb.message, state, get_lang(cb.from_user.id))


@router.callback_query(Form.confirm, F.data == "send")
async def send(cb: CallbackQuery, state: FSMContext, bot: Bot):
    lang = get_lang(cb.from_user.id)
    wait = rate_left(cb.from_user.id)
    if wait:
        return await cb.answer(tr(lang, "rate", limit=RATE_LIMIT, m=wait // 60 + 1), show_alert=True)
    d = await state.get_data()
    await state.clear()
    anon = d["anonymous"]
    code = secrets.token_hex(4).upper()
    with db() as con:
        cur = con.execute(
            "INSERT INTO complaints (kind, category, anonymous, user_id, username, full_name, grp, text,"
            " file_id, file_type, secret, lang, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (d["kind"], d["category"], int(anon),
             None if anon else cb.from_user.id,
             None if anon else cb.from_user.username,
             d.get("full_name"), d.get("grp"), d["text"],
             d.get("file_id"), d.get("file_type"), code, lang, now()))
        cid = cur.lastrowid
        c = con.execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    _sent_times[cb.from_user.id].append(time.time())

    try:
        global ADMIN_CHAT_ID
        try:
            msg = await bot.send_message(ADMIN_CHAT_ID, card(c, "uk", for_admin=True), reply_markup=admin_kb(cid, anon))
        except TelegramMigrateToChat as e:  # група стала супергрупою — новий ID
            ADMIN_CHAT_ID = e.migrate_to_chat_id
            logging.warning("Адмін-група стала супергрупою, новий ID: %s", ADMIN_CHAT_ID)
            msg = await bot.send_message(ADMIN_CHAT_ID, card(c, "uk", for_admin=True), reply_markup=admin_kb(cid, anon))
        if c["file_id"]:
            sender = bot.send_photo if c["file_type"] == "photo" else bot.send_document
            await sender(ADMIN_CHAT_ID, c["file_id"], caption=f"📎 До №{cid}", reply_to_message_id=msg.message_id)
    except Exception as e:
        logging.error("Не вдалося надіслати в адмін-чат: %s", e)

    await cb.message.edit_text(
        tr(lang, "sent", kind=nm(KINDS, d["kind"], lang), cid=cid, code=code)
        + tr(lang, "sent_anon" if anon else "sent_signed"),
        reply_markup=back_kb(lang))
    await cb.answer(tr(lang, "sent_toast"))


# ---------- Перегляд
@router.callback_query(F.data == "my")
async def my(cb: CallbackQuery):
    lang = get_lang(cb.from_user.id)
    with db() as con:
        rows = con.execute("SELECT * FROM complaints WHERE user_id=? ORDER BY id DESC LIMIT 10",
                           (cb.from_user.id,)).fetchall()
    if not rows:
        return await show(cb, tr(lang, "my_empty"), back_kb(lang))
    text = tr(lang, "my_title") + "\n\n" + "\n".join(
        f"№{r['id']} · {nm(KINDS, r['kind'], lang)} · {nm(STATUSES, r['status'], lang)}" for r in rows)
    buttons = [[(tr(lang, "open", cid=r["id"]), f"open:{r['id']}")] for r in rows]
    buttons.append([(tr(lang, "btn_menu"), "menu")])
    await show(cb, text, kb(buttons))


@router.callback_query(F.data.startswith("open:"))
async def open_c(cb: CallbackQuery):
    lang = get_lang(cb.from_user.id)
    cid = int(cb.data.split(":")[1])
    with db() as con:
        c = con.execute("SELECT * FROM complaints WHERE id=? AND user_id=?", (cid, cb.from_user.id)).fetchone()
    if not c:
        return await cb.answer(tr(lang, "not_found"), show_alert=True)
    await show(cb, card(c, lang), kb([[(tr(lang, "btn_back"), "my")]]))


@router.callback_query(F.data == "check")
async def check(cb: CallbackQuery, state: FSMContext):
    lang = get_lang(cb.from_user.id)
    await state.set_state(Check.code)
    await show(cb, tr(lang, "ask_code"), cancel_kb(lang))


@router.message(Check.code, F.text)
async def check_code(m: Message, state: FSMContext):
    lang = get_lang(m.from_user.id)
    await state.clear()
    with db() as con:
        c = con.execute("SELECT * FROM complaints WHERE secret=?", (m.text.strip().upper(),)).fetchone()
    if not c:
        return await m.answer(tr(lang, "code_bad"), reply_markup=back_kb(lang))
    await m.answer(card(c, lang), reply_markup=back_kb(lang))


async def group_admins(handler, event, data):
    """Усі учасники адмін-групи автоматично мають права адміністратора."""
    msg = event.message if isinstance(event, CallbackQuery) else event
    if msg and getattr(msg, "chat", None) and msg.chat.id == ADMIN_CHAT_ID and event.from_user:
        ADMIN_IDS.add(event.from_user.id)
    return await handler(event, data)


router.message.outer_middleware(group_admins)
router.callback_query.outer_middleware(group_admins)


# ---------- Адміністрація (українською)
def is_admin(uid):
    return uid in ADMIN_IDS


@router.callback_query(F.data.startswith("st:"))
async def set_status(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Немає доступу", show_alert=True)
    _, st, cid = cb.data.split(":")
    cid = int(cid)
    with db() as con:
        con.execute("UPDATE complaints SET status=?, updated_at=? WHERE id=?", (st, now(), cid))
        c = con.execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    if not c:
        return await cb.answer("Не знайдено в базі", show_alert=True)
    await cb.message.edit_text(card(c, "uk", for_admin=True) + f"\n\n<i>Змінив: {escape(cb.from_user.full_name)}</i>",
                               reply_markup=admin_kb(cid, c["anonymous"]))
    if c["user_id"]:
        ul = c["lang"]
        try:
            await bot.send_message(c["user_id"], tr(ul, "status_changed", cid=cid, st=nm(STATUSES, st, ul)))
        except Exception:
            pass
    await cb.answer("Оновлено")


@router.callback_query(F.data.startswith("reply:"))
async def reply_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Немає доступу", show_alert=True)
    cid = int(cb.data.split(":")[1])
    await state.set_state(AdminReply.text)
    await state.update_data(cid=cid)
    await cb.message.answer(f"✍️ {escape(cb.from_user.first_name)}, напишіть відповідь на №{cid} "
                            "наступним повідомленням (або /cancel):")
    await cb.answer()


@router.message(Command("cancel"))
async def cmd_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(tr(get_lang(m.from_user.id), "cancelled"))


@router.message(AdminReply.text, F.text)
async def reply_send(m: Message, state: FSMContext, bot: Bot):
    if not is_admin(m.from_user.id):
        return
    cid = (await state.get_data())["cid"]
    await state.clear()
    with db() as con:
        con.execute("UPDATE complaints SET answer=?, status='done', updated_at=? WHERE id=?",
                    (m.text, now(), cid))
        c = con.execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    if not c:
        return await m.answer("Звернення не знайдено в базі.")
    delivered = "збережено (анонімне — автор побачить за кодом)"
    if c["user_id"]:
        ul = c["lang"]
        try:
            await bot.send_message(c["user_id"], f"{tr(ul, 'reply_title', cid=cid)}\n{LINE}\n{escape(m.text)}")
            delivered = "доставлено автору"
        except Exception:
            delivered = "не доставлено (автор заблокував бота), збережено"
    await m.answer(f"✅ Відповідь на №{cid} {delivered}.")


@router.message(Command("stats"))
async def stats(m: Message):
    if not is_admin(m.from_user.id):
        return
    with db() as con:
        total = con.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
        by_kind = con.execute("SELECT kind, COUNT(*) n FROM complaints GROUP BY kind").fetchall()
        by_st = con.execute("SELECT status, COUNT(*) n FROM complaints GROUP BY status").fetchall()
        by_cat = con.execute("SELECT category, COUNT(*) n FROM complaints GROUP BY category ORDER BY n DESC").fetchall()
    t = f"📊 <b>Статистика</b>\nВсього: <b>{total}</b>\n\n"
    t += "\n".join(f"{nm(KINDS, r['kind'], 'uk')}: {r['n']}" for r in by_kind)
    t += "\n\n" + "\n".join(f"{nm(STATUSES, r['status'], 'uk')}: {r['n']}" for r in by_st)
    t += "\n\n" + "\n".join(f"{nm(CATS, r['category'], 'uk')}: {r['n']}" for r in by_cat)
    await m.answer(t)


@router.message(Command("id"))
async def cmd_id(m: Message):
    await m.answer(f"Chat ID: <code>{m.chat.id}</code>\nYour ID / Ваш ID: <code>{m.from_user.id}</code>")


@router.message(StateFilter(Form, Check), F.chat.type == "private")
async def wrong_input(m: Message):
    await m.answer(tr(get_lang(m.from_user.id), "wrong"))


# ---------------------------------------------------------------- Запуск
async def main():
    logging.basicConfig(level=logging.INFO)
    if not BOT_TOKEN:
        raise SystemExit("Вкажіть BOT_TOKEN у змінних середовища")
    init_db()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    base_url = os.getenv("WEBHOOK_BASE") or os.getenv("RENDER_EXTERNAL_URL")
    if not base_url:  # локальний запуск
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
        return

    from aiohttp import ClientSession, web
    from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

    secret = hashlib.sha256(BOT_TOKEN.encode()).hexdigest()[:32]
    app = web.Application()
    app.router.add_get("/", lambda r: web.Response(text="OK"))
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=secret).register(app, path="/webhook")
    setup_application(app, dp, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "10000"))).start()
    await bot.set_webhook(f"{base_url.rstrip('/')}/webhook", secret_token=secret,
                          allowed_updates=dp.resolve_used_update_types())
    logging.info("Webhook встановлено: %s/webhook", base_url)

    async with ClientSession() as s:  # самопінг, щоб інстанс не засинав
        while True:
            await asyncio.sleep(600)
            try:
                await s.get(base_url, timeout=30)
            except Exception:
                pass


if __name__ == "__main__":
    asyncio.run(main())
