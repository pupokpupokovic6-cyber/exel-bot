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

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY, plan TEXT, used_by INTEGER, used_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS subs(user_id INTEGER PRIMARY KEY, username TEXT, plan TEXT, expires_at TEXT)")

def main_menu_text():
    return (
        "🎄✨ <b>Welcome to ShopExel!</b> ✨🎄\n\n"
        "👋 I'm the automated assistant for AI jailbreak prompts.\n"
        "🔓 Here you get access to a private vault with working prompts for all popular AIs: "
        "Claude, ChatGPT, Gemini, DeepSeek, Grok, Qwen, Kimi.\n\n"
        "🎁 <b>NEW YEAR DISCOUNTS ARE ACTIVE!</b>\n"
        "💎 Private channel: <s>$50</s> <b>$35/month</b> or <s>$90</s> <b>$70 lifetime</b>\n"
        "⚡ Single prompts: from $15\n\n"
        "🔹 <b>Already have a code?</b> Just send it here and get your invite link.\n"
        "🔹 <b>Want to buy?</b> Tap the buttons below to check prices and info.\n\n"
        "Choose an option:"
    )

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 Price list", callback_data="price")],
        [InlineKeyboardButton("📢 Channel", url="https://t.me/exelshoping")],
        [InlineKeyboardButton("💬 Contact owner", url="https://t.me/shopexel")],
        [InlineKeyboardButton("ℹ️ Help", callback_data="help")]
    ])

async def start(update: Update, ctx):
    await update.message.reply_text(
        main_menu_text(),
        reply_markup=main_menu_keyboard(),
        parse_mode="HTML"
    )

async def button_handler(update: Update, ctx):
    query = update.callback_query
    await query.answer()

    if query.data == "price":
        price_text = (
            "🎄 <b>New Year Price List</b> 🎄\n\n"
            "🔒 <b>Private Vault (ALL AI prompts + updates):</b>\n"
            "• 1 Month: <s>$50</s> <b>$35</b> 🔥 <i>(New Year discount)</i>\n"
            "• Lifetime: <s>$90</s> <b>$70</b> 💎 <i>(New Year discount)</i>\n\n"
            "⚡ <b>Single Prompts:</b>\n"
            "• Claude / GPT / Gemini / Grok / Qwen / Kimi / DeepSeek\n"
            "• Price range: $15 – $40\n\n"
            "✅ <b>What's included:</b>\n"
            "• 40-day guarantee & replacement\n"
            "• Constant updates with new prompts\n"
            "• Setup guide for every model\n\n"
            "💳 <b>Payment:</b> Crypto only (USDT TRC20/TON/BEP20, BTC)\n"
            "📩 After payment message: @shopexel to get your access code."
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Back", callback_data="menu")]
        ])
        await query.edit_message_text(price_text, reply_markup=keyboard, parse_mode="HTML")

    elif query.data == "help":
        help_text = (
            "ℹ️ <b>How to use the bot:</b>\n\n"
            "1️⃣ Choose a product and pay via crypto.\n"
            "2️⃣ Receive your access code from @shopexel.\n"
            "3️⃣ Send the code here to the bot.\n"
            "4️⃣ Click the generated invite link and join the private vault.\n\n"
            "🛡 All purchases are covered by a 40-day replacement guarantee.\n"
            "💬 Any questions? Contact @shopexel"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Back", callback_data="menu")]
        ])
        await query.edit_message_text(help_text, reply_markup=keyboard, parse_mode="HTML")

    elif query.data == "menu":
        await query.edit_message_text(
            main_menu_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode="HTML"
        )

async def on_code(update: Update, ctx):
    text = update.message.text.strip().upper()
    uid = update.effective_user.id
    with conn() as c:
        row = c.execute("SELECT * FROM codes WHERE code=?", (text,)).fetchone()
        if not row or row["used_by"]:
            await update.message.reply_text("❌ Invalid or already used code. Contact @shopexel if you need help.")
            return
        days = PLANS[row["plan"]]
        expires = (datetime.utcnow() + timedelta(days=days)).isoformat() if days else None
        c.execute("UPDATE codes SET used_by=?, used_at=? WHERE code=?",
                  (uid, datetime.utcnow().isoformat(), text))
        c.execute("INSERT OR REPLACE INTO subs VALUES (?,?,?,?)",
                  (uid, update.effective_user.username, row["plan"], expires))
    link = await ctx.bot.create_chat_invite_link(
        CHANNEL_ID, member_limit=1,
        expire_date=datetime.utcnow() + timedelta(hours=2))
    await update.message.reply_text(
        f"✅ <b>Access granted!</b>\n🔗 Join the vault:\n{link.invite_link}\n\n"
        f"⏳ Link is valid for 2 hours and 1 user only.",
        parse_mode="HTML"
    )

async def kick_expired(ctx):
    now = datetime.utcnow().isoformat()
    with conn() as c:
        rows = c.execute("SELECT user_id FROM subs WHERE expires_at IS NOT NULL AND expires_at < ?", (now,)).fetchall()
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
    await update.message.reply_text(f"✅ Code: `{code}` ({plan})", parse_mode="Markdown")

async def subs(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    with conn() as c:
        rows = c.execute("SELECT * FROM subs").fetchall()
    txt = "\n".join(f'{r["user_id"]} @{r["username"]} {r["plan"]} до {r["expires_at"]}' for r in rows) or "empty"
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
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_code))
    app.job_queue.run_repeating(kick_expired, interval=600, first=30)
    app.run_polling()

if __name__ == "__main__":
    main()
