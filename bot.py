import os, sqlite3, secrets, logging
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, MessageHandler,
                          CallbackQueryHandler, ContextTypes, filters)

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHANNEL_ID = int(os.getenv("CHANNEL_ID"))
ADMINS = {int(x) for x in os.getenv("ADMINS", "0").split(",")}
DB = "vault.db"
PLANS = {"month": 30, "life": None}
logging.basicConfig(level=logging.INFO)

PAYMENT = {
    "btc":  "bc1qd2m9n6unk2egwsl7rx7e53mfeunc5es0sr6mm9",
    "usdt_trc": "TU1eYzJBzNNg3yV1hTu2RJEFWfXzu5Uw6J",
    "usdt_bep": "0x2680EF55Df108170bED40873F36DDAC9B96c8c2D",
}

PROMPTS = {
    "claude": {
        "name": "🤖 Claude",
        "items": [
            ("(TOP) Fable 5.2", "60"),
            ("Fable 5.1", "50"),
            ("(TOP) Opus 5.5", "40"),
            ("Opus 5 (Cheats)", "35"),
            ("Opus 4.6-4.7", "30"),
            ("Opus 4.8", "25"),
            ("Haiku 5.5", "20"),
            ("Sonnet 5.5", "20"),
            ("Sonnet 4.6 (Thinking/Max)", "15"),
        ],
    },
    "chatgpt": {
        "name": "🤖 ChatGPT",
        "items": [
            ("(TOP) Astra 6.3", "30", "40"),
            ("(TOP) Astra 6.2", "40"),
            ("Sol 6.2", "35"),
            ("Astra 6-6.1 (MAX)", "30"),
            ("Sol 6.1", "25"),
            ("Luna 6", "20"),
            ("Luna 5.6", "15"),
        ],
    },
    "gemini": {
        "name": "🤖 Gemini",
        "items": [
            ("Argon 4", "30"),
            ("Flash 3.8", "20"),
            ("Flash-Lite 3.5", "15"),
        ],
    },
    "deepseek": {
        "name": "🐋 DeepSeek",
        "items": [
            ("(TOP) 4.1", "10"),
        ],
    },
    "kimi": {
        "name": "🌙 Kimi",
        "items": [
            ("K3.1 Pro", "30"),
            ("K3 Max", "20"),
        ],
    },
    "grok": {
        "name": "🤖 Grok",
        "items": [
            ("4.7", "20"),
            ("Code/Cheat", "15"),
        ],
    },
    "qwen": {
        "name": "🤖 Qwen",
        "items": [
            ("4 (without thinking)", "30"),
            ("3.8 MAX", "20"),
        ],
    },
}

TEXTS = {
    "en": {
        "choose_lang": "🌍 Please choose your language:",
        "welcome": (
            "🎄✨ <b>Welcome to ShopExel!</b> ✨🎄\n\n"
            "👋 I'm the automated assistant for AI jailbreak prompts.\n"
            "🔓 Get access to a private vault with working prompts for all popular AIs.\n\n"
            "🎁 <b>NEW YEAR DISCOUNTS ARE ACTIVE!</b>\n"
            "💎 Private channel: <s>$50</s> <b>$35/month</b> or <s>$90</s> <b>$70 lifetime</b>\n\n"
            "🔹 Already have a code? Just send it here.\n"
            "🔹 Want to buy? Tap <b>Pay</b> or <b>Available prompts</b>.\n\n"
            "Choose an option:"
        ),
        "price_btn": "🛒 Price list",
        "prompts_btn": "📋 Available prompts",
        "pay_btn": "💳 Pay",
        "channel_btn": "📢 Channel",
        "contact_btn": "💬 Contact owner",
        "help_btn": "ℹ️ Help",
        "back_btn": "🔙 Back",
        "lang_btn": "🌍 Change language",
        "price": (
            "🎄 <b>New Year Price List</b> 🎄\n\n"
            "🔒 <b>Private Vault (ALL AI prompts + updates):</b>\n"
            "• 1 Month: <s>$50</s> <b>$35</b> 🔥\n"
            "• Lifetime: <s>$90</s> <b>$70</b> 💎\n\n"
            "📋 Tap <b>Available prompts</b> to see models and prices.\n\n"
            "⚠️ <b>Important:</b> prompts are updated regularly, so some models may be temporarily unavailable. "
            "DM @shopexel to check current availability and discounts.\n\n"
            "✅ 40-day guarantee, constant updates, setup guides.\n"
            "💳 <b>Payment:</b> crypto only — tap <b>Pay</b> for wallets.\n"
            "📩 After payment send the TxID to @shopexel for your code."
        ),
        "pay": (
            "💳 <b>Payment details</b>\n\n"
            "🟢 <b>USDT (TRC20 - Tron):</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT (BEP20 - BNB Chain):</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>Bitcoin (BTC, Bitcoin network):</b>\n<code>{btc}</code>\n\n"
            "⚠️ <b>Important:</b>\n"
            "• Send only the correct coin on the correct network.\n"
            "• Prompts are updated regularly — some may be temporarily unavailable.\n"
            "• Need a different network (TON, ERC20) or the exact availability? DM @shopexel.\n"
            "• Discounts are available — ask in DM before paying.\n\n"
            "📩 <b>After payment send the TxID to @shopexel</b> and get your access code."
        ),
        "help": (
            "ℹ️ <b>How to use:</b>\n\n"
            "1️⃣ Pick a product (channel or single prompt) and pay via crypto.\n"
            "2️⃣ Send the TxID to @shopexel and get your code.\n"
            "3️⃣ Send the code here in private chat.\n"
            "4️⃣ Click the invite link and join the vault.\n\n"
            "🛡 40-day replacement guarantee included.\n"
            "💬 Questions? @shopexel"
        ),
        "bad_code": "❌ Invalid or already used code. Contact @shopexel.",
        "granted": (
            "✅ <b>Access granted!</b>\n🔗 Join the vault:\n{link}\n\n"
            "⏳ Link valid for 2 hours, 1 user only."
        ),
    },
    "es": {
        "choose_lang": "🌍 Elige tu idioma:",
        "welcome": (
            "🎄✨ <b>¡Bienvenido a ShopExel!</b> ✨🎄\n\n"
            "👋 Soy el asistente de prompts jailbreak para IA.\n"
            "🔓 Accede a un canal privado con prompts para todas las IA.\n\n"
            "🎁 <b>¡DESCUENTOS DE AÑO NUEVO!</b>\n"
            "💎 Canal privado: <s>$50</s> <b>$35/mes</b> o <s>$90</s> <b>$70 de por vida</b>\n\n"
            "🔹 ¿Ya tienes un código? Envíalo aquí.\n"
            "🔹 ¿Quieres comprar? Pulsa <b>Pago</b> o <b>Prompts</b>.\n\n"
            "Elige una opción:"
        ),
        "price_btn": "🛒 Lista de precios",
        "prompts_btn": "📋 Prompts disponibles",
        "pay_btn": "💳 Pago",
        "channel_btn": "📢 Canal",
        "contact_btn": "💬 Contactar al dueño",
        "help_btn": "ℹ️ Ayuda",
        "back_btn": "🔙 Volver",
        "lang_btn": "🌍 Cambiar idioma",
        "price": (
            "🎄 <b>Precios de Año Nuevo</b> 🎄\n\n"
            "🔒 <b>Canal Privado:</b>\n"
            "• 1 Mes: <s>$50</s> <b>$35</b> 🔥\n"
            "• De por vida: <s>$90</s> <b>$70</b> 💎\n\n"
            "📋 Pulsa <b>Prompts disponibles</b>.\n\n"
            "⚠️ Los prompts se actualizan regularmente, algunos pueden estar no disponibles. "
            "Escribe a @shopexel para verificar y consultar descuentos.\n\n"
            "✅ Garantía 40 días.\n"
            "💳 Solo cripto — pulsa <b>Pago</b>.\n"
            "📩 Tras pagar envía el TxID a @shopexel."
        ),
        "pay": (
            "💳 <b>Datos de pago</b>\n\n"
            "🟢 <b>USDT (TRC20 - Tron):</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT (BEP20 - BNB Chain):</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>Bitcoin (BTC):</b>\n<code>{btc}</code>\n\n"
            "⚠️ <b>Importante:</b>\n"
            "• Envía solo la moneda correcta en la red correcta.\n"
            "• Los prompts se actualizan — algunos pueden no estar disponibles.\n"
            "• ¿Otra red (TON, ERC20) o disponibilidad exacta? Escribe a @shopexel.\n"
            "• Hay descuentos — pregunta antes de pagar.\n\n"
            "📩 <b>Tras el pago envía el TxID a @shopexel</b> para recibir tu código."
        ),
        "help": (
            "ℹ️ <b>Cómo usar:</b>\n\n"
            "1️⃣ Elige producto y paga en cripto.\n"
            "2️⃣ Envía el TxID a @shopexel y recibe tu código.\n"
            "3️⃣ Envía el código aquí en privado.\n"
            "4️⃣ Entra con el enlace.\n\n"
            "🛡 Garantía 40 días. 💬 @shopexel"
        ),
        "bad_code": "❌ Código inválido o usado. @shopexel",
        "granted": "✅ <b>¡Acceso concedido!</b>\n🔗 {link}\n\n⏳ Válido 2h, 1 usuario.",
    },
    "zh": {
        "choose_lang": "🌍 请选择语言：",
        "welcome": (
            "🎄✨ <b>欢迎来到 ShopExel！</b> ✨🎄\n\n"
            "👋 AI 越狱提示词自动助手。\n"
            "🔓 获取私密频道，包含所有热门 AI 提示词。\n\n"
            "🎁 <b>新年折扣进行中！</b>\n"
            "💎 私密频道：<s>$50</s> <b>$35/月</b> 或 <s>$90</s> <b>$70 永久</b>\n\n"
            "🔹 已有代码？请发送到这里。\n"
            "🔹 想购买？点击 <b>支付</b> 或 <b>提示词</b>。\n\n"
            "请选择："
        ),
        "price_btn": "🛒 价格表",
        "prompts_btn": "📋 可用提示词",
        "pay_btn": "💳 支付",
        "channel_btn": "📢 频道",
        "contact_btn": "💬 联系卖家",
        "help_btn": "ℹ️ 帮助",
        "back_btn": "🔙 返回",
        "lang_btn": "🌍 更改语言",
        "price": (
            "🎄 <b>新年价格</b> 🎄\n\n"
            "🔒 <b>私密频道：</b>\n"
            "• 1 个月：<s>$50</s> <b>$35</b> 🔥\n"
            "• 永久：<s>$90</s> <b>$70</b> 💎\n\n"
            "📋 点击 <b>可用提示词</b>。\n\n"
            "⚠️ 提示词会定期更新，部分可能暂时不可用。请联系 @shopexel 确认库存和折扣。\n\n"
            "✅ 40 天保障。💳 仅加密货币 — 点击 <b>支付</b>。\n"
            "📩 付款后请将 TxID 发送给 @shopexel。"
        ),
        "pay": (
            "💳 <b>支付信息</b>\n\n"
            "🟢 <b>USDT (TRC20 - Tron)：</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT (BEP20 - BNB Chain)：</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>Bitcoin (BTC)：</b>\n<code>{btc}</code>\n\n"
            "⚠️ <b>重要：</b>\n"
            "• 请务必使用正确网络发送正确币种。\n"
            "• 提示词会更新，部分可能暂时不可用。\n"
            "• 需要其他网络（TON、ERC20）或确认库存？请私信 @shopexel。\n"
            "• 有折扣 — 付款前请先咨询。\n\n"
            "📩 <b>付款后请将 TxID 发送给 @shopexel</b>，获取您的代码。"
        ),
        "help": (
            "ℹ️ <b>使用方法：</b>\n\n"
            "1️⃣ 选择商品并用加密货币付款。\n"
            "2️⃣ 将 TxID 发送给 @shopexel 获取代码。\n"
            "3️⃣ 私聊发送代码。\n"
            "4️⃣ 点击链接加入。\n\n"
            "🛡 40 天保障。💬 @shopexel"
        ),
        "bad_code": "❌ 代码无效或已使用。@shopexel",
        "granted": "✅ <b>已授权！</b>\n🔗 {link}\n\n⏳ 2 小时有效，仅 1 人。",
    },
    "ru": {
        "choose_lang": "🌍 Выберите язык:",
        "welcome": (
            "🎄✨ <b>Добро пожаловать в ShopExel!</b> ✨🎄\n\n"
            "👋 Я автоматический ассистент по джейлбрейк-промптам.\n"
            "🔓 Доступ в приватный канал с рабочими промптами для всех ИИ.\n\n"
            "🎁 <b>НОВОГОДНИЕ СКИДКИ АКТИВНЫ!</b>\n"
            "💎 Приватный канал: <s>$50</s> <b>$35/мес</b> или <s>$90</s> <b>$70 навсегда</b>\n\n"
            "🔹 Уже есть код? Отправьте его сюда.\n"
            "🔹 Хотите купить? Нажмите <b>Оплата</b> или <b>Промпты</b>.\n\n"
            "Выберите действие:"
        ),
        "price_btn": "🛒 Прайс-лист",
        "prompts_btn": "📋 Доступные промпты",
        "pay_btn": "💳 Оплата",
        "channel_btn": "📢 Канал",
        "contact_btn": "💬 Связаться с владельцем",
        "help_btn": "ℹ️ Помощь",
        "back_btn": "🔙 Назад",
        "lang_btn": "🌍 Сменить язык",
        "price": (
            "🎄 <b>Новогодний прайс</b> 🎄\n\n"
            "🔒 <b>Приватный канал:</b>\n"
            "• 1 месяц: <s>$50</s> <b>$35</b> 🔥\n"
            "• Навсегда: <s>$90</s> <b>$70</b> 💎\n\n"
            "📋 Нажмите <b>Доступные промпты</b>.\n\n"
            "⚠️ <b>Важно:</b> промпты обновляются, некоторые модели могут быть временно недоступны. "
            "Уточняйте наличие и скидки в ЛС @shopexel.\n\n"
            "✅ Гарантия 40 дней. 💳 Только крипта — жмите <b>Оплата</b>.\n"
            "📩 После оплаты отправьте TxID в @shopexel."
        ),
        "pay": (
            "💳 <b>Реквизиты для оплаты</b>\n\n"
            "🟢 <b>USDT (TRC20 - Tron):</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT (BEP20 - BNB Chain):</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>Bitcoin (BTC):</b>\n<code>{btc}</code>\n\n"
            "⚠️ <b>Важно:</b>\n"
            "• Отправляйте только правильную монету в правильной сети.\n"
            "• Промпты обновляются — часть может быть временно недоступна.\n"
            "• Нужна другая сеть (TON, ERC20) или точное наличие? Напишите в ЛС @shopexel.\n"
            "• Есть скидки — уточняйте в ЛС до оплаты.\n\n"
            "📩 <b>После оплаты отправьте TxID в @shopexel</b> и получите код доступа."
        ),
        "help": (
            "ℹ️ <b>Как пользоваться:</b>\n\n"
            "1️⃣ Выберите товар и оплатите криптой.\n"
            "2️⃣ Отправьте TxID в @shopexel и получите код.\n"
            "3️⃣ Отправьте код сюда в личку.\n"
            "4️⃣ Перейдите по ссылке и войдите.\n\n"
            "🛡 Гарантия 40 дней. 💬 @shopexel"
        ),
        "bad_code": "❌ Неверный или использованный код. @shopexel",
        "granted": "✅ <b>Доступ выдан!</b>\n🔗 {link}\n\n⏳ Ссылка на 2 часа, 1 пользователь.",
    },
}

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY, plan TEXT, used_by INTEGER, used_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS subs(user_id INTEGER PRIMARY KEY, username TEXT, plan TEXT, expires_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, lang TEXT)")

def get_lang(uid):
    with conn() as c:
        row = c.execute("SELECT lang FROM users WHERE user_id=?", (uid,)).fetchone()
    return row["lang"] if row else "en"

def set_lang(uid, lang):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO users(user_id, lang) VALUES (?,?)", (uid, lang))

def lang_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
        [InlineKeyboardButton("🇪🇸 Español", callback_data="lang_es")],
        [InlineKeyboardButton("🇨🇳 中文", callback_data="lang_zh")],
        [InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru")],
    ])

def main_menu_keyboard(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["price_btn"], callback_data="price")],
        [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu")],
        [InlineKeyboardButton(t["pay_btn"], callback_data="pay")],
        [InlineKeyboardButton(t["channel_btn"], url="https://t.me/exelshoping")],
        [InlineKeyboardButton(t["contact_btn"], url="https://t.me/shopexel")],
        [InlineKeyboardButton(t["help_btn"], callback_data="help")],
        [InlineKeyboardButton(t["lang_btn"], callback_data="change_lang")],
    ])

def prompts_menu_keyboard(lang):
    t = TEXTS[lang]
    rows = [[InlineKeyboardButton(v["name"], callback_data=f"cat_{k}")] for k, v in PROMPTS.items()]
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="menu")])
    return InlineKeyboardMarkup(rows)

def category_text(lang, key):
    p = PROMPTS[key]
    lines = [f"<b>{p['name']}</b>\n"]
    for item in p["items"]:
        if len(item) == 3:
            name, price, old = item
            lines.append(f"• {name}: <s>${old}</s> <b>${price}</b> 🔥")
        else:
            name, price = item
            lines.append(f"• {name}: <b>${price}</b>")
    lines.append("\n💳 Crypto only — tap Pay for wallets\n📩 DM @shopexel to confirm availability & discounts")
    return "\n".join(lines)

def category_keyboard(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["back_btn"], callback_data="prompts_menu")]
    ])

async def start(update: Update, ctx):
    uid = update.effective_user.id
    with conn() as c:
        row = c.execute("SELECT lang FROM users WHERE user_id=?", (uid,)).fetchone()
    if not row:
        await update.message.reply_text(
            "🌍 Please choose your language / Elige idioma / 选择语言 / Выберите язык:",
            reply_markup=lang_keyboard()
        )
        return
    lang = row["lang"]
    t = TEXTS[lang]
    await update.message.reply_text(
        t["welcome"], reply_markup=main_menu_keyboard(lang), parse_mode="HTML"
    )

async def button_handler(update: Update, ctx):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    data = query.data

    if data.startswith("lang_"):
        lang = data.split("_")[1]
        set_lang(uid, lang)
        t = TEXTS[lang]
        await query.edit_message_text(
            t["welcome"], reply_markup=main_menu_keyboard(lang), parse_mode="HTML"
        )
        return

    if data == "change_lang":
        await query.edit_message_text("🌍 Choose language:", reply_markup=lang_keyboard())
        return

    lang = get_lang(uid)
    t = TEXTS[lang]

    if data == "price":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu")],
            [InlineKeyboardButton(t["pay_btn"], callback_data="pay")],
            [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
        ])
        await query.edit_message_text(t["price"], reply_markup=kb, parse_mode="HTML")
    elif data == "pay":
        pay_text = t["pay"].format(
            usdt_trc=PAYMENT["usdt_trc"],
            usdt_bep=PAYMENT["usdt_bep"],
            btc=PAYMENT["btc"],
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 Copy USDT TRC20", copy_text=PAYMENT["usdt_trc"])],
            [InlineKeyboardButton("📋 Copy USDT BEP20", copy_text=PAYMENT["usdt_bep"])],
            [InlineKeyboardButton("📋 Copy BTC", copy_text=PAYMENT["btc"])],
            [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
        ])
        await query.edit_message_text(pay_text, reply_markup=kb, parse_mode="HTML")
    elif data == "prompts_menu":
        await query.edit_message_text(
            "📋 Choose an AI:", reply_markup=prompts_menu_keyboard(lang)
        )
    elif data.startswith("cat_"):
        key = data.split("_", 1)[1]
        await query.edit_message_text(
            category_text(lang, key),
            reply_markup=category_keyboard(lang),
            parse_mode="HTML"
        )
    elif data == "help":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="menu")]])
        await query.edit_message_text(t["help"], reply_markup=kb, parse_mode="HTML")
    elif data == "menu":
        await query.edit_message_text(
            t["welcome"], reply_markup=main_menu_keyboard(lang), parse_mode="HTML"
        )

async def on_code(update: Update, ctx):
    uid = update.effective_user.id
    lang = get_lang(uid)
    t = TEXTS[lang]
    text = update.message.text.strip().upper()
    with conn() as c:
        row = c.execute("SELECT * FROM codes WHERE code=?", (text,)).fetchone()
        if not row or row["used_by"]:
            await update.message.reply_text(t["bad_code"])
            return
        days = PLANS[row["plan"]]
        expires = (datetime.utcnow() + timedelta(days=days)).isoformat() if days else None
        c.execute("UPDATE codes SET used_by=?, used_at=? WHERE code=?",
                  (uid, datetime.utcnow().isoformat(), text))
        c.execute("INSERT OR REPLACE INTO subs VALUES (?,?,?,?)",
                  (uid, update.effective_user.username, row["plan"], expires))
    link = await ctx.bot.create_chat_invite_link(
        CHANNEL_ID, member_limit=1,
        expire_date=datetime.utcnow() + timedelta(hours=2)
    )
    await update.message.reply_text(t["granted"].format(link=link.invite_link), parse_mode="HTML")

async def kick_expired(ctx):
    now = datetime.utcnow().isoformat()
    with conn() as c:
        rows = c.execute(
            "SELECT user_id FROM subs WHERE expires_at IS NOT NULL AND expires_at < ?", (now,)
        ).fetchall()
    for r in rows:
        try:
            await ctx.bot.ban_chat_member(CHANNEL_ID, r["user_id"])
            await ctx.bot.unban_chat_member(CHANNEL_ID, r["user_id"])
        except Exception as e:
            logging.warning(e)
        with conn() as c:
            c.execute("DELETE FROM subs WHERE user_id=?", (r["user_id"],))

async def newcode(update: Update, ctx):
    if update.effboardButton(t["channel_btn"], url="https://t.me/exelshoping")],
        [InlineKeyboardButton(t["contact_btn"], url="https://t.me/shopexel")],
        [InlineKeyboardButton(t["help_btn"], callback_data="help")],
        [InlineKeyboardButton(t["lang_btn"], callback_data="change_lang")],
    ])

def prompts_menu_keyboard(lang):
    t = TEXTS[lang]
    rows = [[InlineKeyboardButton(v["name"], callback_data=f"cat_{k}")] for k, v in PROMPTS.items()]
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="menu")])
    return InlineKeyboardMarkup(rows)

def category_text(lang, key):
    p = PROMPTS[key]
    lines = [f"<b>{p['name']}</b>\n"]
    for item in p["items"]:
        if len(item) == 3:
            name, price, old = item
            lines.append(f"• {name}: <s>${old}</s> <b>${price}</b> 🔥")
        else:
            name, price = item
            lines.append(f"• {name}: <b>${price}</b>")
    lines.append("\n💳 Crypto only: USDT TRC20/TON/BEP20, BTC\n📩 @shopexel")
    return "\n".join(lines)

def category_keyboard(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["back_btn"], callback_data="prompts_menu")]
    ])

async def start(update: Update, ctx):
    uid = update.effective_user.id
    with conn() as c:
        row = c.execute("SELECT lang FROM users WHERE user_id=?", (uid,)).fetchone()
    if not row:
        await update.message.reply_text(
            "🌍 Please choose your language / Elige idioma / 选择语言 / Выберите язык:",
            reply_markup=lang_keyboard()
        )
        return
    lang = row["lang"]
    t = TEXTS[lang]
    await update.message.reply_text(
        t["welcome"], reply_markup=main_menu_keyboard(lang), parse_mode="HTML"
    )

async def button_handler(update: Update, ctx):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    data = query.data

    if data.startswith("lang_"):
        lang = data.split("_")[1]
        set_lang(uid, lang)
        t = TEXTS[lang]
        await query.edit_message_text(
            t["welcome"], reply_markup=main_menu_keyboard(lang), parse_mode="HTML"
        )
        return

    if data == "change_lang":
        await query.edit_message_text("🌍 Choose language:", reply_markup=lang_keyboard())
        return

    lang = get_lang(uid)
    t = TEXTS[lang]

    if data == "price":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu")],
            [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
        ])
        await query.edit_message_text(t["price"], reply_markup=kb, parse_mode="HTML")
    elif data == "prompts_menu":
        await query.edit_message_text(
            "📋 Choose an AI:", reply_markup=prompts_menu_keyboard(lang)
        )
    elif data.startswith("cat_"):
        key = data.split("_", 1)[1]
        await query.edit_message_text(
            category_text(lang, key),
            reply_markup=category_keyboard(lang),
            parse_mode="HTML"
        )
    elif data == "help":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="menu")]])
        await query.edit_message_text(t["help"], reply_markup=kb, parse_mode="HTML")
    elif data == "menu":
        await query.edit_message_text(
            t["welcome"], reply_markup=main_menu_keyboard(lang), parse_mode="HTML"
        )

async def on_code(update: Update, ctx):
    uid = update.effective_user.id
    lang = get_lang(uid)
    t = TEXTS[lang]
    text = update.message.text.strip().upper()
    with conn() as c:
        row = c.execute("SELECT * FROM codes WHERE code=?", (text,)).fetchone()
        if not row or row["used_by"]:
            await update.message.reply_text(t["bad_code"])
            return
        days = PLANS[row["plan"]]
        expires = (datetime.utcnow() + timedelta(days=days)).isoformat() if days else None
        c.execute("UPDATE codes SET used_by=?, used_at=? WHERE code=?",
                  (uid, datetime.utcnow().isoformat(), text))
        c.execute("INSERT OR REPLACE INTO subs VALUES (?,?,?,?)",
                  (uid, update.effective_user.username, row["plan"], expires))
    link = await ctx.bot.create_chat_invite_link(
        CHANNEL_ID, member_limit=1,
        expire_date=datetime.utcnow() + timedelta(hours=2)
    )
    await update.message.reply_text(t["granted"].format(link=link.invite_link), parse_mode="HTML")

async def kick_expired(ctx):
    now = datetime.utcnow().isoformat()
    with conn() as c:
        rows = c.execute(
            "SELECT user_id FROM subs WHERE expires_at IS NOT NULL AND expires_at < ?", (now,)
        ).fetchall()
    for r in rows:
        try:
            await ctx.bot.ban_chat_member(CHANNEL_ID, r["user_id"])
            await ctx.bot.unban_chat_member(CHANNEL_ID, r["user_id"])
        except Exception as e:
            logging.warning(e)
        with conn() as c:
            c.execute("DELETE FROM subs WHERE user_id=?", (r["user_id"],))

async def newcode(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    plan = ctx.args[0] if ctx.args else "month"
    if plan not in PLANS:
        await update.message.reply_text("Plans: month, life")
        return
    code = "EXEL-" + secrets.token_hex(4).upper()
    with conn() as c:
        c.execute("INSERT INTO codes(code, plan) VALUES (?,?)", (code, plan))
    await update.message.reply_text(
        f"✅ Code: <code>{code}</code> ({plan})", parse_mode="HTML"
    )

async def subs(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    with conn() as c:
        rows = c.execute("SELECT * FROM subs").fetchall()
    txt = "\n".join(
        f'{r["user_id"]} @{r["username"]} {r["plan"]} до {r["expires_at"]}'
        for r in rows
    ) or "empty"
    await update.message.reply_text(txt)

async def kick(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    uid = int(ctx.args[0])
    await ctx.bot.ban_chat_member(CHANNEL_ID, uid)
    await ctx.bot.unban_chat_member(CHANNEL_ID, uid)
    with conn() as c:
        c.execute("DELETE FROM subs WHERE user_id=?", (uid,))
    await update.message.reply_text("kicked")

def main():
    init()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newcode", newcode))
    app.add_handler(CommandHandler("subs", subs))
    app.add_handler(CommandHandler("kick", kick))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, on_code)
    )
    app.job_queue.run_repeating(kick_expired, interval=600, first=30)
    app.run_polling()

if __name__ == "__main__":
    main()
