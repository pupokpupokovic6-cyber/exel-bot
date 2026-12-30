import os
import secrets
import logging
import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta

import psycopg2
import psycopg2.extras
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHANNEL_ID = int(os.getenv("CHANNEL_ID"))
ADMINS = {int(x) for x in os.getenv("ADMINS", "0").split(",")}
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("Set DATABASE_URL env var (Neon Postgres connection string)")

PLANS = {"month": 30, "life": None}
PRICE = {"month": 40, "life": 90}
REF_PCT = 0.10
REF_MIN = 10.0
logging.basicConfig(level=logging.INFO)

PAYMENT = {
    "btc": "bc1qd2m9n6unk2egwsl7rx7e53mfeunc5es0sr6mm9",
    "usdt_trc": "TU1eYzJBzNNg3yV1hTu2RJEFWfXzu5Uw6J",
    "usdt_bep": "0x2680EF55Df108170bED40873F36DDAC9B96c8c2D",
}

PROMPTS = {
    "claude": ("🤖 Claude", [
        ("(TOP) Fable 5.2", "60"), ("Fable 5.1", "50"),
        ("(TOP) Opus 5.5", "40"), ("Opus 5 (Cheats)", "35"),
        ("Opus 4.6-4.7", "30"), ("Opus 4.8", "25"),
        ("Haiku 5.5", "20"), ("Sonnet 5.5", "20"),
        ("Sonnet 4.6 (Thinking/Max)", "15"),
    ]),
    "chatgpt": ("🤖 ChatGPT", [
        ("(TOP) Astra 6.3", "30", "40"), ("(TOP) Astra 6.2", "40"),
        ("Sol 6.2", "35"), ("Astra 6-6.1 (MAX)", "30"),
        ("Sol 6.1", "25"), ("Luna 6", "20"), ("Luna 5.6", "15"),
    ]),
    "gemini": ("🤖 Gemini", [
        ("Argon 4", "30"), ("Flash 3.8", "20"), ("Flash-Lite 3.5", "15"),
    ]),
    "deepseek": ("🐋 DeepSeek", [("(TOP) 4.1", "10")]),
    "kimi": ("🌙 Kimi", [("K3.1 Pro", "30"), ("K3 Max", "20")]),
    "grok": ("🤖 Grok", [("4.7", "20"), ("Code/Cheat", "15")]),
    "qwen": ("🤖 Qwen", [("4 (without thinking)", "30"), ("3.8 MAX", "20")]),
}

TEXTS = {
    "en": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 AI jailbreak prompts vault.\n"
            "🔓 Private channel with working prompts for every AI.\n\n"
            "🎁 <b>NEW YEAR:</b> <s>$50</s> <b>$35/mo</b> · <s>$90</s> <b>$70 life</b>\n\n"
            "Choose an option below 👇"),
        "profile_btn": "👤 Profile",
        "price_btn": "🛒 Price list",
        "prompts_btn": "📋 Prompts",
        "pay_btn": "💳 Pay",
        "channel_btn": "📢 Channel",
        "contact_btn": "💬 Contact",
        "help_btn": "ℹ️ Help",
        "back_btn": "🔙 Back",
        "lang_btn": "🌍 Language",
        "price": ("🛒 <b>Price list</b>\n\n"
            "🔒 <b>Private vault:</b>\n"
            "• 1 Month: <s>$50</s> <b>$35</b> 🔥\n"
            "• Lifetime: <s>$90</s> <b>$70</b> 💎\n\n"
            "📋 Tap <b>Prompts</b> for the full catalogue.\n"
            "💳 Crypto only — tap <b>Pay</b> for wallets.\n"
            "📩 After payment send TxID to @shopexel."),
        "pay": ("💳 <b>Payment details</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "📩 Send TxID to @shopexel after paying."),
        "help": ("ℹ️ <b>How to use</b>\n\n"
            "1️⃣ Pick a product and pay in crypto.\n"
            "2️⃣ Send TxID to @shopexel — get your code.\n"
            "3️⃣ Send the code to this chat.\n"
            "4️⃣ Join the vault via the invite link.\n\n"
            "🛡 40-day guarantee. 💬 @shopexel"),
        "bad_code": "❌ Invalid or already used code.",
        "granted": "✅ <b>Access granted!</b>\n🔗 {link}\n\n⏳ 2 hours · 1 user.",
        "choose_ai": "📋 Pick an AI:",
        "cat_note": "\n💳 Crypto only · 📩 @shopexel",
        "profile_title": "👤 <b>Profile</b>",
        "profile_nick": "Nick",
        "profile_sub": "Subscription",
        "profile_invited": "Invited",
        "profile_balance": "Ref. balance",
        "profile_sub_none": "❌ none",
        "profile_sub_life": "💎 lifetime",
        "profile_sub_days": "🔥 {days} d.",
        "profile_sub_expired": "⏰ expired",
        "profile_your_code": "🎟 Your code",
        "profile_hint": "<i>Friend enters it in Profile → you get 10% of their purchase.</i>",
        "ref_btn": "🎁 Referral",
        "ref_menu": ("🎁 <b>Referral</b>\n\n"
            "Your code: <code>{code}</code>\n"
            "Invited: <b>{inv}</b>\n\n"
            "<b>10%</b> of friend's purchase ($4 month · $9 life)\n"
            "Withdraw from <b>${min}$</b> · DM <b>@shopexel</b>\n\n{status}"),
        "ref_status_ready": "✅ Balance <b>${bal}</b> — available. DM <b>@shopexel</b>.",
        "ref_status_need": "⏳ <b>${bal}</b> of ${min}. Need <b>${need}</b> more.",
        "ref_enter": "✏️ Send your referral code here (REF...).",
        "ref_enter_btn": "✏️ Enter code",
        "ref_ok": "✅ Referral code accepted!",
        "ref_already": "Already linked.",
        "ref_not_found": "❌ Code not found.",
        "ref_bonus": "💰 <b>+${amount}</b> — your referral bought <b>{plan}</b>!\nWithdraw from ${min} — DM @shopexel.",
        "bal_line_ready": "${bal} — <b>available to withdraw</b> · DM @shopexel",
        "bal_line_need": "${bal} · need <b>${need}</b> more",
        "lang_prompt": "🌍 Choose language:",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
    },
    "ru": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 Ассистент по джейлбрейк-промптам.\n"
            "🔓 Приватный канал с рабочими промптами для всех ИИ.\n\n"
            "🎁 <b>Новогодние скидки:</b> <s>$50</s> <b>$35/мес</b> · <s>$90</s> <b>$70 навсегда</b>\n\n"
            "Выбери действие ниже 👇"),
        "profile_btn": "👤 Профиль",
        "price_btn": "🛒 Прайс",
        "prompts_btn": "📋 Промпты",
        "pay_btn": "💳 Оплата",
        "channel_btn": "📢 Канал",
        "contact_btn": "💬 Владелец",
        "help_btn": "ℹ️ Помощь",
        "back_btn": "🔙 Назад",
        "lang_btn": "🌍 Язык",
        "price": ("🛒 <b>Прайс-лист</b>\n\n"
            "🔒 <b>Приватный канал:</b>\n"
            "• 1 месяц: <s>$50</s> <b>$35</b> 🔥\n"
            "• Навсегда: <s>$90</s> <b>$70</b> 💎\n\n"
            "📋 Жми <b>Промпты</b> — весь каталог.\n"
            "💳 Только крипта — жми <b>Оплата</b>.\n"
            "📩 После оплаты TxID в @shopexel."),
        "pay": ("💳 <b>Реквизиты</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "📩 После оплаты TxID в @shopexel."),
        "help": ("ℹ️ <b>Как пользоваться</b>\n\n"
            "1️⃣ Выбери товар и оплати криптой.\n"
            "2️⃣ Отправь TxID в @shopexel — получи код.\n"
            "3️⃣ Отправь код сюда в чат.\n"
            "4️⃣ Перейди по ссылке в канал.\n\n"
            "🛡 Гарантия 40 дней. 💬 @shopexel"),
        "bad_code": "❌ Неверный или использованный код.",
        "granted": "✅ <b>Доступ выдан!</b>\n🔗 {link}\n\n⏳ 2 часа · 1 пользователь.",
        "choose_ai": "📋 Выбери ИИ:",
        "cat_note": "\n💳 Только крипта · 📩 @shopexel",
        "profile_title": "👤 <b>Профиль</b>",
        "profile_nick": "Ник",
        "profile_sub": "Подписка",
        "profile_invited": "Приглашено",
        "profile_balance": "Реф. баланс",
        "profile_sub_none": "❌ нет",
        "profile_sub_life": "💎 навсегда",
        "profile_sub_days": "🔥 {days} дн.",
        "profile_sub_expired": "⏰ истекла",
        "profile_your_code": "🎟 Твой код",
        "profile_hint": "<i>Друг вводит его в Профиле → ты получаешь 10% с его покупки.</i>",
        "ref_btn": "🎁 Рефералка",
        "ref_menu": ("🎁 <b>Рефералка</b>\n\n"
            "Твой код: <code>{code}</code>\n"
            "Приглашено: <b>{inv}</b>\n\n"
            "<b>10%</b> с покупки друга ($4 month · $9 life)\n"
            "Вывод от <b>${min}$</b> · написать <b>@shopexel</b>\n\n{status}"),
        "ref_status_ready": "✅ Баланс <b>${bal}</b> — доступен вывод. Напиши <b>@shopexel</b>.",
        "ref_status_need": "⏳ <b>${bal}</b> из ${min}. Копи ещё <b>${need}</b>.",
        "ref_enter": "✏️ Отправь реферальный код сюда в чат (REF...).",
        "ref_enter_btn": "✏️ Ввести код",
        "ref_ok": "✅ Реф. код принят!",
        "ref_already": "Уже привязан код.",
        "ref_not_found": "❌ Код не найден.",
        "ref_bonus": "💰 <b>+${amount}</b> — твой реферал купил <b>{plan}</b>!\nВывод от ${min} — писать @shopexel.",
        "bal_line_ready": "${bal} — <b>доступно к выводу</b> · напиши @shopexel",
        "bal_line_need": "${bal} · до вывода ещё <b>${need}</b>",
        "lang_prompt": "🌍 Выбери язык:",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
    },
    "es": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 Asistente de prompts jailbreak.\n"
            "🔓 Canal privado con prompts para todas las IA.\n\n"
            "🎁 <b>Año Nuevo:</b> <s>$50</s> <b>$35/mes</b> · <s>$90</s> <b>$70 vida</b>\n\n"
            "Elige abajo 👇"),
        "profile_btn": "👤 Perfil",
        "price_btn": "🛒 Precios",
        "prompts_btn": "📋 Prompts",
        "pay_btn": "💳 Pago",
        "channel_btn": "📢 Canal",
        "contact_btn": "💬 Dueño",
        "help_btn": "ℹ️ Ayuda",
        "back_btn": "🔙 Volver",
        "lang_btn": "🌍 Idioma",
        "price": ("🛒 <b>Precios</b>\n\n"
            "🔒 <b>Canal privado:</b>\n"
            "• 1 Mes: <s>$50</s> <b>$35</b> 🔥\n"
            "• Vida: <s>$90</s> <b>$70</b> 💎\n\n"
            "📋 Pulsa <b>Prompts</b>.\n"
            "💳 Solo cripto — <b>Pago</b>.\n"
            "📩 TxID a @shopexel."),
        "pay": ("💳 <b>Datos de pago</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "📩 Envía TxID a @shopexel."),
        "help": ("ℹ️ <b>Cómo usar</b>\n\n"
            "1️⃣ Elige y paga en cripto.\n"
            "2️⃣ Envía TxID a @shopexel.\n"
            "3️⃣ Envía el código aquí.\n"
            "4️⃣ Entra al canal.\n\n"
            "🛡 Garantía 40 días. 💬 @shopexel"),
        "bad_code": "❌ Código inválido o usado.",
        "granted": "✅ <b>¡Acceso concedido!</b>\n🔗 {link}\n\n⏳ 2h · 1 usuario.",
        "choose_ai": "📋 Elige una IA:",
        "cat_note": "\n💳 Solo cripto · 📩 @shopexel",
        "profile_title": "👤 <b>Perfil</b>",
        "profile_nick": "Nick",
        "profile_sub": "Suscripción",
        "profile_invited": "Invitados",
        "profile_balance": "Saldo ref.",
        "profile_sub_none": "❌ ninguno",
        "profile_sub_life": "💎 de por vida",
        "profile_sub_days": "🔥 {days} días",
        "profile_sub_expired": "⏰ expirada",
        "profile_your_code": "🎟 Tu código",
        "profile_hint": "<i>Un amigo lo introduce en Perfil → recibes 10% de su compra.</i>",
        "ref_btn": "🎁 Referidos",
        "ref_menu": ("🎁 <b>Referidos</b>\n\n"
            "Tu código: <code>{code}</code>\n"
            "Invitados: <b>{inv}</b>\n\n"
            "<b>10%</b> de la compra de tu amigo ($4 mes · $9 vida)\n"
            "Retiro desde <b>${min}$</b> · escribe a <b>@shopexel</b>\n\n{status}"),
        "ref_status_ready": "✅ Saldo <b>${bal}</b> — disponible. Escribe a <b>@shopexel</b>.",
        "ref_status_need": "⏳ <b>${bal}</b> de ${min}. Faltan <b>${need}</b>.",
        "ref_enter": "✏️ Envía tu código de referido aquí (REF...).",
        "ref_enter_btn": "✏️ Introducir código",
        "ref_ok": "✅ ¡Código aceptado!",
        "ref_already": "Ya tienes un código vinculado.",
        "ref_not_found": "❌ Código no encontrado.",
        "ref_bonus": "💰 <b>+${amount}</b> — tu referido compró <b>{plan}</b>!\nRetiro desde ${min} — escribe a @shopexel.",
        "bal_line_ready": "${bal} — <b>disponible para retiro</b> · escribe a @shopexel",
        "bal_line_need": "${bal} · faltan <b>${need}</b>",
        "lang_prompt": "🌍 Elige idioma:",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
    },
    "zh": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 AI 越狱提示词助手。\n"
            "🔓 私密频道，全部热门 AI 提示词。\n\n"
            "🎁 <b>新年：</b> <s>$50</s> <b>$35/月</b> · <s>$90</s> <b>$70 永久</b>\n\n"
            "请选择 👇"),
        "profile_btn": "👤 个人",
        "price_btn": "🛒 价格",
        "prompts_btn": "📋 提示词",
        "pay_btn": "💳 支付",
        "channel_btn": "📢 频道",
        "contact_btn": "💬 卖家",
        "help_btn": "ℹ️ 帮助",
        "back_btn": "🔙 返回",
        "lang_btn": "🌍 语言",
        "price": ("🛒 <b>价格表</b>\n\n"
            "🔒 <b>私密频道：</b>\n"
            "• 1 个月：<s>$50</s> <b>$35</b> 🔥\n"
            "• 永久：<s>$90</s> <b>$70</b> 💎\n\n"
            "📋 点击 <b>提示词</b>。\n"
            "💳 仅加密货币 — <b>支付</b>。\n"
            "📩 TxID 发给 @shopexel。"),
        "pay": ("💳 <b>支付信息</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "📩 TxID 发 @shopexel。"),
        "help": ("ℹ️ <b>使用方法</b>\n\n"
            "1️⃣ 选择商品并付款。\n"
            "2️⃣ TxID 发 @shopexel。\n"
            "3️⃣ 在此发送代码。\n"
            "4️⃣ 点链接加入。\n\n"
            "🛡 40 天保障。💬 @shopexel"),
        "bad_code": "❌ 代码无效或已使用。",
        "granted": "✅ <b>已授权！</b>\n🔗 {link}\n\n⏳ 2 小时 · 1 人。",
        "choose_ai": "📋 选择 AI：",
        "cat_note": "\n💳 仅加密货币 · 📩 @shopexel",
        "profile_title": "👤 <b>个人资料</b>",
        "profile_nick": "昵称",
        "profile_sub": "订阅",
        "profile_invited": "已邀请",
        "profile_balance": "推荐余额",
        "profile_sub_none": "❌ 无",
        "profile_sub_life": "💎 永久",
        "profile_sub_days": "🔥 {days} 天",
        "profile_sub_expired": "⏰ 已过期",
        "profile_your_code": "🎟 你的代码",
        "profile_hint": "<i>朋友在个人资料输入 → 你获得其购买的 10%。</i>",
        "ref_btn": "🎁 推荐",
        "ref_menu": ("🎁 <b>推荐</b>\n\n"
            "你的代码：<code>{code}</code>\n"
            "已邀请：<b>{inv}</b>\n\n"
            "朋友购买的 <b>10%</b>（月 $4 · 永久 $9）\n"
            "提现起 <b>${min}$</b> · 私信 <b>@shopexel</b>\n\n{status}"),
        "ref_status_ready": "✅ 余额 <b>${bal}</b> — 可提现。私信 <b>@shopexel</b>。",
        "ref_status_need": "⏳ <b>${bal}</b> / ${min}。还需 <b>${need}</b>。",
        "ref_enter": "✏️ 请在此发送推荐代码 (REF...)。",
        "ref_enter_btn": "✏️ 输入代码",
        "ref_ok": "✅ 推荐代码已接受！",
        "ref_already": "已绑定代码。",
        "ref_not_found": "❌ 代码未找到。",
        "ref_bonus": "💰 <b>+${amount}</b> — 你的推荐购买了 <b>{plan}</b>！\n提现起 ${min} — 私信 @shopexel。",
        "bal_line_ready": "${bal} — <b>可提现</b> · 私信 @shopexel",
        "bal_line_need": "${bal} · 还需 <b>${need}</b>",
        "lang_prompt": "🌍 选择语言：",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
    },
}


class _Cur:
    def __init__(self, cur):
        self._cur = cur
    def execute(self, sql, params=None):
        if params is None:
            self._cur.execute(sql)
        else:
            self._cur.execute(sql, params)
        return self
    def fetchone(self):
        return self._cur.fetchone()
    def fetchall(self):
        return self._cur.fetchall()


@contextmanager
def conn():
    connection = psycopg2.connect(
        DATABASE_URL,
        cursor_factory=psycopg2.extras.DictCursor,
    )
    try:
        cur = connection.cursor()
        yield _Cur(cur)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init():
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS codes("
                  "id SERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, "
                  "plan TEXT, used_by BIGINT, used_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS subs("
                  "user_id BIGINT PRIMARY KEY, username TEXT, "
                  "plan TEXT, expires_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS users("
                  "user_id BIGINT PRIMARY KEY, lang TEXT, username TEXT, "
                  "first_name TEXT, started_at TEXT, ref_code TEXT, ref_by BIGINT)")
        c.execute("CREATE TABLE IF NOT EXISTS refcodes("
                  "code TEXT PRIMARY KEY, owner_id BIGINT, created_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS ref_earn("
                  "id SERIAL PRIMARY KEY, owner_id BIGINT, "
                  "buyer_id BIGINT, plan TEXT, amount REAL, at TEXT)")
        for ddl in (
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS started_at TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS ref_code TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS ref_by BIGINT",
        ):
            c.execute(ddl)


def register_user(user):
    uid = user.id
    uname = user.username or ""
    fname = user.first_name or ""
    with conn() as c:
        row = c.execute("SELECT user_id FROM users WHERE user_id=%s", (uid,)).fetchone()
        if row:
            c.execute("UPDATE users SET username=%s, first_name=%s WHERE user_id=%s",
                      (uname, fname, uid))
        else:
            c.execute("INSERT INTO users(user_id, lang, username, first_name, started_at) "
                      "VALUES (%s,%s,%s,%s,%s)",
                      (uid, None, uname, fname, datetime.utcnow().isoformat()))


def get_user(uid):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE user_id=%s", (uid,)).fetchone()


def get_lang(uid):
    r = get_user(uid)
    return r["lang"] if r and r["lang"] else "en"


def set_lang(uid, lang):
    with conn() as c:
        c.execute("UPDATE users SET lang=%s WHERE user_id=%s", (lang, uid))


def ensure_ref_code(uid):
    with conn() as c:
        r = c.execute("SELECT code FROM refcodes WHERE owner_id=%s", (uid,)).fetchone()
        if r:
            return r["code"]
        code = "REF" + secrets.token_hex(3).upper()
        c.execute("INSERT INTO refcodes(code, owner_id, created_at) VALUES (%s,%s,%s)",
                  (code, uid, datetime.utcnow().isoformat()))
        return code


def bind_ref(uid, code):
    code = code.strip().upper()
    with conn() as c:
        r = c.execute("SELECT owner_id FROM refcodes WHERE code=%s", (code,)).fetchone()
        if not r or r["owner_id"] == uid:
            return False, "not_found"
        u = c.execute("SELECT ref_by FROM users WHERE user_id=%s", (uid,)).fetchone()
        if u and u["ref_by"]:
            return False, "already"
        c.execute("UPDATE users SET ref_by=%s, ref_code=%s WHERE user_id=%s",
                  (r["owner_id"], code, uid))
        return True, r["owner_id"]


def count_invited(uid):
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM users WHERE ref_by=%s", (uid,)).fetchone()[0]


def ref_balance(uid):
    with conn() as c:
        r = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn WHERE owner_id=%s",
                      (uid,)).fetchone()
    return round(r[0], 2)


def credit_ref(buyer_id, plan):
    with conn() as c:
        u = c.execute("SELECT ref_by FROM users WHERE user_id=%s", (buyer_id,)).fetchone()
        if not u or not u["ref_by"]:
            return None
        owner = u["ref_by"]
        amount = PRICE.get(plan, 0) * REF_PCT
        if amount <= 0:
            return None
        c.execute("INSERT INTO ref_earn(owner_id, buyer_id, plan, amount, at) "
                  "VALUES (%s,%s,%s,%s,%s)",
                  (owner, buyer_id, plan, amount, datetime.utcnow().isoformat()))
    return owner, amount


def lang_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en"),
         InlineKeyboardButton("🇪🇸 Español", callback_data="lang_es")],
        [InlineKeyboardButton("🇨🇳 中文", callback_data="lang_zh"),
         InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru")],
    ])


def main_kb(lang, uid):
    t = TEXTS[lang]
    rows = [
        [InlineKeyboardButton(t["profile_btn"], callback_data="profile")],
        [InlineKeyboardButton(t["price_btn"], callback_data="price"),
         InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu")],
        [InlineKeyboardButton(t["pay_btn"], callback_data="pay"),
         InlineKeyboardButton(t["help_btn"], callback_data="help")],
        [InlineKeyboardButton(t["channel_btn"], url="https://t.me/exelshoping"),
         InlineKeyboardButton(t["contact_btn"], url="https://t.me/shopexel")],
        [InlineKeyboardButton(t["lang_btn"], callback_data="change_lang")],
    ]
    if uid in ADMINS:
        rows.insert(0, [InlineKeyboardButton("🛠 Admin", callback_data="admin_menu")])
    return InlineKeyboardMarkup(rows)


def admin_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Stats", callback_data="admin_stats"),
         InlineKeyboardButton("🎟 Codes", callback_data="admin_codes")],
        [InlineKeyboardButton("📅 Subs", callback_data="admin_subs"),
         InlineKeyboardButton("💰 Payouts", callback_data="admin_ref")],
        [InlineKeyboardButton("🧹 Reset balances", callback_data="admin_refreset")],
        [InlineKeyboardButton("➕ month", callback_data="admin_nc_month"),
         InlineKeyboardButton("➕ life", callback_data="admin_nc_life")],
        [InlineKeyboardButton("📢 Broadcast", callback_data="admin_bc"),
         InlineKeyboardButton("📩 Send", callback_data="admin_sd")],
        [InlineKeyboardButton("🔙 Menu", callback_data="menu")],
    ])


def profile_kb(lang, uid):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["ref_btn"], callback_data="ref_menu"),
         InlineKeyboardButton(t["price_btn"], callback_data="price")],
        [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
    ])


def ref_kb(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["ref_enter_btn"], callback_data="ref_enter")],
        [InlineKeyboardButton(t["back_btn"], callback_data="profile")],
    ])


def prompts_kb(lang):
    t = TEXTS[lang]
    keys = list(PROMPTS)
    rows = []
    for i in range(0, len(keys), 2):
        row = [InlineKeyboardButton(PROMPTS[k][0], callback_data=f"cat_{k}")
               for k in keys[i:i+2]]
        rows.append(row)
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def cat_text(lang, key):
    title, items = PROMPTS[key]
    lines = [f"<b>{title}</b>\n"]
    for item in items:
        if len(item) == 3:
            name, price, old = item
            lines.append(f"• {name}: <s>${old}</s> <b>${price}</b> 🔥")
        else:
            name, price = item
            lines.append(f"• {name}: <b>${price}</b>")
    lines.append(TEXTS[lang]["cat_note"])
    return "\n".join(lines)


def profile_text(uid, lang):
    t = TEXTS[lang]
    u = get_user(uid)
    name = u["first_name"] or "—"
    uname = f"@{u['username']}" if u["username"] else "—"
    with conn() as c:
        s = c.execute("SELECT plan, expires_at FROM subs WHERE user_id=%s",
                      (uid,)).fetchone()
    if not s:
        sub_line = t["profile_sub_none"]
    elif not s["expires_at"]:
        sub_line = t["profile_sub_life"]
    else:
        days = (datetime.fromisoformat(s["expires_at"]) - datetime.utcnow()).days
        sub_line = t["profile_sub_days"].format(days=days) if days >= 0 else t["profile_sub_expired"]
    invited = count_invited(uid)
    ref_code = ensure_ref_code(uid)
    bal = ref_balance(uid)
    if bal >= REF_MIN:
        bal_line = t["bal_line_ready"].format(bal=bal)
    else:
        bal_line = t["bal_line_need"].format(bal=bal, need=round(REF_MIN - bal, 2))
    return (
        f"{t['profile_title']}\n\n"
        f"┌ <b>{t['profile_nick']}:</b> {name} ({uname})\n"
        f"├ <b>{t['profile_sub']}:</b> {sub_line}\n"
        f"├ <b>{t['profile_invited']}:</b> {invited}\n"
        f"└ <b>{t['profile_balance']}:</b> {bal_line}\n\n"
        f"{t['profile_your_code']}: <code>{ref_code}</code>\n"
        f"{t['profile_hint']}"
    )


async def start(update: Update, ctx):
    register_user(update.effective_user)
    uid = update.effective_user.id
    u = get_user(uid)
    if not u or not u["lang"]:
        await update.message.reply_text(
            TEXTS["en"]["lang_start"], reply_markup=lang_kb()
        )
        return
    lang = u["lang"]
    await update.message.reply_text(
        TEXTS[lang]["welcome"], reply_markup=main_kb(lang, uid), parse_mode="HTML"
    )


async def on_button(update: Update, ctx):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data.startswith("lang_"):
        lang = data.split("_", 1)[1]
        set_lang(uid, lang)
        await q.edit_message_text(
            TEXTS[lang]["welcome"], reply_markup=main_kb(lang, uid), parse_mode="HTML"
        )
        return

    if data == "change_lang":
        await q.edit_message_text(TEXTS[get_lang(uid)]["lang_prompt"], reply_markup=lang_kb())
        return

    lang = get_lang(uid)
    t = TEXTS[lang]

    if data == "profile":
        await q.edit_message_text(
            profile_text(uid, lang), reply_markup=profile_kb(lang, uid), parse_mode="HTML"
        )
    elif data == "ref_menu":
        code = ensure_ref_code(uid)
        bal = ref_balance(uid)
        inv = count_invited(uid)
        if bal >= REF_MIN:
            st = t["ref_status_ready"].format(bal=bal)
        else:
            st = t["ref_status_need"].format(bal=bal, min=int(REF_MIN), need=round(REF_MIN - bal, 2))
        txt = t["ref_menu"].format(code=code, inv=inv, min=int(REF_MIN), status=st)
        await q.edit_message_text(txt, reply_markup=ref_kb(lang), parse_mode="HTML")
    elif data == "ref_enter":
        await q.edit_message_text(t["ref_enter"], reply_markup=ref_kb(lang))
    elif data == "price":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu"),
             InlineKeyboardButton(t["pay_btn"], callback_data="pay")],
            [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
        ])
        await q.edit_message_text(t["price"], reply_markup=kb, parse_mode="HTML")
    elif data == "pay":
        txt = t["pay"].format(
            usdt_trc=PAYMENT["usdt_trc"],
            usdt_bep=PAYMENT["usdt_bep"],
            btc=PAYMENT["btc"],
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="menu")]])
        await q.edit_message_text(txt, reply_markup=kb, parse_mode="HTML")
    elif data == "prompts_menu":
        await q.edit_message_text(t["choose_ai"], reply_markup=prompts_kb(lang))
    elif data.startswith("cat_"):
        key = data.split("_", 1)[1]
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(t["pay_btn"], callback_data="pay")],
            [InlineKeyboardButton(t["back_btn"], callback_data="prompts_menu")],
        ])
        await q.edit_message_text(cat_text(lang, key), reply_markup=kb, parse_mode="HTML")
    elif data == "help":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="menu")]])
        await q.edit_message_text(t["help"], reply_markup=kb, parse_mode="HTML")
    elif data == "menu":
        await q.edit_message_text(
            t["welcome"], reply_markup=main_kb(lang, uid), parse_mode="HTML"
        )
    elif data == "admin_menu":
        if uid not in ADMINS:
            return
        await q.edit_message_text("🛠 <b>Admin panel</b>", reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_stats":
        if uid not in ADMINS:
            return
        with conn() as c:
            tu = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            tc = c.execute("SELECT COUNT(*) FROM codes").fetchone()[0]
            uc = c.execute("SELECT COUNT(*) FROM codes WHERE used_by IS NOT NULL").fetchone()[0]
            asub = c.execute("SELECT COUNT(*) FROM subs").fetchone()[0]
            refsum = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn").fetchone()[0]
        txt = (f"📊 <b>Stats</b>\n\n👥 Users: <b>{tu}</b>\n"
               f"🎟 Codes: <b>{tc}</b> (used <b>{uc}</b>, unused <b>{tc - uc}</b>)\n"
               f"📅 Active subs: <b>{asub}</b>\n"
               f"💰 Ref payouts: <b>${round(refsum,2)}</b>")
        await q.edit_message_text(txt, reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_subs":
        if uid not in ADMINS:
            return
        with conn() as c:
            rows = c.execute("SELECT * FROM subs").fetchall()
        txt = "\n".join(
            f'{r["user_id"]} @{r["username"]} {r["plan"]} until {r["expires_at"] or "∞"}'
            for r in rows
        ) or "Empty."
        await q.edit_message_text(txt[:4000], reply_markup=admin_kb())
    elif data == "admin_ref":
        if uid not in ADMINS:
            return
        with conn() as c:
            rows = c.execute(
                "SELECT owner_id, COALESCE(SUM(amount),0) s FROM ref_earn "
                "GROUP BY owner_id ORDER BY s DESC LIMIT 15"
            ).fetchall()
        if not rows:
            txt = "Empty."
        else:
            txt = "💰 <b>Ref balances:</b>\n\n" + "\n".join(
                f'<code>{r["owner_id"]}</code> — <b>${round(r["s"],2)}</b>' for r in rows
            )
        await q.edit_message_text(txt, reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_refreset":
        if uid not in ADMINS:
            return
        with conn() as c:
            c.execute("DELETE FROM ref_earn")
        await q.edit_message_text("🧹 <b>Ref balances reset.</b>",
                                  reply_markup=admin_kb(), parse_mode="HTML")
    elif data.startswith("admin_nc_"):
        if uid not in ADMINS:
            return
        plan = "month" if data.endswith("month") else "life"
        code = "EXEL-" + secrets.token_hex(4).upper()
        with conn() as c:
            c.execute("INSERT INTO codes(code, plan) VALUES (%s,%s)", (code, plan))
        await q.edit_message_text(
            f"✅ Code: <code>{code}</code> ({plan})",
            reply_markup=admin_kb(), parse_mode="HTML"
        )
    elif data == "admin_codes":
        if uid not in ADMINS:
            return
        with conn() as c:
            rows = c.execute("SELECT * FROM codes ORDER BY id DESC LIMIT 10").fetchall()
        if not rows:
            await q.edit_message_text("No codes.", reply_markup=admin_kb())
            return
        lines = ["🎟 <b>Last 10:</b>\n"]
        kb_rows = []
        for r in rows:
            st = f"used {r['used_by']}" if r["used_by"] else "unused"
            lines.append(f"<code>{r['code']}</code> ({r['plan']}) — {st}")
            kb_rows.append([InlineKeyboardButton(f"🗑 {r['code']}", callback_data=f"delcode_{r['code']}")])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await q.edit_message_text(
            "\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML"
        )
    elif data == "admin_bc":
        if uid not in ADMINS:
            return
        await q.edit_message_text(
            "📢 Reply to any message with <code>/broadcast</code> — sends to all users.",
            reply_markup=admin_kb(), parse_mode="HTML"
        )
    elif data == "admin_sd":
        if uid not in ADMINS:
            return
        await q.edit_message_text(
            "📩 <code>/send @user text</code> — or reply + <code>/send @user</code>",
            reply_markup=admin_kb(), parse_mode="HTML"
        )
    elif data.startswith("delcode_"):
        if uid not in ADMINS:
            return
        code = data.split("_", 1)[1]
        with conn() as c:
            c.execute("DELETE FROM codes WHERE code=%s", (code,))
        await q.edit_message_text("🗑 Code deleted: " + code)


async def on_code(update: Update, ctx):
    register_user(update.effective_user)
    text = update.message.text.strip()
    up = text.upper()

    if up.startswith("EXEL-"):
        uid = update.effective_user.id
        lang = get_lang(uid)
        t = TEXTS[lang]
        with conn() as c:
            row = c.execute("SELECT * FROM codes WHERE code=%s", (up,)).fetchone()
            if not row or row["used_by"]:
                await update.message.reply_text(t["bad_code"])
                return
        try:
            link = await ctx.bot.create_chat_invite_link(
                CHANNEL_ID, member_limit=1,
                expire_date=datetime.utcnow() + timedelta(hours=2)
            )
        except Exception as e:
            logging.error("invite link failed: %s", e)
            await update.message.reply_text(
                "⚠️ Could not create invite link. DM @shopexel — code not burned."
            )
            return
        with conn() as c:
            days = PLANS[row["plan"]]
            expires = (datetime.utcnow() + timedelta(days=days)).isoformat() if days else None
            c.execute("UPDATE codes SET used_by=%s, used_at=%s WHERE code=%s",
                      (uid, datetime.utcnow().isoformat(), up))
            c.execute("INSERT INTO subs(user_id, username, plan, expires_at) "
                      "VALUES (%s,%s,%s,%s) "
                      "ON CONFLICT (user_id) DO UPDATE SET username=EXCLUDED.username, "
                      "plan=EXCLUDED.plan, expires_at=EXCLUDED.expires_at",
                      (uid, update.effective_user.username, row["plan"], expires))
        credited = credit_ref(uid, row["plan"])
        if credited:
            owner, amount = credited
            try:
                owner_lang = get_lang(owner)
                await ctx.bot.send_message(
                    owner,
                    TEXTS[owner_lang]["ref_bonus"].format(
                        amount=amount, plan=row["plan"], min=int(REF_MIN)
                    ),
                    parse_mode="HTML"
                )
            except Exception:
                pass
        await update.message.reply_text(
            t["granted"].format(link=link.invite_link), parse_mode="HTML"
        )
        return

    if up.startswith("REF"):
        uid = update.effective_user.id
        t = TEXTS[get_lang(uid)]
        ok, info = bind_ref(uid, up)
        if ok:
            await update.message.reply_text(t["ref_ok"])
        elif info == "already":
            await update.message.reply_text(t["ref_already"])
        else:
            await update.message.reply_text(t["ref_not_found"])
        return


async def kick_expired(ctx):
    now = datetime.utcnow().isoformat()
    with conn() as c:
        rows = c.execute(
            "SELECT user_id FROM subs WHERE expires_at IS NOT NULL AND expires_at < %s",
            (now,)
        ).fetchall()
    for r in rows:
        try:
            await ctx.bot.ban_chat_member(CHANNEL_ID, r["user_id"])
            await ctx.bot.unban_chat_member(CHANNEL_ID, r["user_id"])
        except Exception as e:
            logging.warning(e)
        with conn() as c:
            c.execute("DELETE FROM subs WHERE user_id=%s", (r["user_id"],))


async def newcode(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    plan = ctx.args[0] if ctx.args else "month"
    if plan not in PLANS:
        await update.message.reply_text("Plans: month, life")
        return
    code = "EXEL-" + secrets.token_hex(4).upper()
    with conn() as c:
        c.execute("INSERT INTO codes(code, plan) VALUES (%s,%s)", (code, plan))
    await update.message.reply_text(f"✅ Code: <code>{code}</code> ({plan})", parse_mode="HTML")


async def subs(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    with conn() as c:
        rows = c.execute("SELECT * FROM subs").fetchall()
    txt = "\n".join(
        f'{r["user_id"]} @{r["username"]} {r["plan"]} until {r["expires_at"]}'
        for r in rows
    ) or "empty"
    await update.message.reply_text(txt)


async def kick(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    if not ctx.args:
        await update.message.reply_text("Usage: /kick <user_id>")
        return
    try:
        uid = int(ctx.args[0])
    except ValueError:
        await update.message.reply_text("user_id must be numeric")
        return
    await ctx.bot.ban_chat_member(CHANNEL_ID, uid)
    await ctx.bot.unban_chat_member(CHANNEL_ID, uid)
    with conn() as c:
        c.execute("DELETE FROM subs WHERE user_id=%s", (uid,))
    await update.message.reply_text("kicked")


async def stats(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    with conn() as c:
        tu = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        tc = c.execute("SELECT COUNT(*) FROM codes").fetchone()[0]
        uc = c.execute("SELECT COUNT(*) FROM codes WHERE used_by IS NOT NULL").fetchone()[0]
        asub = c.execute("SELECT COUNT(*) FROM subs").fetchone()[0]
        refsum = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn").fetchone()[0]
    await update.message.reply_text(
        f"📊 <b>Bot stats</b>\n\n"
        f"👥 Users: <b>{tu}</b>\n"
        f"🎟 Codes: <b>{tc}</b>\n"
        f"✅ Used: <b>{uc}</b>\n"
        f"🔓 Unused: <b>{tc - uc}</b>\n"
        f"📅 Active subs: <b>{asub}</b>\n"
        f"💰 Ref payouts: <b>${round(refsum,2)}</b>",
        parse_mode="HTML"
    )


async def codes_cmd(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    with conn() as c:
        rows = c.execute("SELECT * FROM codes ORDER BY id DESC LIMIT 20").fetchall()
    if not rows:
        await update.message.reply_text("No codes yet.")
        return
    lines = ["🎟 <b>Last 20 codes:</b>\n"]
    kb_rows = []
    for r in rows:
        status = f"used by {r['used_by']} at {r['used_at']}" if r["used_by"] else "unused"
        lines.append(f"<code>{r['code']}</code> ({r['plan']}) — {status}")
        kb_rows.append([InlineKeyboardButton(f"🗑 {r['code']}", callback_data=f"delcode_{r['code']}")])
    await update.message.reply_text(
        "\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML"
    )


async def broadcast(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("Reply to a message with /broadcast")
        return
    with conn() as c:
        rows = c.execute("SELECT user_id FROM users").fetchall()
    sent = 0
    failed = 0
    for r in rows:
        try:
            await update.message.reply_to_message.copy(chat_id=r["user_id"])
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1
    await update.message.reply_text(f"📢 Broadcast done. Sent: {sent}, failed: {failed}")


async def send_user(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    args = list(ctx.args or [])
    reply = update.message.reply_to_message

    if reply and args:
        target = args[0]
        inline_text = " ".join(args[1:]).strip() or None
    elif len(args) >= 2:
        target = args[0]
        inline_text = " ".join(args[1:]).strip()
    else:
        await update.message.reply_text(
            "📩 Usage:\n• <code>/send @user text</code>\n• reply + <code>/send @user</code>",
            parse_mode="HTML"
        )
        return

    target = target.strip()
    if target.startswith("@"):
        with conn() as c:
            row = c.execute(
                "SELECT user_id FROM users WHERE lower(username)=lower(%s)",
                (target[1:],)
            ).fetchone()
    else:
        try:
            tid = int(target)
        except ValueError:
            await update.message.reply_text("Target must be @username or numeric id")
            return
        with conn() as c:
            row = c.execute("SELECT user_id FROM users WHERE user_id=%s", (tid,)).fetchone()

    if not row:
        await update.message.reply_text("User not found in bot users.")
        return

    try:
        if reply:
            await reply.copy(chat_id=row["user_id"])
        else:
            await ctx.bot.send_message(chat_id=row["user_id"], text=inline_text)
        await update.message.reply_text("✅ Sent to " + target)
    except Exception as e:
        await update.message.reply_text("❌ Failed: " + str(e))


async def status(update: Update, ctx):
    uid = update.effective_user.id
    lang = get_lang(uid)
    await update.message.reply_text(
        profile_text(uid, lang),
        reply_markup=profile_kb(lang, uid), parse_mode="HTML"
    )


def main():
    init()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newcode", newcode))
    app.add_handler(CommandHandler("subs", subs))
    app.add_handler(CommandHandler("kick", kick))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("codes", codes_cmd))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CommandHandler("send", send_user))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, on_code)
    )
    app.job_queue.run_repeating(kick_expired, interval=600, first=30)
    app.run_polling()


if __name__ == "__main__":
    main()
