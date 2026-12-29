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
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init():
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY, plan TEXT, used_by INTEGER, used_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS subs(user_id INTEGER PRIMARY KEY, username TEXT, plan TEXT, expires_at TEXT)")

async def start(update: Update, ctx):
    text = (
        "👋 Welcome to ExelShop!\n\n"
        "I'm the automated assistant for AI jailbreak prompts.\n"
        "Here you can get access to a private vault with working prompts for all popular AIs.\n\n"
        "🔹 Already have a code? Just send it here.\n"
        "🔹 Want to buy? Check the price list below.\n\n"
        "Choose an option:"
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 Price list", callback_data="price")],
        [InlineKeyboardButton("📢 Channel", url="https://t.me/exelprice")],
        [InlineKeyboardButton("💬 Contact owner", url="https://t.me/shopexel")],
        [InlineKeyboardButton("ℹ️ Help", callback_data="help")]
    ])
    await update.message.reply_text(text, reply_markup=keyboard)

async def button_handler(update: Update, ctx):
    query = update.callback_query
    await query.answer()
    if query.data == "price":
        price_text = (
            "💎 Price list:\n\n"
            "• Private channel (all AI prompts) — $30/month or $65 lifetime\n"
            "• Single prompt — $15–$40 depending on model\n\n"
            "Payment: crypto only (USDT TRC20/TON/BEP20, BTC).\n"
            "After payment, send TxID to @shopexel and get your access code."
        )
        await query.edit_message_text(price_text)
    elif query.data == "help":
        help_text = (
            "ℹ️ How to use:\n"
            "1. Pay for access (contact @shopexel).\n"
            "2. Get your access code.\n"
            "3. Send the code here.\n"
            "4. Click the invite link and join the vault.\n\n"
            "If you have any issues, contact @shopexel."
        )
        await query.edit_message_text(help_text)

async def on_code(update: Update, ctx):
    text = update.message.text.strip().upper()
    uid = update.effective_user.id
    with conn() as c:
        row = c.execute("SELECT * FROM codes WHERE code=?", (text,)).fetchone()
        if not row or row["used_by"]:
            await update.message.reply_text("Invalid or used code."); return
        days = PLANS[row["plan"]]
        expires = (datetime.utcnow() + timedelta(days=days)).isoformat() if days else None
        c.execute("UPDATE codes SET used_by=?, used_at=? WHERE code=?",
                  (uid, datetime.utcnow().isoformat(), text))
        c.execute("INSERT OR REPLACE INTO subs VALUES (?,?,?,?)",
                  (uid, update.effective_user.username, row["plan"], expires))
    link = await ctx.bot.create_chat_invite_link(
        CHANNEL_ID, member_limit=1,
        expire_date=datetime.utcnow() + timedelta(hours=2))
    await update.message.reply_text(f"✅ Access granted!\nJoin the vault:\n{link.invite_link}")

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
    if update.effective_user.id not in ADMINS: return
    plan = ctx.args[0] if ctx.args else "month"
    if plan not in PLANS:
        await update.message.reply_text("Plans: month, life"); return
    code = "EXEL-" + secrets.token_hex(4).upper()
    with conn() as c:
        c.execute("INSERT INTO codes(code, plan) VALUES (?,?)", (code, plan))
    await update.message.reply_text(f"Code: {code} ({plan})")

async def subs(update: Update, ctx):
    if update.effective_user.id not in ADMINS: return
    with conn() as c:
        rows = c.execute("SELECT * FROM subs").fetchall()
    txt = "\n".join(f'{r["user_id"]} @{r["username"]} {r["plan"]} до {r["expires_at"]}' for r in rows) or "empty"
    await update.message.reply_text(txt)

async def kick(update: Update, ctx):
    if update.effective_user.id not in ADMINS: return
    uid = int(ctx.args[0])
    await ctx.bot.ban_chat_member(CHANNEL_ID, uid)
    await ctx.bot.unban_chat_member(CHANNEL_ID, uid)
    with conn() as c: c.execute("DELETE FROM subs WHERE user_id=?", (uid,))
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
