import os
import secrets
import logging
import asyncio
import json
from contextlib import contextmanager
from datetime import datetime, timedelta

import psycopg2
import psycopg2.extras
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.error import RetryAfter
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHANNEL_ID = int(os.getenv("CHANNEL_ID"))
ADMINS = {int(x) for x in os.getenv("ADMINS", "0").split(",")}
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL not set")

PHOTO_WELCOME = os.getenv("PHOTO_WELCOME", "AgACAgEAAxkBAAOkazaoSp6ntqQeGwiLmSKfat_tj1UAAiANaxum6LlFsufxKN0fekcBAAMCAAN3AAM9BA")
PHOTO_MONTH = os.getenv("PHOTO_MONTH", "AgACAgEAAxkBAAOiazaoStMahgvtYWplcDi5O48T6_kAAh4Naxum6LlF1FhiDu2s700BAAMCAAN3AAM9BA")
PHOTO_LIFE = os.getenv("PHOTO_LIFE", "AgACAgEAAxkBAAOjazaoSqFAWAgjUL10s7NBewY1rdwAAh8Naxum6LlFI5Lc7KZYeSwBAAMCAAN3AAM9BA")
PHOTO_UPGRADE = os.getenv("PHOTO_UPGRADE", PHOTO_MONTH)
PHOTO_PROFILE = os.getenv("PHOTO_PROFILE", "AgACAgEAAxkBAAIBXms38nt7ReD2UwqhARlcMXpFVd0EAALIDWsbQQTARTc5yCsVQKpKAQADAgADdwADPQQ")
PHOTO_PROMPTS = os.getenv("PHOTO_PROMPTS", "AgACAgEAAxkBAAIBX2s38ntn3bdRFHKDxKQKWgtOzWlEAALJDWsbQQTARfO5Ndvs3MiGAQADAgADdwADPQQ")

TERMS_URL = "https://telegra.ph/ShopExel--Terms-of-Service-01-01"

PLANS = {"month": 30, "life": None, "upgrade": None}
PRICE = {"month": 30, "life": 70, "upgrade": 35}
REF_PCT = 0.10
REF_MIN = 10.0
TXID_COOLDOWN = 60
UPGRADE_DAYS = 7
CART_MAX = 5
CART_DISC_2 = 10
CART_DISC_3 = 15
logging.basicConfig(level=logging.INFO)

PAYMENT = {
    "btc": "bc1qd2m9n6unk2egwsl7rx7e53mfeunc5es0sr6mm9",
    "usdt_trc": "TU1eYzJBzNNg3yV1hTu2RJEFWfXzu5Uw6J",
    "usdt_bep": "0x2680EF55Df108170bED40873F36DDAC9B96c8c2D",
}

PROMPTS = {
    "claude": ("🏆 Claude", [
        ("(TOP) Fable 5.2", "70"), ("Fable 5.1", "60"),
        ("Opus 5.6", "40"), ("Opus 5.5", "30"),
        ("Opus 4.6-4.7", "20"), ("Haiku 5.5", "20"), ("Sonnet 5.5", "20"),
    ]),
    "chatgpt": ("⚡ ChatGPT", [
        ("(TOP) Astra 6.3", "40"), ("Astra 6.2", "30"),
        ("Sol 6.2", "30"), ("Sol 6.1", "20"), ("Luna 6", "15"),
    ]),
    "gemini": ("💎 Gemini", [
        ("(TOP) Neon 4", "30"), ("Argon 4", "30"),
        ("Hydrogen 4", "25"), ("Flash 3.8", "20"),
    ]),
    "deepseek": ("🐋 DeepSeek", [("(TOP) 4.1", "15")]),
    "kimi": ("🌙 Kimi", [("K3.1 Pro", "30"), ("K3 Max", "20")]),
    "grok": ("🔥 Grok", [("Universal", "20")]),
    "qwen": ("🎯 Qwen", [("4", "25"), ("3.8 MAX", "20")]),
}

PROMPT_DESCS = {
    "en": {
        "(TOP) Fable 5.2": "Flagship Claude, full unlock. Best for pro coders with long tasks.",
        "Fable 5.1": "Previous flagship, stable unlock.",
        "Opus 5.6": "Opus for hard reasoning.",
        "Opus 5.5": "Balanced Opus.",
        "Opus 4.6-4.7": "Older Opus, basic unlock.",
        "Haiku 5.5": "Light Haiku, quick replies.",
        "Sonnet 5.5": "Sonnet all-rounder.",
        "(TOP) Astra 6.3": "Fast and smart. Take it if you're a pro coder.",
        "Astra 6.2": "Stable Astra, near top.",
        "Sol 6.2": "Workhorse, faster than top tier.",
        "Sol 6.1": "Previous Sol for everyday.",
        "Luna 6": "Budget pick for simple tasks.",
        "(TOP) Neon 4": "Top Gemini, full unlock.",
        "Argon 4": "Balanced Gemini.",
        "Hydrogen 4": "Light Gemini, fast.",
        "Flash 3.8": "Fastest Gemini.",
        "(TOP) 4.1": "Top DeepSeek for code and logic.",
        "K3.1 Pro": "Kimi Pro, long texts.",
        "K3 Max": "Kimi Max, max quality.",
        "Universal": "Universal Grok prompt.",
        "4": "Qwen 4, no thinking.",
        "3.8 MAX": "Qwen MAX, denser output.",
    },
    "ru": {
        "(TOP) Fable 5.2": "Топовый Claude, полный разблок. Бери, если профи-кодер с длинными задачами.",
        "Fable 5.1": "Предыдущий флагман, стабильный анлок.",
        "Opus 5.6": "Opus для сложных рассуждений.",
        "Opus 5.5": "Сбалансированный Opus.",
        "Opus 4.6-4.7": "Старый Opus, базовая разблокировка.",
        "Haiku 5.5": "Лёгкий Haiku, быстрые ответы.",
        "Sonnet 5.5": "Sonnet-универсал.",
        "(TOP) Astra 6.3": "Быстрая и умная. Бери, если ты профи-кодер.",
        "Astra 6.2": "Стабильная Astra, почти топ.",
        "Sol 6.2": "Рабочая лошадка, быстрее топов.",
        "Sol 6.1": "Предыдущий Sol для повседневки.",
        "Luna 6": "Бюджетный вариант для простых задач.",
        "(TOP) Neon 4": "Топ Gemini, полный разблок.",
        "Argon 4": "Сбалансированный Gemini.",
        "Hydrogen 4": "Лёгкий Gemini, быстрый.",
        "Flash 3.8": "Самый быстрый Gemini.",
        "(TOP) 4.1": "Топ DeepSeek для кода и логики.",
        "K3.1 Pro": "Kimi Pro, длинные тексты.",
        "K3 Max": "Kimi Max, максимум качества.",
        "Universal": "Универсальный Grok.",
        "4": "Qwen 4, без thinking.",
        "3.8 MAX": "Qwen MAX, потолще.",
    },
    "es": {
        "(TOP) Fable 5.2": "Claude insignia, desbloqueo total. Ideal si eres pro-coder.",
        "Fable 5.1": "Flagship anterior, desbloqueo estable.",
        "Opus 5.6": "Opus para razonamiento duro.",
        "Opus 5.5": "Opus equilibrado.",
        "Opus 4.6-4.7": "Opus antiguo, desbloqueo básico.",
        "Haiku 5.5": "Haiku ligero, respuestas rápidas.",
        "Sonnet 5.5": "Sonnet todoterreno.",
        "(TOP) Astra 6.3": "Rápida e inteligente. Tómala si eres pro-coder.",
        "Astra 6.2": "Astra estable, casi top.",
        "Sol 6.2": "Caballo de batalla, más rápido que el top.",
        "Sol 6.1": "Sol anterior para uso diario.",
        "Luna 6": "Opción económica para tareas simples.",
        "(TOP) Neon 4": "Gemini top, desbloqueo total.",
        "Argon 4": "Gemini equilibrado.",
        "Hydrogen 4": "Gemini ligero, rápido.",
        "Flash 3.8": "Gemini más rápido.",
        "(TOP) 4.1": "DeepSeek top para código y lógica.",
        "K3.1 Pro": "Kimi Pro, textos largos.",
        "K3 Max": "Kimi Max, máxima calidad.",
        "Universal": "Grok universal.",
        "4": "Qwen 4, sin thinking.",
        "3.8 MAX": "Qwen MAX, más denso.",
    },
    "zh": {
        "(TOP) Fable 5.2": "Claude 旗舰，完全解锁。适合专业程序员处理长任务。",
        "Fable 5.1": "上一代旗舰，稳定解锁。",
        "Opus 5.6": "Opus 强推理。",
        "Opus 5.5": "均衡 Opus。",
        "Opus 4.6-4.7": "旧版 Opus，基础解锁。",
        "Haiku 5.5": "轻量 Haiku，快速回复。",
        "Sonnet 5.5": "Sonnet 全能型。",
        "(TOP) Astra 6.3": "又快又聪明。专业程序员首选。",
        "Astra 6.2": "稳定 Astra，接近顶级。",
        "Sol 6.2": "主力型号，比顶级更快。",
        "Sol 6.1": "上一代 Sol，日常使用。",
        "Luna 6": "简单任务的经济款。",
        "(TOP) Neon 4": "Gemini 旗舰，完全解锁。",
        "Argon 4": "均衡 Gemini。",
        "Hydrogen 4": "轻量 Gemini，快速。",
        "Flash 3.8": "最快的 Gemini。",
        "(TOP) 4.1": "DeepSeek 旗舰，代码与逻辑。",
        "K3.1 Pro": "Kimi Pro，长文本。",
        "K3 Max": "Kimi Max，最高质量。",
        "Universal": "通用 Grok。",
        "4": "Qwen 4，无 thinking。",
        "3.8 MAX": "Qwen MAX，更厚实。",
    },
}

TEXTS = {
    "en": {
        "terms_gate": "📄 <b>Terms of Service</b>\n\nBy using this bot you agree to the Terms.\nRead them before continuing.",
        "terms_open_btn": "📄 Read Terms", "terms_accept_btn": "✅ Accept",
        "terms_declined": "You must accept the Terms to use the bot.",
        "welcome": "🎄✨ <b>ShopExel</b> ✨\n━━━━━━━━━━━━━━━\n👋 AI jailbreak prompts vault\n🔓 Private channel + single prompts\n\n🎁 <b>NEW YEAR:</b> <s>$50</s> <b>$30/mo</b> · <s>$90</s> <b>$70 life</b>\n━━━━━━━━━━━━━━━\n📢 @exelshoping · 🌍 /lang · 👤 /profile\n\nPick below 👇",
        "profile_btn": "👤 Profile", "price_btn": "🛒 Price",
        "help_btn": "ℹ️ Help", "contact_btn": "💬 Contact",
        "back_btn": "🔙 Back", "prompts_btn": "📋 Prompts",
        "terms_btn": "📄 Terms", "cart_btn": "🛒 Cart",
        "month_btn": "🔥 1 Month", "life_btn": "💎 Lifetime",
        "upgrade_btn": "⬆️ Upgrade — ${price}",
        "price_title": "🛒 <b>Price list</b>\n━━━━━━━━━━━━━━━\n\nPick a plan or browse prompts:",
        "choose_ai": "📋 <b>Prompts</b>\n━━━━━━━━━━━━━━━\n\nPick an AI:",
        "cat_note": "💳 Crypto only · 📩 @shopexel",
        "month_card": "🔥 <b>1 Month — ${price}</b> (was <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 Private channel access\n🛡 40-day guarantee\n🔄 Regular updates",
        "life_card": "💎 <b>Lifetime — ${price}</b> (was <s>$90</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 Private channel forever\n🛡 40-day guarantee\n🔄 Regular updates",
        "upgrade_card": "⬆️ <b>Upgrade — ${price}</b> (was <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\nAvailable 7 days after activation.",
        "pay_text": "💳 <b>Payment</b>\nTotal: <b>${price}</b>\n━━━━━━━━━━━━━━━\n🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n🟠 <b>BTC:</b>\n<code>{btc}</code>\n\nOther crypto? DM @shopexel.\nTap <b>I paid</b> and send TxID.",
        "pay_i_paid": "✅ I paid", "pay_btn_short": "💳 Pay",
        "txid_request": "📩 Send your TxID here.",
        "txid_accepted": "✅ TxID received. Wait for check.",
        "txid_cooldown": "⏳ Too fast. Try again in a minute.",
        "order_reject": "❌ TxID failed verification. Payment may not have arrived or still processing. Issues — @shopexel.",
        "granted_month": "✅ <b>Access granted!</b>\nCode: <code>{code}</code>\n\nSend this code to the bot in private chat.",
        "granted_life": "✅ <b>Lifetime granted!</b>\nCode: <code>{code}</code>\n\nSend this code to the bot in private chat.",
        "upgrade_success": "✅ <b>Upgraded to Lifetime!</b>",
        "invite_error": "⚠️ Could not create invite link. DM @shopexel — code not burned.",
        "profile_title": "👤 <b>Profile</b>",
        "profile_nick": "Nick", "profile_sub": "Subscription",
        "profile_invited": "Invited", "profile_balance": "Ref. balance",
        "profile_sub_none": "❌ none", "profile_sub_life": "💎 lifetime",
        "profile_sub_days": "🔥 {days} d.", "profile_sub_expired": "⏰ expired",
        "profile_your_code": "🎟 Your code",
        "profile_hint": "<i>Friend enters it in Profile → you get 10%.</i>",
        "my_purchases_btn": "📦 My purchases",
        "my_purchases_title": "📦 <b>My purchases</b>\n━━━━━━━━━━━━━━━",
        "my_purchases_empty": "📦 <b>My purchases</b>\n\nNo purchases yet.",
        "purchase_channel_month": "🔒 Channel · 1 month · {status}",
        "purchase_channel_life": "🔒 Channel · lifetime",
        "purchase_channel_status": "active · {days} d.",
        "purchase_prompt_pending": "⏳ {name} — awaiting delivery",
        "purchase_prompt_delivered": "✅ {name} — tap to open",
        "purchase_prompt_replaced": "🔄 {name} — tap to open",
        "purchase_prompt_rejected": "❌ {name} — declined",
        "purchase_prompt_report": "⚠️ {name} — report in progress",
        "purchase_prompt_cancelled": "🚫 {name} — cancelled",
        "prompt_card_title": "📋 <b>{name}</b>",
        "prompt_card_model": "AI: <b>{model}</b>",
        "prompt_card_price": "Price: <b>${price}</b>",
        "prompt_card_desc": "{desc}",
        "prompt_card_note": "💳 Crypto only · delivered after check",
        "prompt_buy_btn": "💳 Buy now — ${price}",
        "prompt_cart_btn": "🛒 Add to cart — ${price}",
        "cart_added": "✅ Added to cart",
        "cart_full": "❌ Cart is full (max 5)",
        "cart_already": "Already in cart",
        "cart_title": "🛒 <b>Your cart</b>\n━━━━━━━━━━━━━━━",
        "cart_empty": "🛒 <b>Your cart</b>\n\nEmpty.",
        "cart_clear_btn": "🗑 Clear cart",
        "cart_checkout_btn": "💳 Checkout — ${total}",
        "cart_item_price": "• <b>{name}</b> — ${price}",
        "cart_subtotal": "Subtotal: <b>${sub}</b>",
        "cart_disc_line_2": "🎁 Discount -10% (2 items): <b>-${disc}</b>",
        "cart_disc_line_3": "🎁 Discount -15% (3+ items): <b>-${disc}</b>",
        "cart_total_line": "💰 Total: <b>${total}</b>",
        "cart_disc_hint": "💡 2 items → -10%, 3+ items → -15%",
        "cart_checkout_pending": "⏳ Cart order accepted. Wait for delivery — files will appear in My purchases.",
        "prompt_pending_msg": "⏳ Payment received. Wait for delivery — file will appear in My purchases.",
        "prompt_deliver_admin": "📩 Send the file (with caption/instructions) as a reply.",
        "prompt_deliver_next": "📩 Next: send file for <b>{name}</b> ({cur}/{total})",
        "prompt_delivered_user": "✅ <b>Prompt ready!</b>\n📦 {name}\nOpen: Profile → My purchases.",
        "prompt_not_working_btn": "⚠️ Not working", "prompt_cancel_btn": "🚫 Cancel",
        "prompt_report_prompt": "⚠️ Describe the problem or send a screenshot. Admin will reply or replace.",
        "prompt_report_sent": "✅ Report sent. Wait for admin.",
        "prompt_report_admin": "⚠️ <b>Report</b>\nUser: @{username} ({uid})\nPrompt: <b>{name}</b>\nOrder: #{oid}\n\n{text}",
        "prompt_cancelled": "🚫 Order cancelled.",
        "review_btn_up": "👍", "review_btn_down": "👎",
        "review_question": "⭐ How was the deal?",
        "review_thanks": "✅ Thanks for feedback!",
        "month_followup": "🎁 Liked the month? Upgrade to <b>Lifetime</b> for <b>${price}</b> — forever.",
        "month_followup_btn": "⬆️ Upgrade — ${price}",
        "ref_btn": "🎁 Referral",
        "ref_menu": "🎁 <b>Referral</b>\n\nCode: <code>{code}</code>\nInvited: <b>{inv}</b>\n\n<b>10%</b> of friend's purchase\nWithdraw from <b>${min}$</b> · DM <b>@shopexel</b>\n\n{status}",
        "ref_status_ready": "✅ Balance <b>${bal}</b> — available. DM <b>@shopexel</b>.",
        "ref_status_need": "⏳ <b>${bal}</b> of ${min}. Need <b>${need}</b> more.",
        "ref_enter": "✏️ Send your referral code (REF...).",
        "ref_enter_btn": "✏️ Enter code",
        "ref_ok": "✅ Referral accepted!", "ref_already": "Already linked.",
        "ref_not_found": "❌ Code not found.",
        "ref_bonus": "💰 <b>+${amount}</b> — referral bought <b>{plan}</b>!\nWithdraw from ${min} — DM @shopexel.",
        "bal_line_ready": "${bal} — <b>available</b> · @shopexel",
        "bal_line_need": "${bal} · need <b>${need}</b> more",
        "lang_prompt": "🌍 Choose language:",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
        "help_text": "ℹ️ <b>Help</b>\n━━━━━━━━━━━━━━━\n💳 <b>Pay:</b> pick plan, pay USDT TRC20/BEP20 or BTC, tap I paid, send TxID. Other crypto — @shopexel.\n\n📦 <b>Get product:</b> code or prompt file. Prompts → Profile → My purchases.\n\n🔓 <b>Jailbreaks</b> — prompts that make AI follow your request without standard restrictions.\n\n🎁 <b>Referral:</b> friend enters your REF in Profile, you get 10%. Withdraw from $10.",
        "find_not_found": "User not found.",
        "reminder_3d": "⏳ Subscription ends in {days} d. Renew now!",
        "reminder_0d": "⏰ Subscription ends today. Renew now!",
        "renew_btn": "🛒 Renew",
        "upgrade_not_available": "Upgrade not available.",
        "code_bad": "❌ Invalid or already used code.",
        "code_granted": "✅ <b>Access granted!</b>\n🔗 {link}\n\n⏳ 2 hours · 1 user.",
        "promo_btn": "🎟 Promo", "promo_active": "🎟 Promo: -{pct}%",
        "promo_enter": "✏️ Send your promo code.",
        "promo_enter_btn": "✏️ Enter promo",
        "promo_ok": "✅ Promo -{pct}% applied!",
        "promo_bad": "❌ Promo not found or expired.",
        "promo_had": "Already applied.",
        "promo_limit": "❌ Promo limit reached.",
        "promo_admin_new": "Send: USES DAYS (0 0 = unlimited). Example: 10 7",
        "promo_admin_bad": "Bad format. Send: USES DAYS",
        "promo_admin_created": "✅ Promo: <code>{code}</code> · -{pct}% · uses {uses} · days {days}",
        "promo_list_title": "🎟 <b>Promos</b>",
        "promo_deleted": "🗑 Deleted: {code}",
        "promo_none": "No promos.",
    },
    "ru": {
        "terms_gate": "📄 <b>Условия использования</b>\n\nПользуясь ботом, вы соглашаетесь с условиями.\nПрочитайте перед продолжением.",
        "terms_open_btn": "📄 Открыть условия", "terms_accept_btn": "✅ Согласен",
        "terms_declined": "Нужно принять условия, чтобы пользоваться ботом.",
        "welcome": "🎄✨ <b>ShopExel</b> ✨\n━━━━━━━━━━━━━━━\n👋 Ассистент по джейлбрейк-промптам\n🔓 Приватный канал + одиночные промпты\n\n🎁 <b>Новогодние скидки:</b> <s>$50</s> <b>$30/мес</b> · <s>$90</s> <b>$70 навсегда</b>\n━━━━━━━━━━━━━━━\n📢 @exelshoping · 🌍 /lang · 👤 /profile\n\nВыбери действие 👇",
        "profile_btn": "👤 Профиль", "price_btn": "🛒 Прайс",
        "help_btn": "ℹ️ Помощь", "contact_btn": "💬 Владелец",
        "back_btn": "🔙 Назад", "prompts_btn": "📋 Промпты",
        "terms_btn": "📄 Условия", "cart_btn": "🛒 Корзина",
        "month_btn": "🔥 1 месяц", "life_btn": "💎 Навсегда",
        "upgrade_btn": "⬆️ Апгрейд — ${price}",
        "price_title": "🛒 <b>Прайс-лист</b>\n━━━━━━━━━━━━━━━\n\nВыбери тариф или промпты:",
        "choose_ai": "📋 <b>Промпты</b>\n━━━━━━━━━━━━━━━\n\nВыбери ИИ:",
        "cat_note": "💳 Только крипта · 📩 @shopexel",
        "month_card": "🔥 <b>1 месяц — ${price}</b> (было <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 Приватный канал\n🛡 Гарантия 40 дней\n🔄 Обновления",
        "life_card": "💎 <b>Навсегда — ${price}</b> (было <s>$90</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 Приватный канал навсегда\n🛡 Гарантия 40 дней\n🔄 Обновления",
        "upgrade_card": "⬆️ <b>Апгрейд — ${price}</b> (было <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\nДоступно 7 дней после активации месяца.",
        "pay_text": "💳 <b>Реквизиты</b>\nИтого: <b>${price}</b>\n━━━━━━━━━━━━━━━\n🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n🟠 <b>BTC:</b>\n<code>{btc}</code>\n\nДругая крипта? @shopexel.\nЖми <b>Я оплатил</b> и отправь TxID.",
        "pay_i_paid": "✅ Я оплатил", "pay_btn_short": "💳 Оплатить",
        "txid_request": "📩 Отправь TxID сюда.",
        "txid_accepted": "✅ TxID получен. Жди проверки.",
        "txid_cooldown": "⏳ Слишком быстро. Через минуту.",
        "order_reject": "❌ TxID не прошло проверку. Оплата возможно не прошла или в обработке. Проблемы — @shopexel.",
        "granted_month": "✅ <b>Доступ выдан!</b>\nКод: <code>{code}</code>\n\nОтправь код боту в личку.",
        "granted_life": "✅ <b>Доступ навсегда!</b>\nКод: <code>{code}</code>\n\nОтправь код боту в личку.",
        "upgrade_success": "✅ <b>Апгрейд до навсегда!</b>",
        "invite_error": "⚠️ Не удалось создать ссылку. @shopexel — код не сгорел.",
        "profile_title": "👤 <b>Профиль</b>",
        "profile_nick": "Ник", "profile_sub": "Подписка",
        "profile_invited": "Приглашено", "profile_balance": "Реф. баланс",
        "profile_sub_none": "❌ нет", "profile_sub_life": "💎 навсегда",
        "profile_sub_days": "🔥 {days} дн.", "profile_sub_expired": "⏰ истекла",
        "profile_your_code": "🎟 Твой код",
        "profile_hint": "<i>Друг вводит в Профиле → ты получаешь 10%.</i>",
        "my_purchases_btn": "📦 Мои покупки",
        "my_purchases_title": "📦 <b>Мои покупки</b>\n━━━━━━━━━━━━━━━",
        "my_purchases_empty": "📦 <b>Мои покупки</b>\n\nПокупок пока нет.",
        "purchase_channel_month": "🔒 Канал · 1 месяц · {status}",
        "purchase_channel_life": "🔒 Канал · навсегда",
        "purchase_channel_status": "активен · {days} дн.",
        "purchase_prompt_pending": "⏳ {name} — ожидайте промпт",
        "purchase_prompt_delivered": "✅ {name} — открыть",
        "purchase_prompt_replaced": "🔄 {name} — открыть",
        "purchase_prompt_rejected": "❌ {name} — отклонён",
        "purchase_prompt_report": "⚠️ {name} — заявка в работе",
        "purchase_prompt_cancelled": "🚫 {name} — отменён",
        "prompt_card_title": "📋 <b>{name}</b>",
        "prompt_card_model": "ИИ: <b>{model}</b>",
        "prompt_card_price": "Цена: <b>${price}</b>",
        "prompt_card_desc": "{desc}",
        "prompt_card_note": "💳 Только крипта · выдача после проверки",
        "prompt_buy_btn": "💳 Купить — ${price}",
        "prompt_cart_btn": "🛒 В корзину — ${price}",
        "cart_added": "✅ Добавлено в корзину",
        "cart_full": "❌ Корзина полна (макс 5)",
        "cart_already": "Уже в корзине",
        "cart_title": "🛒 <b>Корзина</b>\n━━━━━━━━━━━━━━━",
        "cart_empty": "🛒 <b>Корзина</b>\n\nПусто.",
        "cart_clear_btn": "🗑 Очистить корзину",
        "cart_checkout_btn": "💳 Оформить — ${total}",
        "cart_item_price": "• <b>{name}</b> — ${price}",
        "cart_subtotal": "Подытог: <b>${sub}</b>",
        "cart_disc_line_2": "🎁 Скидка -10% (2 шт): <b>-${disc}</b>",
        "cart_disc_line_3": "🎁 Скидка -15% (3+ шт): <b>-${disc}</b>",
        "cart_total_line": "💰 Итого: <b>${total}</b>",
        "cart_disc_hint": "💡 2 шт → -10%, 3+ шт → -15%",
        "cart_checkout_pending": "⏳ Заказ принят. Жди — файлы придут в «Мои покупки».",
        "prompt_pending_msg": "⏳ Оплата принята. Жди — файл появится в «Мои покупки».",
        "prompt_deliver_admin": "📩 Отправь файл (с подписью/инструкцией) реплаем.",
        "prompt_deliver_next": "📩 Следующий: файл для <b>{name}</b> ({cur}/{total})",
        "prompt_delivered_user": "✅ <b>Промпт готов!</b>\n📦 {name}\nОткрыть: Профиль → Мои покупки.",
        "prompt_not_working_btn": "⚠️ Не работает", "prompt_cancel_btn": "🚫 Отмена",
        "prompt_report_prompt": "⚠️ Опиши проблему или скинь скрин. Админ ответит или заменит.",
        "prompt_report_sent": "✅ Заявка отправлена. Жди.",
        "prompt_report_admin": "⚠️ <b>Заявка</b>\nЮзер: @{username} ({uid})\nПромпт: <b>{name}</b>\nЗаказ: #{oid}\n\n{text}",
        "prompt_cancelled": "🚫 Заказ отменён.",
        "review_btn_up": "👍", "review_btn_down": "👎",
        "review_question": "⭐ Как прошла сделка?",
        "review_thanks": "✅ Спасибо за отзыв!",
        "month_followup": "🎁 Понравился месяц? Перейди на <b>Lifetime</b> за <b>${price}</b> — навсегда.",
        "month_followup_btn": "⬆️ Апгрейд — ${price}",
        "ref_btn": "🎁 Рефералка",
        "ref_menu": "🎁 <b>Рефералка</b>\n\nКод: <code>{code}</code>\nПриглашено: <b>{inv}</b>\n\n<b>10%</b> с покупки друга\nВывод от <b>${min}$</b> · <b>@shopexel</b>\n\n{status}",
        "ref_status_ready": "✅ Баланс <b>${bal}</b> — доступен. Напиши <b>@shopexel</b>.",
        "ref_status_need": "⏳ <b>${bal}</b> из ${min}. Копи ещё <b>${need}</b>.",
        "ref_enter": "✏️ Отправь реф-код (REF...).",
        "ref_enter_btn": "✏️ Ввести код",
        "ref_ok": "✅ Реф. код принят!", "ref_already": "Уже привязан.",
        "ref_not_found": "❌ Код не найден.",
        "ref_bonus": "💰 <b>+${amount}</b> — реферал купил <b>{plan}</b>!\nВывод от ${min} — @shopexel.",
        "bal_line_ready": "${bal} — <b>к выводу</b> · @shopexel",
        "bal_line_need": "${bal} · до вывода ещё <b>${need}</b>",
        "lang_prompt": "🌍 Выбери язык:",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
        "help_text": "ℹ️ <b>Помощь</b>\n━━━━━━━━━━━━━━━\n💳 <b>Оплата:</b> выбери тариф, оплати USDT TRC20/BEP20 или BTC, жми Я оплатил, отправь TxID. Другая крипта — @shopexel.\n\n📦 <b>Получение:</b> код или файл. Промпты → Профиль → Мои покупки.\n\n🔓 <b>Джейлбрейки</b> — промпты, заставляющие ИИ выполнять запросы без ограничений.\n\n🎁 <b>Реферал:</b> друг вводит твой REF в Профиле, ты получаешь 10%. Вывод от $10.",
        "find_not_found": "Юзер не найден.",
        "reminder_3d": "⏳ Подписка кончается через {days} дн. Продли!",
        "reminder_0d": "⏰ Подписка кончается сегодня. Продли!",
        "renew_btn": "🛒 Продлить",
        "upgrade_not_available": "Апгрейд недоступен.",
        "code_bad": "❌ Неверный или использованный код.",
        "code_granted": "✅ <b>Доступ выдан!</b>\n🔗 {link}\n\n⏳ 2 часа · 1 пользователь.",
        "promo_btn": "🎟 Промокод", "promo_active": "🎟 Промокод: -{pct}%",
        "promo_enter": "✏️ Отправь промокод.",
        "promo_enter_btn": "✏️ Ввести промокод",
        "promo_ok": "✅ Промокод -{pct}% применён!",
        "promo_bad": "❌ Промокод не найден или истёк.",
        "promo_had": "Уже применён.",
        "promo_limit": "❌ Лимит исчерпан.",
        "promo_admin_new": "Отправь: ИСПОЛЬЗОВАНИЯ ДНИ (0 0 = без лимита). Пример: 10 7",
        "promo_admin_bad": "Неверный формат. Отправь: ИСПОЛЬЗОВАНИЯ ДНИ",
        "promo_admin_created": "✅ Промокод: <code>{code}</code> · -{pct}% · исп. {uses} · дней {days}",
        "promo_list_title": "🎟 <b>Промокоды</b>",
        "promo_deleted": "🗑 Удалён: {code}",
        "promo_none": "Промокодов нет.",
    },
    "es": {
        "terms_gate": "📄 <b>Términos de servicio</b>\n\nAl usar el bot aceptas los términos.\nLéelos antes de continuar.",
        "terms_open_btn": "📄 Leer términos", "terms_accept_btn": "✅ Aceptar",
        "terms_declined": "Debes aceptar los términos.",
        "welcome": "🎄✨ <b>ShopExel</b> ✨\n━━━━━━━━━━━━━━━\n👋 Asistente de prompts jailbreak\n🔓 Canal privado + prompts individuales\n\n🎁 <b>Año Nuevo:</b> <s>$50</s> <b>$30/mes</b> · <s>$90</s> <b>$70 vida</b>\n━━━━━━━━━━━━━━━\n📢 @exelshoping · 🌍 /lang · 👤 /profile\n\nElige 👇",
        "profile_btn": "👤 Perfil", "price_btn": "🛒 Precios",
        "help_btn": "ℹ️ Ayuda", "contact_btn": "💬 Dueño",
        "back_btn": "🔙 Volver", "prompts_btn": "📋 Prompts",
        "terms_btn": "📄 Términos", "cart_btn": "🛒 Carrito",
        "month_btn": "🔥 1 Mes", "life_btn": "💎 Vida",
        "upgrade_btn": "⬆️ Mejorar — ${price}",
        "price_title": "🛒 <b>Precios</b>\n━━━━━━━━━━━━━━━\n\nElige plan o prompts:",
        "choose_ai": "📋 <b>Prompts</b>\n━━━━━━━━━━━━━━━\n\nElige IA:",
        "cat_note": "💳 Solo cripto · 📩 @shopexel",
        "month_card": "🔥 <b>1 Mes — ${price}</b> (antes <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 Canal privado\n🛡 Garantía 40 días\n🔄 Actualizaciones",
        "life_card": "💎 <b>Vida — ${price}</b> (antes <s>$90</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 Canal para siempre\n🛡 Garantía 40 días\n🔄 Actualizaciones",
        "upgrade_card": "⬆️ <b>Mejorar — ${price}</b> (antes <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\nSolo 7 días tras activar.",
        "pay_text": "💳 <b>Pago</b>\nTotal: <b>${price}</b>\n━━━━━━━━━━━━━━━\n🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n🟠 <b>BTC:</b>\n<code>{btc}</code>\n\nOtra cripto? @shopexel.\nPulsa <b>Pagué</b> y envía TxID.",
        "pay_i_paid": "✅ Pagué", "pay_btn_short": "💳 Pagar",
        "txid_request": "📩 Envía tu TxID aquí.",
        "txid_accepted": "✅ TxID recibido. Espera revisión.",
        "txid_cooldown": "⏳ Demasiado rápido. Un minuto.",
        "order_reject": "❌ TxID no pasó la verificación. Pago puede no haber llegado o en proceso. Dudas — @shopexel.",
        "granted_month": "✅ <b>¡Acceso concedido!</b>\nCódigo: <code>{code}</code>\n\nEnvía el código al bot en privado.",
        "granted_life": "✅ <b>¡Acceso vitalicio!</b>\nCódigo: <code>{code}</code>\n\nEnvía el código al bot en privado.",
        "upgrade_success": "✅ <b>¡Mejorado a Vida!</b>",
        "invite_error": "⚠️ No se pudo crear el enlace. @shopexel — código no quemado.",
        "profile_title": "👤 <b>Perfil</b>",
        "profile_nick": "Nick", "profile_sub": "Suscripción",
        "profile_invited": "Invitados", "profile_balance": "Saldo ref.",
        "profile_sub_none": "❌ ninguno", "profile_sub_life": "💎 de por vida",
        "profile_sub_days": "🔥 {days} días", "profile_sub_expired": "⏰ expirada",
        "profile_your_code": "🎟 Tu código",
        "profile_hint": "<i>Amigo lo introduce en Perfil → recibes 10%.</i>",
        "my_purchases_btn": "📦 Mis compras",
        "my_purchases_title": "📦 <b>Mis compras</b>\n━━━━━━━━━━━━━━━",
        "my_purchases_empty": "📦 <b>Mis compras</b>\n\nSin compras.",
        "purchase_channel_month": "🔒 Canal · 1 mes · {status}",
        "purchase_channel_life": "🔒 Canal · de por vida",
        "purchase_channel_status": "activo · {days} d.",
        "purchase_prompt_pending": "⏳ {name} — esperando",
        "purchase_prompt_delivered": "✅ {name} — abrir",
        "purchase_prompt_replaced": "🔄 {name} — abrir",
        "purchase_prompt_rejected": "❌ {name} — rechazado",
        "purchase_prompt_report": "⚠️ {name} — reporte en curso",
        "purchase_prompt_cancelled": "🚫 {name} — cancelado",
        "prompt_card_title": "📋 <b>{name}</b>",
        "prompt_card_model": "IA: <b>{model}</b>",
        "prompt_card_price": "Precio: <b>${price}</b>",
        "prompt_card_desc": "{desc}",
        "prompt_card_note": "💳 Solo cripto · entrega tras revisar",
        "prompt_buy_btn": "💳 Comprar — ${price}",
        "prompt_cart_btn": "🛒 Al carrito — ${price}",
        "cart_added": "✅ Añadido al carrito",
        "cart_full": "❌ Carrito lleno (máx 5)",
        "cart_already": "Ya en el carrito",
        "cart_title": "🛒 <b>Tu carrito</b>\n━━━━━━━━━━━━━━━",
        "cart_empty": "🛒 <b>Tu carrito</b>\n\nVacío.",
        "cart_clear_btn": "🗑 Vaciar carrito",
        "cart_checkout_btn": "💳 Pagar — ${total}",
        "cart_item_price": "• <b>{name}</b> — ${price}",
        "cart_subtotal": "Subtotal: <b>${sub}</b>",
        "cart_disc_line_2": "🎁 Descuento -10% (2): <b>-${disc}</b>",
        "cart_disc_line_3": "🎁 Descuento -15% (3+): <b>-${disc}</b>",
        "cart_total_line": "💰 Total: <b>${total}</b>",
        "cart_disc_hint": "💡 2 → -10%, 3+ → -15%",
        "cart_checkout_pending": "⏳ Pedido aceptado. Espera — archivos en Mis compras.",
        "prompt_pending_msg": "⏳ Pago recibido. Espera — archivo en Mis compras.",
        "prompt_deliver_admin": "📩 Envía el archivo (con leyenda/instrucciones) como respuesta.",
        "prompt_deliver_next": "📩 Siguiente: archivo para <b>{name}</b> ({cur}/{total})",
        "prompt_delivered_user": "✅ <b>¡Prompt listo!</b>\n📦 {name}\nAbrir: Perfil → Mis compras.",
        "prompt_not_working_btn": "⚠️ No funciona", "prompt_cancel_btn": "🚫 Cancelar",
        "prompt_report_prompt": "⚠️ Describe el problema o envía captura. El admin responderá o reemplazará.",
        "prompt_report_sent": "✅ Reporte enviado.",
        "prompt_report_admin": "⚠️ <b>Reporte</b>\nUsuario: @{username} ({uid})\nPrompt: <b>{name}</b>\nPedido: #{oid}\n\n{text}",
        "prompt_cancelled": "🚫 Pedido cancelado.",
        "review_btn_up": "👍", "review_btn_down": "👎",
        "review_question": "⭐ ¿Cómo fue la transacción?",
        "review_thanks": "✅ ¡Gracias!",
        "month_followup": "🎁 ¿Te gustó el mes? Mejora a <b>Vida</b> por <b>${price}</b> — para siempre.",
        "month_followup_btn": "⬆️ Mejorar — ${price}",
        "ref_btn": "🎁 Referidos",
        "ref_menu": "🎁 <b>Referidos</b>\n\nCódigo: <code>{code}</code>\nInvitados: <b>{inv}</b>\n\n<b>10%</b> de la compra\nRetiro desde <b>${min}$</b> · <b>@shopexel</b>\n\n{status}",
        "ref_status_ready": "✅ Saldo <b>${bal}</b> — disponible. @shopexel.",
        "ref_status_need": "⏳ <b>${bal}</b> de ${min}. Faltan <b>${need}</b>.",
        "ref_enter": "✏️ Envía tu código (REF...).",
        "ref_enter_btn": "✏️ Introducir código",
        "ref_ok": "✅ ¡Código aceptado!", "ref_already": "Ya vinculado.",
        "ref_not_found": "❌ Código no encontrado.",
        "ref_bonus": "💰 <b>+${amount}</b> — tu referido compró <b>{plan}</b>!\nRetiro desde ${min}.",
        "bal_line_ready": "${bal} — <b>disponible</b> · @shopexel",
        "bal_line_need": "${bal} · faltan <b>${need}</b>",
        "lang_prompt": "🌍 Elige idioma:",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
        "help_text": "ℹ️ <b>Ayuda</b>\n━━━━━━━━━━━━━━━\n💳 <b>Pago:</b> elige plan, paga USDT TRC20/BEP20 o BTC, pulsa Pagué y envía TxID. Otra cripto — @shopexel.\n\n📦 <b>Recibir:</b> código o archivo. Prompts → Perfil → Mis compras.\n\n🔓 <b>Jailbreaks</b> — prompts que hacen a la IA seguir tu solicitud sin restricciones.\n\n🎁 <b>Referido:</b> amigo introduce tu REF en Perfil, recibes 10%. Retiro desde $10.",
        "find_not_found": "Usuario no encontrado.",
        "reminder_3d": "⏳ Suscripción termina en {days} d. ¡Renueva!",
        "reminder_0d": "⏰ Suscripción termina hoy. ¡Renueva!",
        "renew_btn": "🛒 Renovar",
        "upgrade_not_available": "Mejora no disponible.",
        "code_bad": "❌ Código inválido o usado.",
        "code_granted": "✅ <b>¡Acceso concedido!</b>\n🔗 {link}\n\n⏳ 2h · 1 usuario.",
        "promo_btn": "🎟 Promo", "promo_active": "🎟 Promo: -{pct}%",
        "promo_enter": "✏️ Envía tu código promo.",
        "promo_enter_btn": "✏️ Introducir promo",
        "promo_ok": "✅ ¡Promo -{pct}% aplicada!",
        "promo_bad": "❌ Promo no encontrada o expirada.",
        "promo_had": "Ya aplicada.",
        "promo_limit": "❌ Límite de promo alcanzado.",
        "promo_admin_new": "Envía: USOS DÍAS (0 0 = ilimitado). Ej: 10 7",
        "promo_admin_bad": "Formato inválido. Envía: USOS DÍAS",
        "promo_admin_created": "✅ Promo: <code>{code}</code> · -{pct}% · usos {uses} · días {days}",
        "promo_list_title": "🎟 <b>Promos</b>",
        "promo_deleted": "🗑 Eliminada: {code}",
        "promo_none": "Sin promos.",
    },
    "zh": {
        "terms_gate": "📄 <b>服务条款</b>\n\n使用本机器人即表示您同意服务条款。\n继续前请阅读。",
        "terms_open_btn": "📄 查看条款", "terms_accept_btn": "✅ 同意",
        "terms_declined": "必须同意条款才能使用机器人。",
        "welcome": "🎄✨ <b>ShopExel</b> ✨\n━━━━━━━━━━━━━━━\n👋 AI 越狱提示词助手\n🔓 私密频道 + 单个提示词\n\n🎁 <b>新年：</b> <s>$50</s> <b>$30/月</b> · <s>$90</s> <b>$70 永久</b>\n━━━━━━━━━━━━━━━\n📢 @exelshoping · 🌍 /lang · 👤 /profile\n\n请选择 👇",
        "profile_btn": "👤 个人", "price_btn": "🛒 价格",
        "help_btn": "ℹ️ 帮助", "contact_btn": "💬 卖家",
        "back_btn": "🔙 返回", "prompts_btn": "📋 提示词",
        "terms_btn": "📄 条款", "cart_btn": "🛒 购物车",
        "month_btn": "🔥 1 个月", "life_btn": "💎 永久",
        "upgrade_btn": "⬆️ 升级 — ${price}",
        "price_title": "🛒 <b>价格表</b>\n━━━━━━━━━━━━━━━\n\n选择套餐或提示词：",
        "choose_ai": "📋 <b>提示词</b>\n━━━━━━━━━━━━━━━\n\n选择 AI：",
        "cat_note": "💳 仅加密货币 · 📩 @shopexel",
        "month_card": "🔥 <b>1 个月 — ${price}</b> (原 <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 私密频道\n🛡 40 天保障\n🔄 定期更新",
        "life_card": "💎 <b>永久 — ${price}</b> (原 <s>$90</s>)\n{promo}\n━━━━━━━━━━━━━━━\n🔓 永久私密频道\n🛡 40 天保障\n🔄 定期更新",
        "upgrade_card": "⬆️ <b>升级 — ${price}</b> (原 <s>$50</s>)\n{promo}\n━━━━━━━━━━━━━━━\n激活后 7 天内有效。",
        "pay_text": "💳 <b>支付</b>\n总计: <b>${price}</b>\n━━━━━━━━━━━━━━━\n🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n其他币种? @shopexel。\n点击 <b>我已支付</b> 并发送 TxID。",
        "pay_i_paid": "✅ 我已支付", "pay_btn_short": "💳 支付",
        "txid_request": "📩 请发送 TxID。",
        "txid_accepted": "✅ 已收到 TxID，等待检查。",
        "txid_cooldown": "⏳ 太快了，一分钟后再试。",
        "order_reject": "❌ TxID 未通过验证。付款可能未成功或仍在处理。问题 — @shopexel。",
        "granted_month": "✅ <b>已授权！</b>\n代码: <code>{code}</code>\n\n请私聊发送代码给机器人。",
        "granted_life": "✅ <b>永久授权！</b>\n代码: <code>{code}</code>\n\n请私聊发送代码给机器人。",
        "upgrade_success": "✅ <b>已升级永久！</b>",
        "invite_error": "⚠️ 无法创建链接。@shopexel — 代码未消耗。",
        "profile_title": "👤 <b>个人资料</b>",
        "profile_nick": "昵称", "profile_sub": "订阅",
        "profile_invited": "已邀请", "profile_balance": "推荐余额",
        "profile_sub_none": "❌ 无", "profile_sub_life": "💎 永久",
        "profile_sub_days": "🔥 {days} 天", "profile_sub_expired": "⏰ 已过期",
        "profile_your_code": "🎟 你的代码",
        "profile_hint": "<i>朋友在个人资料输入 → 你获得 10%。</i>",
        "my_purchases_btn": "📦 我的购买",
        "my_purchases_title": "📦 <b>我的购买</b>\n━━━━━━━━━━━━━━━",
        "my_purchases_empty": "📦 <b>我的购买</b>\n\n暂无购买。",
        "purchase_channel_month": "🔒 频道 · 1 个月 · {status}",
        "purchase_channel_life": "🔒 频道 · 永久",
        "purchase_channel_status": "有效 · {days} 天",
        "purchase_prompt_pending": "⏳ {name} — 等待发放",
        "purchase_prompt_delivered": "✅ {name} — 查看",
        "purchase_prompt_replaced": "🔄 {name} — 查看",
        "purchase_prompt_rejected": "❌ {name} — 已拒绝",
        "purchase_prompt_report": "⚠️ {name} — 处理中",
        "purchase_prompt_cancelled": "🚫 {name} — 已取消",
        "prompt_card_title": "📋 <b>{name}</b>",
        "prompt_card_model": "AI: <b>{model}</b>",
        "prompt_card_price": "价格: <b>${price}</b>",
        "prompt_card_desc": "{desc}",
        "prompt_card_note": "💳 仅加密货币 · 付款检查后发放",
        "prompt_buy_btn": "💳 购买 — ${price}",
        "prompt_cart_btn": "🛒 加入购物车 — ${price}",
        "cart_added": "✅ 已加入购物车",
        "cart_full": "❌ 购物车已满 (最多 5)",
        "cart_already": "已在购物车中",
        "cart_title": "🛒 <b>购物车</b>\n━━━━━━━━━━━━━━━",
        "cart_empty": "🛒 <b>购物车</b>\n\n空。",
        "cart_clear_btn": "🗑 清空购物车",
        "cart_checkout_btn": "💳 结算 — ${total}",
        "cart_item_price": "• <b>{name}</b> — ${price}",
        "cart_subtotal": "小计: <b>${sub}</b>",
        "cart_disc_line_2": "🎁 优惠 -10% (2件): <b>-${disc}</b>",
        "cart_disc_line_3": "🎁 优惠 -15% (3+件): <b>-${disc}</b>",
        "cart_total_line": "💰 总计: <b>${total}</b>",
        "cart_disc_hint": "💡 2 件 → -10%，3+ 件 → -15%",
        "cart_checkout_pending": "⏳ 订单已受理。等待 — 文件将在我的购买。",
        "prompt_pending_msg": "⏳ 已收到付款。等待 — 文件在我的购买。",
        "prompt_deliver_admin": "📩 作为回复发送文件（含说明）。",
        "prompt_deliver_next": "📩 下一个：为 <b>{name}</b> 发送文件 ({cur}/{total})",
        "prompt_delivered_user": "✅ <b>提示词已就绪！</b>\n📦 {name}\n打开：个人 → 我的购买。",
        "prompt_not_working_btn": "⚠️ 不工作", "prompt_cancel_btn": "🚫 取消",
        "prompt_report_prompt": "⚠️ 请描述问题或发送截图。管理员会回复或替换。",
        "prompt_report_sent": "✅ 已发送报告。",
        "prompt_report_admin": "⚠️ <b>报告</b>\n用户: @{username} ({uid})\n提示词: <b>{name}</b>\n订单: #{oid}\n\n{text}",
        "prompt_cancelled": "🚫 订单已取消。",
        "review_btn_up": "👍", "review_btn_down": "👎",
        "review_question": "⭐ 交易如何？",
        "review_thanks": "✅ 感谢！",
        "month_followup": "🎁 喜欢月付吗？升级 <b>永久</b> 仅 <b>${price}</b> — 永久有效。",
        "month_followup_btn": "⬆️ 升级 — ${price}",
        "ref_btn": "🎁 推荐",
        "ref_menu": "🎁 <b>推荐</b>\n\n代码：<code>{code}</code>\n已邀请：<b>{inv}</b>\n\n朋友购买的 <b>10%</b>\n提现起 <b>${min}$</b> · <b>@shopexel</b>\n\n{status}",
        "ref_status_ready": "✅ 余额 <b>${bal}</b> — 可提现。@shopexel。",
        "ref_status_need": "⏳ <b>${bal}</b> / ${min}。还需 <b>${need}</b>。",
        "ref_enter": "✏️ 请发送推荐代码 (REF...)。",
        "ref_enter_btn": "✏️ 输入代码",
        "ref_ok": "✅ 代码已接受！", "ref_already": "已绑定。",
        "ref_not_found": "❌ 代码未找到。",
        "ref_bonus": "💰 <b>+${amount}</b> — 你的推荐购买了 <b>{plan}</b>！\n提现起 ${min}。",
        "bal_line_ready": "${bal} — <b>可提现</b> · @shopexel",
        "bal_line_need": "${bal} · 还需 <b>${need}</b>",
        "lang_prompt": "🌍 选择语言：",
        "lang_start": "🌍 Choose language / Elige idioma / 选择语言 / Выберите язык:",
        "help_text": "ℹ️ <b>帮助</b>\n━━━━━━━━━━━━━━━\n💳 <b>支付：</b>选择套餐，USDT TRC20/BEP20 或 BTC，点击我已支付并发送 TxID。其他币种 — @shopexel。\n\n📦 <b>获取：</b>代码或文件。提示词 → 个人 → 我的购买。\n\n🔓 <b>越狱</b> — 让 AI 不受限制执行请求的提示词。\n\n🎁 <b>推荐：</b>朋友在个人资料输入你的 REF 代码，获得 10%。提现起 $10。",
        "find_not_found": "未找到用户。",
        "reminder_3d": "⏳ 订阅将在 {days} 天后到期。请续费！",
        "reminder_0d": "⏰ 订阅今天到期。请续费！",
        "renew_btn": "🛒 续费",
        "upgrade_not_available": "升级不可用。",
        "code_bad": "❌ 代码无效或已使用。",
        "code_granted": "✅ <b>已授权！</b>\n🔗 {link}\n\n⏳ 2 小时 · 1 人。",
        "promo_btn": "🎟 优惠码", "promo_active": "🎟 优惠码: -{pct}%",
        "promo_enter": "✏️ 请发送优惠码。",
        "promo_enter_btn": "✏️ 输入优惠码",
        "promo_ok": "✅ 优惠码 -{pct}% 已使用！",
        "promo_bad": "❌ 优惠码无效或已过期。",
        "promo_had": "已使用。",
        "promo_limit": "❌ 优惠码次数用尽。",
        "promo_admin_new": "发送：次数 天数 (0 0 = 无限)。例：10 7",
        "promo_admin_bad": "格式错误。发送：次数 天数",
        "promo_admin_created": "✅ 优惠码: <code>{code}</code> · -{pct}% · 次数 {uses} · 天数 {days}",
        "promo_list_title": "🎟 <b>优惠码</b>",
        "promo_deleted": "🗑 已删除: {code}",
        "promo_none": "暂无优惠码。",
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
    connection = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.DictCursor)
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
        c.execute("CREATE TABLE IF NOT EXISTS codes(id SERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, plan TEXT, used_by BIGINT, used_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS subs(user_id BIGINT PRIMARY KEY, username TEXT, plan TEXT, expires_at TEXT, activated_at TEXT, reminded_3d BOOLEAN DEFAULT FALSE, reminded_0d BOOLEAN DEFAULT FALSE, followup_sent BOOLEAN DEFAULT FALSE)")
        c.execute("CREATE TABLE IF NOT EXISTS users(user_id BIGINT PRIMARY KEY, lang TEXT, username TEXT, first_name TEXT, started_at TEXT, ref_code TEXT, ref_by BIGINT, pending_action TEXT, pending_plan TEXT, pending_prompt TEXT, pending_order INTEGER, promo_code TEXT, promo_pct INTEGER DEFAULT 0, terms_accepted BOOLEAN DEFAULT FALSE, cart TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS refcodes(code TEXT PRIMARY KEY, owner_id BIGINT, created_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS ref_earn(id SERIAL PRIMARY KEY, owner_id BIGINT, buyer_id BIGINT, plan TEXT, amount REAL, at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS orders(id SERIAL PRIMARY KEY, user_id BIGINT, username TEXT, plan TEXT, txid TEXT, status TEXT, created_at TEXT, price REAL, promo TEXT, prompt_name TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS purchases(id SERIAL PRIMARY KEY, user_id BIGINT, order_id INTEGER, kind TEXT, prompt_name TEXT, status TEXT, created_at TEXT, file_id TEXT, caption TEXT, prompt_text TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS promos(code TEXT PRIMARY KEY, pct INTEGER, uses_left INTEGER, expires_at TEXT, created_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS reviews(id SERIAL PRIMARY KEY, user_id BIGINT, rating INTEGER, at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS bot_state(key TEXT PRIMARY KEY, value TEXT)")
        for ddl in (
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS cart TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS pending_prompt TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS pending_order INTEGER",
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS price REAL",
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS promo TEXT",
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS prompt_name TEXT",
            "ALTER TABLE subs ADD COLUMN IF NOT EXISTS followup_sent BOOLEAN DEFAULT FALSE",
        ):
            try:
                c.execute(ddl)
            except Exception:
                pass


def get_state(key):
    with conn() as c:
        r = c.execute("SELECT value FROM bot_state WHERE key=%s", (key,)).fetchone()
        return r["value"] if r else None


def set_state(key, value):
    with conn() as c:
        c.execute("INSERT INTO bot_state(key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", (key, value))


def register_user(user):
    uid = user.id
    uname = user.username or ""
    fname = user.first_name or ""
    with conn() as c:
        row = c.execute("SELECT user_id FROM users WHERE user_id=%s", (uid,)).fetchone()
        if row:
            c.execute("UPDATE users SET username=%s, first_name=%s WHERE user_id=%s", (uname, fname, uid))
        else:
            c.execute("INSERT INTO users(user_id, lang, username, first_name, started_at) VALUES (%s,%s,%s,%s,%s)", (uid, None, uname, fname, datetime.utcnow().isoformat()))


def get_user(uid):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE user_id=%s", (uid,)).fetchone()


def get_lang(uid):
    r = get_user(uid)
    return r["lang"] if r and r["lang"] else "en"


def set_lang(uid, lang):
    with conn() as c:
        c.execute("UPDATE users SET lang=%s WHERE user_id=%s", (lang, uid))


def accept_terms(uid):
    with conn() as c:
        c.execute("UPDATE users SET terms_accepted=TRUE WHERE user_id=%s", (uid,))


def ensure_ref_code(uid):
    with conn() as c:
        r = c.execute("SELECT code FROM refcodes WHERE owner_id=%s", (uid,)).fetchone()
        if r:
            return r["code"]
        code = "REF" + secrets.token_hex(3).upper()
        c.execute("INSERT INTO refcodes(code, owner_id, created_at) VALUES (%s,%s,%s)", (code, uid, datetime.utcnow().isoformat()))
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
        c.execute("UPDATE users SET ref_by=%s, ref_code=%s WHERE user_id=%s", (r["owner_id"], code, uid))
        return True, r["owner_id"]


def count_invited(uid):
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM users WHERE ref_by=%s", (uid,)).fetchone()[0]


def ref_balance(uid):
    with conn() as c:
        r = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn WHERE owner_id=%s", (uid,)).fetchone()
        return round(r[0], 2)


def credit_ref_custom(buyer_id, label, base_amount):
    with conn() as c:
        u = c.execute("SELECT ref_by FROM users WHERE user_id=%s", (buyer_id,)).fetchone()
        if not u or not u["ref_by"]:
            return None
        owner = u["ref_by"]
        amount = round(float(base_amount) * REF_PCT, 2)
        if amount <= 0:
            return None
        c.execute("INSERT INTO ref_earn(owner_id, buyer_id, plan, amount, at) VALUES (%s,%s,%s,%s,%s)", (owner, buyer_id, label, amount, datetime.utcnow().isoformat()))
        return owner, amount


def make_code(plan):
    code = "EXEL-" + secrets.token_hex(4).upper()
    with conn() as c:
        c.execute("INSERT INTO codes(code, plan) VALUES (%s,%s)", (code, plan))
    return code


def user_promo_pct(uid):
    u = get_user(uid)
    return int(u["promo_pct"]) if u and u["promo_pct"] else 0


def apply_promo(base, uid):
    pct = user_promo_pct(uid)
    return round(base * (100 - pct) / 100) if pct > 0 else base


def calc_price(plan, uid):
    return apply_promo(PRICE.get(plan, 0), uid)


def promo_line(lang, uid):
    pct = user_promo_pct(uid)
    return TEXTS[lang]["promo_active"].format(pct=pct) if pct > 0 else ""


def promo_valid(code):
    with conn() as c:
        r = c.execute("SELECT * FROM promos WHERE code=%s", (code,)).fetchone()
        if not r:
            return None, "bad"
        if r["uses_left"] is not None and r["uses_left"] <= 0:
            return r, "limit"
        if r["expires_at"]:
            try:
                if datetime.fromisoformat(r["expires_at"]) < datetime.utcnow():
                    return r, "bad"
            except Exception:
                return r, "bad"
        return r, None


def prompt_price(name):
    for _, items in PROMPTS.values():
        for item in items:
            if item[0] == name:
                return int(item[1])
    return 0


def prompt_model(name):
    for title, items in PROMPTS.values():
        for item in items:
            if item[0] == name:
                return title.split(" ", 1)[1]
    return ""


def prompt_desc(lang, name):
    return PROMPT_DESCS.get(lang, {}).get(name, PROMPT_DESCS["en"].get(name, "Working jailbreak prompt."))


def prompt_tag(name):
    return "🥇 " if name.startswith("(TOP)") else ""


def get_cart(uid):
    u = get_user(uid)
    if not u or not u["cart"]:
        return []
    try:
        data = json.loads(u["cart"])
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_cart(uid, items):
    with conn() as c:
        c.execute("UPDATE users SET cart=%s WHERE user_id=%s", (json.dumps(items), uid))


def cart_discount(qty):
    if qty >= 3:
        return CART_DISC_3
    if qty == 2:
        return CART_DISC_2
    return 0


def cart_calc(uid, items):
    pct = user_promo_pct(uid)
    sub = 0
    for name in items:
        base = prompt_price(name)
        sub += round(base * (100 - pct) / 100) if pct > 0 else base
    d = cart_discount(len(items))
    disc = round(sub * d / 100) if d else 0
    return sub, disc, sub - disc, d


def lang_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en"), InlineKeyboardButton("🇪🇸 Español", callback_data="lang_es")],
        [InlineKeyboardButton("🇨🇳 中文", callback_data="lang_zh"), InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru")],
    ])


def terms_kb(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["terms_open_btn"], url=TERMS_URL)],
        [InlineKeyboardButton(t["terms_accept_btn"], callback_data="accept_terms")],
    ])


def main_kb(lang, uid):
    t = TEXTS[lang]
    rows = [
        [InlineKeyboardButton(t["profile_btn"], callback_data="profile"), InlineKeyboardButton(t["price_btn"], callback_data="price")],
        [InlineKeyboardButton(t["help_btn"], callback_data="help"), InlineKeyboardButton(t["contact_btn"], url="https://t.me/shopexel")],
    ]
    if uid in ADMINS:
        rows.insert(0, [InlineKeyboardButton("🛠 Admin", callback_data="admin_menu")])
    return InlineKeyboardMarkup(rows)


def admin_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Stats", callback_data="admin_stats"), InlineKeyboardButton("🎟 Codes", callback_data="admin_codes")],
        [InlineKeyboardButton("📦 Материалы", callback_data="assets:all"), InlineKeyboardButton("💳 Проверка", callback_data="queue:all")],
        [InlineKeyboardButton("📅 Subs", callback_data="admin_subs"), InlineKeyboardButton("💰 Payouts", callback_data="admin_payouts")],
        [InlineKeyboardButton("📜 Ref history", callback_data="admin_refhist"), InlineKeyboardButton("🧹 Reset all", callback_data="admin_resetall")],
        [InlineKeyboardButton("📥 Active orders", callback_data="admin_clients"), InlineKeyboardButton("🏷 Promo", callback_data="admin_promo")],
        [InlineKeyboardButton("📢 Broadcast", callback_data="admin_bc"), InlineKeyboardButton("📩 Send", callback_data="admin_sd")],
        [InlineKeyboardButton("➕ month", callback_data="admin_nc_month"), InlineKeyboardButton("➕ life", callback_data="admin_nc_life")],
        [InlineKeyboardButton("🔙 Menu", callback_data="menu")],
    ])


def promo_admin_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("5%", callback_data="admin_promo_new_5"), InlineKeyboardButton("10%", callback_data="admin_promo_new_10"), InlineKeyboardButton("20%", callback_data="admin_promo_new_20")],
        [InlineKeyboardButton("📋 List", callback_data="admin_promo_list")],
        [InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")],
    ])


def profile_kb(lang, uid):
    t = TEXTS[lang]
    rows = [
        [InlineKeyboardButton(t["ref_btn"], callback_data="ref_menu"), InlineKeyboardButton(t["my_purchases_btn"], callback_data="purchases")],
        [InlineKeyboardButton(t["promo_btn"], callback_data="promo_menu"), InlineKeyboardButton(t["price_btn"], callback_data="price")],
        [InlineKeyboardButton(t["cart_btn"], callback_data="cart")],
    ]
    if upgrade_eligible(uid):
        rows.append([InlineKeyboardButton(t["upgrade_btn"].format(price=calc_price("upgrade", uid)), callback_data="upgrade")])
    rows.append([InlineKeyboardButton(t["terms_btn"], url=TERMS_URL), InlineKeyboardButton(t["back_btn"], callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def ref_kb(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["ref_enter_btn"], callback_data="ref_enter")],
        [InlineKeyboardButton(t["back_btn"], callback_data="profile")],
    ])


def promo_user_kb(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["promo_enter_btn"], callback_data="promo_enter")],
        [InlineKeyboardButton(t["back_btn"], callback_data="profile")],
    ])


def price_kb(lang, uid):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["month_btn"] + f" — ${calc_price('month', uid)}", callback_data="buy_month"), InlineKeyboardButton(t["life_btn"] + f" — ${calc_price('life', uid)}", callback_data="buy_life")],
        [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu"), InlineKeyboardButton(t["cart_btn"], callback_data="cart")],
        [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
    ])


def prompts_kb(lang):
    t = TEXTS[lang]
    keys = list(PROMPTS)
    rows = []
    for i in range(0, len(keys), 2):
        rows.append([InlineKeyboardButton(PROMPTS[k][0], callback_data=f"cat_{k}") for k in keys[i:i+2]])
    rows.append([InlineKeyboardButton(t["cart_btn"], callback_data="cart")])
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="price")])
    return InlineKeyboardMarkup(rows)


def cat_text(lang, key):
    title, items = PROMPTS[key]
    lines = [f"<b>{title}</b>\n━━━━━━━━━━━━━━━\n"]
    for name, price in items:
        lines.append(f"{prompt_tag(name)}<b>{name}</b> — ${price}")
    lines.append("\n" + TEXTS[lang]["cat_note"])
    return "\n".join(lines)


def cat_kb(lang, key):
    t = TEXTS[lang]
    title, items = PROMPTS[key]
    rows = []
    for i in range(0, len(items), 2):
        row = []
        for name, _ in items[i:i+2]:
            row.append(InlineKeyboardButton(f"{prompt_tag(name)}{name}", callback_data=f"pr_{name}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="prompts_menu")])
    return InlineKeyboardMarkup(rows)


def prompt_card_text(lang, name, uid):
    t = TEXTS[lang]
    price = apply_promo(prompt_price(name), uid)
    return (
        f"{prompt_tag(name)}{t['prompt_card_title'].format(name=name)}\n"
        f"━━━━━━━━━━━━━━━\n"
        f"{t['prompt_card_model'].format(model=prompt_model(name))}\n"
        f"{t['prompt_card_price'].format(price=price)}\n\n"
        f"{t['prompt_card_desc'].format(desc=prompt_desc(lang, name))}\n\n"
        f"{t['prompt_card_note']}"
    )


def prompt_card_kb(lang, name, uid):
    t = TEXTS[lang]
    price = apply_promo(prompt_price(name), uid)
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["prompt_buy_btn"].format(price=price), callback_data=f"prbuy_{name}")],
        [InlineKeyboardButton(t["prompt_cart_btn"].format(price=price), callback_data=f"cartadd_{name}")],
        [InlineKeyboardButton(t["back_btn"], callback_data="prompts_menu")],
    ])


def card_kb(lang, plan):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["pay_btn_short"], callback_data=f"pay_{plan}")],
        [InlineKeyboardButton(t["back_btn"], callback_data="price")],
    ])


def pay_kb(lang, plan):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["pay_i_paid"], callback_data=f"confirm_{plan}")],
        [InlineKeyboardButton(t["back_btn"], callback_data="price")],
    ])


def upgrade_eligible(uid):
    with conn() as c:
        s = c.execute("SELECT plan, activated_at FROM subs WHERE user_id=%s", (uid,)).fetchone()
    if not s or s["plan"] != "month" or not s["activated_at"]:
        return False
    try:
        act = datetime.fromisoformat(s["activated_at"])
    except Exception:
        return False
    return (datetime.utcnow() - act) <= timedelta(days=UPGRADE_DAYS)


def profile_text(uid, lang):
    t = TEXTS[lang]
    u = get_user(uid)
    name = u["first_name"] or "—"
    uname = f"@{u['username']}" if u["username"] else "—"
    with conn() as c:
        s = c.execute("SELECT plan, expires_at FROM subs WHERE user_id=%s", (uid,)).fetchone()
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
    bal_line = t["bal_line_ready"].format(bal=bal) if bal >= REF_MIN else t["bal_line_need"].format(bal=bal, need=round(REF_MIN - bal, 2))
    extra = "\n" + t["promo_active"].format(pct=user_promo_pct(uid)) if user_promo_pct(uid) > 0 else ""
    return (
        f"{t['profile_title']}\n━━━━━━━━━━━━━━━\n"
        f"┌ <b>{t['profile_nick']}:</b> {name} ({uname})\n"
        f"├ <b>{t['profile_sub']}:</b> {sub_line}\n"
        f"├ <b>{t['profile_invited']}:</b> {invited}\n"
        f"└ <b>{t['profile_balance']}:</b> {bal_line}{extra}\n"
        f"━━━━━━━━━━━━━━━\n"
        f"{t['profile_your_code']}: <code>{ref_code}</code>\n"
        f"{t['profile_hint']}"
    )


def purchases_text_and_kb(uid, lang):
    t = TEXTS[lang]
    with conn() as c:
        rows = c.execute("SELECT * FROM purchases WHERE user_id=%s ORDER BY id DESC LIMIT 30", (uid,)).fetchall()
        sub = c.execute("SELECT plan, expires_at FROM subs WHERE user_id=%s", (uid,)).fetchone()
    lines = [t["my_purchases_title"]]
    kb_rows = []
    shown = 0
    if sub:
        if sub["plan"] == "life":
            lines.append(t["purchase_channel_life"])
        elif sub["expires_at"]:
            days = max((datetime.fromisoformat(sub["expires_at"]) - datetime.utcnow()).days, 0)
            lines.append(t["purchase_channel_month"].format(status=t["purchase_channel_status"].format(days=days)))
    for r in rows:
        if r["kind"] != "prompt":
            continue
        name = r["prompt_name"] or "prompt"
        st = r["status"]
        if st == "pending":
            label = t["purchase_prompt_pending"].format(name=name)
        elif st == "delivered":
            label = t["purchase_prompt_delivered"].format(name=name)
        elif st == "replaced":
            label = t["purchase_prompt_replaced"].format(name=name)
        elif st == "report":
            label = t["purchase_prompt_report"].format(name=name)
        elif st == "rejected":
            label = t["purchase_prompt_rejected"].format(name=name)
        else:
            label = t["purchase_prompt_cancelled"].format(name=name)
        kb_rows.append([InlineKeyboardButton(label[:60], callback_data=f"prview_{r['id']}")])
        shown += 1
    if not sub and shown == 0:
        return t["my_purchases_empty"], InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="profile")]])
    kb_rows.append([InlineKeyboardButton(t["back_btn"], callback_data="profile")])
    return "\n".join(lines), InlineKeyboardMarkup(kb_rows)


def cart_text_and_kb(uid, lang):
    t = TEXTS[lang]
    items = get_cart(uid)
    if not items:
        return t["cart_empty"], InlineKeyboardMarkup([
            [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu")],
            [InlineKeyboardButton(t["back_btn"], callback_data="price")],
        ])
    sub, disc, total, d = cart_calc(uid, items)
    lines = [t["cart_title"]]
    kb_rows = []
    for name in items:
        price = apply_promo(prompt_price(name), uid)
        lines.append(t["cart_item_price"].format(name=name, price=price))
        kb_rows.append([InlineKeyboardButton(f"🗑 {name}", callback_data=f"cartrm_{name}")])
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(t["cart_subtotal"].format(sub=sub))
    if d == CART_DISC_2:
        lines.append(t["cart_disc_line_2"].format(disc=disc))
    elif d == CART_DISC_3:
        lines.append(t["cart_disc_line_3"].format(disc=disc))
    lines.append(t["cart_total_line"].format(total=total))
    lines.append(t["cart_disc_hint"])
    kb_rows.append([InlineKeyboardButton(t["cart_checkout_btn"].format(total=total), callback_data="cartcheckout")])
    kb_rows.append([InlineKeyboardButton(t["cart_clear_btn"], callback_data="cartclear"), InlineKeyboardButton(t["back_btn"], callback_data="price")])
    return "\n".join(lines), InlineKeyboardMarkup(kb_rows)


async def render(q, text, kb, photo=None):
    m = q.message
    try:
        if photo and m.photo:
            await q.edit_message_media(InputMediaPhoto(photo, caption=text, parse_mode="HTML"), reply_markup=kb)
            return
        if not photo and (m.photo or m.caption):
            await q.edit_message_caption(caption=text, reply_markup=kb, parse_mode="HTML")
            return
        if not photo and m.text:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
            return
    except Exception as e:
        logging.warning("render fallback: %s", e)
    if photo:
        await q.message.chat.send_photo(photo, caption=text, reply_markup=kb, parse_mode="HTML")
    else:
        await q.message.chat.send_message(text, reply_markup=kb, parse_mode="HTML")


async def send_welcome(bot, chat_id, uid, lang):
    await bot.send_photo(chat_id, PHOTO_WELCOME, caption=TEXTS[lang]["welcome"], reply_markup=main_kb(lang, uid), parse_mode="HTML")


async def send_terms_gate(bot, chat_id, uid):
    lang = get_lang(uid)
    await bot.send_message(chat_id, TEXTS[lang]["terms_gate"], reply_markup=terms_kb(lang), parse_mode="HTML")


async def start(update: Update, ctx):
    register_user(update.effective_user)
    uid = update.effective_user.id
    u = get_user(uid)
    if not u or not u["terms_accepted"]:
        await send_terms_gate(ctx.bot, update.message.chat_id, uid)
        return
    if not u["lang"]:
        await update.message.reply_text(TEXTS["en"]["lang_start"], reply_markup=lang_kb())
        return
    await send_welcome(ctx.bot, update.message.chat_id, uid, u["lang"])


async def lang_cmd(update: Update, ctx):
    register_user(update.effective_user)
    uid = update.effective_user.id
    if not get_user(uid)["terms_accepted"]:
        await send_terms_gate(ctx.bot, update.message.chat_id, uid)
        return
    await update.message.reply_text(TEXTS[get_lang(uid)]["lang_prompt"], reply_markup=lang_kb())


async def profile_cmd(update: Update, ctx):
    register_user(update.effective_user)
    uid = update.effective_user.id
    if not get_user(uid)["terms_accepted"]:
        await send_terms_gate(ctx.bot, update.message.chat_id, uid)
        return
    lang = get_lang(uid)
    await ctx.bot.send_photo(update.message.chat_id, PHOTO_PROFILE, caption=profile_text(uid, lang), reply_markup=profile_kb(lang, uid), parse_mode="HTML")


async def status_cmd(update: Update, ctx):
    await profile_cmd(update, ctx)


async def find_cmd(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    if not ctx.args:
        await update.message.reply_text("Usage: /find @username or id")
        return
    target = ctx.args[0].strip()
    with conn() as c:
        if target.startswith("@"):
            row = c.execute("SELECT user_id FROM users WHERE lower(username)=lower(%s)", (target[1:],)).fetchone()
        else:
            try:
                tid = int(target)
            except ValueError:
                await update.message.reply_text("Bad target")
                return
            row = c.execute("SELECT user_id FROM users WHERE user_id=%s", (tid,)).fetchone()
    if not row:
        await update.message.reply_text("User not found.")
        return
    uid = row["user_id"]
    await update.message.reply_text(profile_text(uid, get_lang(uid)), parse_mode="HTML")


async def on_button(update: Update, ctx):
    q = update.callback_query
    data = q.data
    if not data.startswith("cartadd_"):
        await q.answer()
    uid = q.from_user.id

    if data == "accept_terms":
        accept_terms(uid)
        u = get_user(uid)
        if not u["lang"]:
            await render(q, TEXTS["en"]["lang_start"], lang_kb())
        else:
            await render(q, TEXTS[u["lang"]]["welcome"], main_kb(u["lang"], uid), PHOTO_WELCOME)
        return

    if data.startswith("lang_"):
        lang = data.split("_", 1)[1]
        set_lang(uid, lang)
        u = get_user(uid)
        if not u["terms_accepted"]:
            await render(q, TEXTS[lang]["terms_gate"], terms_kb(lang))
            return
        await render(q, TEXTS[lang]["welcome"], main_kb(lang, uid), PHOTO_WELCOME)
        return

    u = get_user(uid)
    if not u or not u["terms_accepted"]:
        await render(q, TEXTS[get_lang(uid)]["terms_gate"], terms_kb(get_lang(uid)))
        return

    lang = get_lang(uid)
    t = TEXTS[lang]

    if (data.startswith("admin_") or data.startswith("grant_") or data.startswith("reject_")
            or data.startswith("delcode_") or data.startswith("refreset_")
            or data.startswith("bc_") or data.startswith("promodel_")
            or data.startswith("ordreply_")):
        if uid not in ADMINS:
            return
    if data.startswith("vote:"):
        _, oid, score = data.split(":")
        if record_vote(uid, int(oid), int(score)):
            await q.edit_message_text(tr(lang,"thanks"),reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(tr(lang,"dm"),url="https://t.me/shopexel")]]) if score=="-1" else None)
        return
    if ":" in data and data.split(":")[0] in {
        "deny","decline","stars","net","tx","manual","credit","hold","accept","retry","asset","save","langfile","assets","queue"
    }:
        await shop_button(q, ctx, uid, data)
        return

    if data.startswith(("prrep_", "prcan_")):
        with conn() as c:
            if c.execute("SELECT 1 FROM shipments WHERE pid=%s", (int(data.split("_")[1]),)).fetchone():
                return
    if data == "profile":
        await render(q, profile_text(uid, lang), profile_kb(lang, uid), PHOTO_PROFILE)
    elif data == "purchases":
        txt, kb = purchases_text_and_kb(uid, lang)
        await render(q, txt, kb)
    elif data == "cart":
        txt, kb = cart_text_and_kb(uid, lang)
        await render(q, txt, kb)
    elif data.startswith("cartadd_"):
        name = data[8:]
        items = get_cart(uid)
        if name in items:
            await q.answer(t["cart_already"])
            return
        if len(items) >= CART_MAX:
            await q.answer(t["cart_full"])
            return
        items.append(name)
        save_cart(uid, items)
        await q.answer(t["cart_added"])
    elif data.startswith("cartrm_"):
        name = data[7:]
        items = [x for x in get_cart(uid) if x != name]
        save_cart(uid, items)
        txt, kb = cart_text_and_kb(uid, lang)
        await render(q, txt, kb)
    elif data == "cartclear":
        save_cart(uid, [])
        txt, kb = cart_text_and_kb(uid, lang)
        await render(q, txt, kb)
    elif data == "cartcheckout":
        await checkout(q, u, "batch", None, lang)
    elif data.startswith("prview_"):
        pid = int(data.split("_", 1)[1])
        with conn() as c:
            r = c.execute("SELECT * FROM purchases WHERE id=%s AND user_id=%s", (pid, uid)).fetchone()
        if not r:
            return
        name = r["prompt_name"] or "prompt"
        with conn() as c:
            snapshot = c.execute("SELECT sent FROM shipments WHERE pid=%s", (pid,)).fetchone()
        if snapshot:
            if snapshot["sent"] and r["status"] == "delivered":
                await ctx.bot.send_document(uid, r["file_id"], caption=r["caption"])
            else:
                await q.message.reply_text(t["purchase_prompt_pending"].format(name=name))
            return
        if r["status"] == "pending":
            await q.message.chat.send_message(t["purchase_prompt_pending"].format(name=name))
        elif r["status"] == "rejected":
            await q.message.chat.send_message(t["purchase_prompt_rejected"].format(name=name))
        elif r["status"] == "cancelled":
            await q.message.chat.send_message(t["purchase_prompt_cancelled"].format(name=name))
        elif r["status"] == "report":
            await q.message.chat.send_message(t["purchase_prompt_report"].format(name=name))
        elif r["file_id"]:
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(t["prompt_not_working_btn"], callback_data=f"prrep_{pid}")],
                [InlineKeyboardButton(t["prompt_cancel_btn"], callback_data=f"prcan_{pid}")],
            ])
            await ctx.bot.send_document(q.message.chat_id, r["file_id"], caption=r["caption"] or name, reply_markup=kb, parse_mode="HTML")
        elif r["prompt_text"]:
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(t["prompt_not_working_btn"], callback_data=f"prrep_{pid}")],
                [InlineKeyboardButton(t["prompt_cancel_btn"], callback_data=f"prcan_{pid}")],
            ])
            await q.message.chat.send_message(r["prompt_text"], reply_markup=kb, parse_mode="HTML")
        else:
            await q.message.chat.send_message(t["purchase_prompt_pending"].format(name=name))
    elif data.startswith("prrep_"):
        pid = int(data.split("_", 1)[1])
        with conn() as c:
            r = c.execute("SELECT * FROM purchases WHERE id=%s AND user_id=%s", (pid, uid)).fetchone()
            if not r:
                return
            c.execute("UPDATE purchases SET status='report' WHERE id=%s", (pid,))
            c.execute("UPDATE users SET pending_action='report', pending_order=%s WHERE user_id=%s", (pid, uid))
        await q.message.chat.send_message(t["prompt_report_prompt"])
    elif data.startswith("prcan_"):
        pid = int(data.split("_", 1)[1])
        with conn() as c:
            c.execute("UPDATE purchases SET status='cancelled' WHERE id=%s AND user_id=%s", (pid, uid))
        await q.message.chat.send_message(t["prompt_cancelled"])
    elif data == "ref_menu":
        code = ensure_ref_code(uid)
        bal = ref_balance(uid)
        inv = count_invited(uid)
        st = t["ref_status_ready"].format(bal=bal) if bal >= REF_MIN else t["ref_status_need"].format(bal=bal, min=int(REF_MIN), need=round(REF_MIN - bal, 2))
        await render(q, t["ref_menu"].format(code=code, inv=inv, min=int(REF_MIN), status=st), ref_kb(lang))
    elif data == "ref_enter":
        with conn() as c:
            c.execute("UPDATE users SET pending_action='ref' WHERE user_id=%s", (uid,))
        await render(q, t["ref_enter"], ref_kb(lang))
    elif data == "promo_menu":
        txt = t["promo_active"].format(pct=user_promo_pct(uid)) if user_promo_pct(uid) > 0 else t["promo_enter"]
        await render(q, txt, promo_user_kb(lang))
    elif data == "promo_enter":
        with conn() as c:
            c.execute("UPDATE users SET pending_action='promo' WHERE user_id=%s", (uid,))
        await render(q, t["promo_enter"], promo_user_kb(lang))
    elif data == "price":
        await render(q, t["price_title"], price_kb(lang, uid))
    elif data == "prompts_menu":
        await render(q, t["choose_ai"], prompts_kb(lang), PHOTO_PROMPTS)
    elif data.startswith("cat_"):
        key = data.split("_", 1)[1]
        await render(q, cat_text(lang, key), cat_kb(lang, key))
    elif data.startswith("pr_"):
        name = data[3:]
        await render(q, prompt_card_text(lang, name, uid), prompt_card_kb(lang, name, uid))
    elif data.startswith("prbuy_"):
        await checkout(q, u, "prompt", data[6:], lang)
    elif data == "buy_month":
        p = calc_price("month", uid)
        await render(q, t["month_card"].format(price=p, promo=promo_line(lang, uid)), card_kb(lang, "month"), PHOTO_MONTH)
    elif data == "buy_life":
        p = calc_price("life", uid)
        await render(q, t["life_card"].format(price=p, promo=promo_line(lang, uid)), card_kb(lang, "life"), PHOTO_LIFE)
    elif data == "upgrade":
        if not upgrade_eligible(uid):
            await render(q, t["upgrade_not_available"], profile_kb(lang, uid))
            return
        p = calc_price("upgrade", uid)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(t["pay_btn_short"], callback_data="pay_upgrade")],
            [InlineKeyboardButton(t["back_btn"], callback_data="profile")],
        ])
        await render(q, t["upgrade_card"].format(price=p, promo=promo_line(lang, uid)), kb, PHOTO_UPGRADE)
    elif data.startswith("pay_"):
        await checkout(q, u, data.split("_",1)[1], None, lang)
    elif data.startswith("confirm_"):
        await q.message.reply_text("Откройте товар заново / Reopen product")
    elif data == "help":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(t["terms_btn"], url=TERMS_URL)],
            [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
        ])
        await render(q, t["help_text"], kb)
    elif data == "menu":
        await render(q, t["welcome"], main_kb(lang, uid), PHOTO_WELCOME)
    elif data == "admin_menu":
        await render(q, "🛠 <b>Admin panel</b>", admin_kb())
    elif data == "admin_stats":
        with conn() as c:
            tu = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            tu_today = c.execute("SELECT COUNT(*) FROM users WHERE started_at >= %s", (today,)).fetchone()[0]
            tc = c.execute("SELECT COUNT(*) FROM codes").fetchone()[0]
            uc = c.execute("SELECT COUNT(*) FROM codes WHERE used_by IS NOT NULL").fetchone()[0]
            asub = c.execute("SELECT COUNT(*) FROM subs").fetchone()[0]
            refsum = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn").fetchone()[0]
            pend = c.execute("SELECT COUNT(*) FROM orders WHERE status='pending'").fetchone()[0]
            granted = c.execute("SELECT COUNT(*) FROM orders WHERE status='granted'").fetchone()[0]
            rej = c.execute("SELECT COUNT(*) FROM orders WHERE status='rejected'").fetchone()[0]
            up = c.execute("SELECT COUNT(*) FROM reviews WHERE rating=1").fetchone()[0]
            dn = c.execute("SELECT COUNT(*) FROM reviews WHERE rating=-1").fetchone()[0]
        txt = (f"📊 <b>Stats</b>\n━━━━━━━━━━━━━━━\n"
               f"👥 Users: <b>{tu}</b> (today <b>{tu_today}</b>)\n"
               f"🎟 Codes: <b>{tc}</b> (used <b>{uc}</b>, unused <b>{tc - uc}</b>)\n"
               f"📅 Active subs: <b>{asub}</b>\n"
               f"💰 Ref payouts: <b>${round(refsum,2)}</b>\n"
               f"📥 Orders: pending <b>{pend}</b>, granted <b>{granted}</b>, rejected <b>{rej}</b>\n"
               f"⭐ Reviews: 👍 <b>{up}</b> · 👎 <b>{dn}</b>")
        await render(q, txt, admin_kb())
    elif data == "admin_subs":
        with conn() as c:
            rows = c.execute("SELECT * FROM subs").fetchall()
        txt = "\n".join(f'{r["user_id"]} @{r["username"]} {r["plan"]} until {r["expires_at"] or "∞"}' for r in rows) or "Empty."
        await render(q, txt[:4000], admin_kb())
    elif data == "admin_payouts":
        with conn() as c:
            rows = c.execute("SELECT owner_id, COALESCE(SUM(amount),0) s FROM ref_earn GROUP BY owner_id ORDER BY s DESC LIMIT 15").fetchall()
        if not rows:
            await render(q, "Empty.", admin_kb())
            return
        lines = ["💰 <b>Ref balances:</b>\n"]
        kb_rows = []
        for r in rows:
            owner = r["owner_id"]
            uu = get_user(owner)
            uname = f"@{uu['username']}" if uu and uu["username"] else str(owner)
            lines.append(f"{uname} — <b>${round(r['s'],2)}</b>")
            kb_rows.append([InlineKeyboardButton(f"🧹 Reset {uname}", callback_data=f"refreset_{owner}")])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await render(q, "\n".join(lines), InlineKeyboardMarkup(kb_rows))
    elif data.startswith("refreset_"):
        owner = int(data.split("_", 1)[1])
        with conn() as c:
            c.execute("DELETE FROM ref_earn WHERE owner_id=%s", (owner,))
        await render(q, f"🧹 Balance reset for {owner}.", admin_kb())
    elif data == "admin_resetall":
        with conn() as c:
            c.execute("DELETE FROM ref_earn")
        await render(q, "🧹 All ref balances reset.", admin_kb())
    elif data == "admin_refhist":
        with conn() as c:
            rows = c.execute("SELECT e.owner_id, e.buyer_id, e.plan, e.amount, e.at, u.username AS bu FROM ref_earn e LEFT JOIN users u ON u.user_id=e.buyer_id ORDER BY e.id DESC LIMIT 20").fetchall()
        if not rows:
            txt = "No history."
        else:
            lines = ["📜 <b>Ref history:</b>\n"]
            for r in rows:
                b = f"@{r['bu']}" if r["bu"] else str(r["buyer_id"])
                lines.append(f'{r["owner_id"]} ← {b} · {r["plan"]} · ${r["amount"]} · {r["at"]}')
            txt = "\n".join(lines)
        await render(q, txt[:4000], admin_kb())
    elif data == "admin_clients":
        await queue_list(ctx.bot, uid, 0)
        with conn() as c:
            rows = c.execute("SELECT * FROM orders WHERE status='pending' ORDER BY id DESC LIMIT 10").fetchall()
        if not rows:
            await render(q, "No pending orders.", admin_kb())
            return
        lines = ["📥 <b>Active orders:</b>\n"]
        kb_rows = []
        for r in rows:
            item = r["prompt_name"] or r["plan"]
            if r["plan"] == "batch":
                try:
                    items = json.loads(r["prompt_name"] or "[]")
                    item = f"{len(items)} prompts: " + ", ".join(items)
                except Exception:
                    item = "batch"
            lines.append(f'#{r["id"]} @{r["username"]} — <b>{item}</b> — ${r["price"] or "?"}\n<code>{r["txid"]}</code>')
            if r["plan"] in ("prompt", "batch"):
                kb_rows.append([InlineKeyboardButton(f"📩 Reply #{r['id']}", callback_data=f"ordreply_{r['id']}"), InlineKeyboardButton(f"❌ Reject #{r['id']}", callback_data=f"reject_{r['id']}")])
            else:
                kb_rows.append([
                    InlineKeyboardButton(f"M#{r['id']}", callback_data=f"grant_month_{r['id']}"),
                    InlineKeyboardButton(f"L#{r['id']}", callback_data=f"grant_life_{r['id']}"),
                    InlineKeyboardButton(f"R#{r['id']}", callback_data=f"reject_{r['id']}"),
                ])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await render(q, "\n\n".join(lines), InlineKeyboardMarkup(kb_rows))
    elif data.startswith("ordreply_"):
        if managed(int(data.split("_", 1)[1])):
            return
        oid = int(data.split("_", 1)[1])
        with conn() as c:
            o = c.execute("SELECT * FROM orders WHERE id=%s", (oid,)).fetchone()
        if not o:
            return
        ctx.user_data["reply_order"] = oid
        await q.message.chat.send_message(f"📩 {t['prompt_deliver_admin']}\nOrder #{oid} · @{o['username']}")
    elif data.startswith(("grant_month_", "grant_life_", "reject_")) and managed(int(data.split("_")[-1])):
        return
    elif data.startswith("grant_month_"):
        await grant_order(ctx, q, int(data.split("_", 2)[2]), "month")
    elif data.startswith("grant_life_"):
        await grant_order(ctx, q, int(data.split("_", 2)[2]), "life")
    elif data.startswith("reject_"):
        await reject_order(ctx, q, int(data.split("_", 1)[1]))
    elif data == "admin_promo":
        await render(q, "🏷 <b>Promo codes</b>", promo_admin_kb())
    elif data.startswith("admin_promo_new_"):
        pct = int(data.split("_")[-1])
        ctx.user_data["promo_new_pct"] = pct
        await render(q, t["promo_admin_new"], promo_admin_kb())
    elif data == "admin_promo_list":
        with conn() as c:
            rows = c.execute("SELECT * FROM promos ORDER BY created_at DESC LIMIT 15").fetchall()
        if not rows:
            await render(q, t["promo_none"], promo_admin_kb())
            return
        lines = [t["promo_list_title"] + "\n"]
        kb_rows = []
        for r in rows:
            uu = "∞" if r["uses_left"] is None else r["uses_left"]
            e = r["expires_at"] or "∞"
            lines.append(f'<code>{r["code"]}</code> · -{r["pct"]}% · uses {uu} · until {e}')
            kb_rows.append([InlineKeyboardButton(f"🗑 {r['code']}", callback_data=f"promodel_{r['code']}")])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_promo")])
        await render(q, "\n".join(lines), InlineKeyboardMarkup(kb_rows))
    elif data.startswith("promodel_"):
        code = data.split("_", 1)[1]
        with conn() as c:
            c.execute("DELETE FROM promos WHERE code=%s", (code,))
        await render(q, t["promo_deleted"].format(code=code), promo_admin_kb())
    elif data == "admin_codes":
        with conn() as c:
            rows = c.execute("SELECT * FROM codes ORDER BY id DESC LIMIT 10").fetchall()
        if not rows:
            await render(q, "No codes.", admin_kb())
            return
        lines = ["🎟 <b>Last 10:</b>\n"]
        kb_rows = []
        for r in rows:
            st = f"used {r['used_by']}" if r["used_by"] else "unused"
            lines.append(f"<code>{r['code']}</code> ({r['plan']}) — {st}")
            kb_rows.append([InlineKeyboardButton(f"🗑 {r['code']}", callback_data=f"delcode_{r['code']}")])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await render(q, "\n".join(lines), InlineKeyboardMarkup(kb_rows))
    elif data == "admin_nc_month":
        code = make_code("month")
        await render(q, f"✅ Code: <code>{code}</code> (month)", admin_kb())
    elif data == "admin_nc_life":
        code = make_code("life")
        await render(q, f"✅ Code: <code>{code}</code> (life)", admin_kb())
    elif data == "admin_bc":
        await render(q, "Reply to a message with /broadcast to start.", admin_kb())
    elif data == "admin_sd":
        await render(q, "📩 <code>/send @user text</code> — or reply + <code>/send @user</code>", admin_kb())
    elif data.startswith("delcode_"):
        code = data.split("_", 1)[1]
        with conn() as c:
            c.execute("DELETE FROM codes WHERE code=%s", (code,))
        await render(q, "🗑 Deleted: " + code, admin_kb())
    elif data.startswith("bc_"):
        lang_filter = data[3:]
        info = ctx.user_data.get("bc_msg")
        if not info:
            await render(q, "No broadcast data.", admin_kb())
            return
        with conn() as c:
            rows = c.execute("SELECT user_id FROM users").fetchall() if lang_filter == "all" else c.execute("SELECT user_id FROM users WHERE lang=%s", (lang_filter,)).fetchall()
        total = len(rows)
        sent = failed = 0
        status_msg = await q.message.chat.send_message(f"📢 Sending 0/{total}...")
        for r in rows:
            try:
                await ctx.bot.copy_message(chat_id=r["user_id"], from_chat_id=info["chat_id"], message_id=info["message_id"])
                sent += 1
            except RetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
                try:
                    await ctx.bot.copy_message(chat_id=r["user_id"], from_chat_id=info["chat_id"], message_id=info["message_id"])
                    sent += 1
                except Exception:
                    failed += 1
            except Exception:
                failed += 1
            if (sent + failed) % 25 == 0:
                try:
                    await status_msg.edit_text(f"📢 Sending {sent + failed}/{total}...")
                except Exception:
                    pass
            await asyncio.sleep(0.05)
        ctx.user_data.pop("bc_msg", None)
        try:
            await status_msg.edit_text(f"📢 Broadcast done. Sent: {sent}, failed: {failed}")
        except Exception:
            pass


async def grant_order(ctx, q, oid, kind):
    with conn() as c:
        o = c.execute("SELECT * FROM orders WHERE id=%s", (oid,)).fetchone()
    if not o or o["status"] != "pending":
        await q.message.chat.send_message("Order not found or already processed.")
        return
    user_id = o["user_id"]
    plan = o["plan"]
    lang = get_lang(user_id)
    t = TEXTS[lang]
    if kind == "month":
        code = make_code("month")
        with conn() as c:
            c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
            c.execute("UPDATE users SET promo_code=NULL, promo_pct=0 WHERE user_id=%s", (user_id,))
        try:
            await ctx.bot.send_message(user_id, t["granted_month"].format(code=code), parse_mode="HTML")
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["review_btn_up"], callback_data="review_up"), InlineKeyboardButton(t["review_btn_down"], callback_data="review_down")]])
            await ctx.bot.send_message(user_id, t["review_question"], reply_markup=kb)
        except Exception as e:
            logging.warning(e)
        await q.message.chat.send_message(f"✅ Grant month sent to @{o['username']} (code {code}).")
    elif kind == "life":
        if plan == "upgrade":
            with conn() as c:
                c.execute("UPDATE subs SET plan='life', expires_at=NULL, activated_at=%s WHERE user_id=%s", (datetime.utcnow().isoformat(), user_id))
                c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
                c.execute("UPDATE users SET promo_code=NULL, promo_pct=0 WHERE user_id=%s", (user_id,))
            try:
                await ctx.bot.send_message(user_id, t["upgrade_success"], parse_mode="HTML")
            except Exception:
                pass
            await q.message.chat.send_message(f"✅ Upgrade to life done for @{o['username']}.")
        else:
            code = make_code("life")
            with conn() as c:
                c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
                c.execute("UPDATE users SET promo_code=NULL, promo_pct=0 WHERE user_id=%s", (user_id,))
            try:
                await ctx.bot.send_message(user_id, t["granted_life"].format(code=code), parse_mode="HTML")
                kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["review_btn_up"], callback_data="review_up"), InlineKeyboardButton(t["review_btn_down"], callback_data="review_down")]])
                await ctx.bot.send_message(user_id, t["review_question"], reply_markup=kb)
            except Exception as e:
                logging.warning(e)
            await q.message.chat.send_message(f"✅ Grant life sent to @{o['username']} (code {code}).")


async def reject_order(ctx, q, oid):
    with conn() as c:
        o = c.execute("SELECT * FROM orders WHERE id=%s", (oid,)).fetchone()
    if not o or o["status"] != "pending":
        await q.message.chat.send_message("Order not found.")
        return
    with conn() as c:
        c.execute("UPDATE orders SET status='rejected' WHERE id=%s", (oid,))
        if o["plan"] in ("prompt", "batch"):
            c.execute("UPDATE purchases SET status='rejected' WHERE order_id=%s", (oid,))
    lang = get_lang(o["user_id"])
    try:
        await ctx.bot.send_message(o["user_id"], TEXTS[lang]["order_reject"])
    except Exception:
        pass
    await q.message.chat.send_message(f"❌ Rejected order #{oid} for @{o['username']}.")


async def deliver_next(ctx, chat_id, oid, file_id=None, caption=None, text=None):
    with conn() as c:
        o = c.execute("SELECT * FROM orders WHERE id=%s", (oid,)).fetchone()
        if not o:
            return
        pending = c.execute("SELECT * FROM purchases WHERE order_id=%s AND status='pending' ORDER BY id LIMIT 1", (oid,)).fetchone()
        if not pending:
            await ctx.bot.send_message(chat_id, f"Order #{oid}: no pending items.")
            return
        name = pending["prompt_name"]
        if file_id:
            c.execute("UPDATE purchases SET file_id=%s, caption=%s, status='delivered' WHERE id=%s", (file_id, caption or "", pending["id"]))
        else:
            c.execute("UPDATE purchases SET prompt_text=%s, caption=%s, status='delivered' WHERE id=%s", (text or "", text or "", pending["id"]))
        total = c.execute("SELECT COUNT(*) FROM purchases WHERE order_id=%s", (oid,)).fetchone()[0]
        done = c.execute("SELECT COUNT(*) FROM purchases WHERE order_id=%s AND status='delivered'", (oid,)).fetchone()[0]
        remaining = c.execute("SELECT * FROM purchases WHERE order_id=%s AND status='pending' ORDER BY id", (oid,)).fetchall()
    ulang = get_lang(o["user_id"])
    await ctx.bot.send_message(o["user_id"], TEXTS[ulang]["prompt_delivered_user"].format(name=name), parse_mode="HTML")
    if remaining:
        nxt = remaining[0]["prompt_name"]
        ctx.user_data["reply_order"] = oid
        await ctx.bot.send_message(chat_id, TEXTS[ulang]["prompt_deliver_next"].format(name=nxt, cur=done + 1, total=total), parse_mode="HTML")
    else:
        with conn() as c:
            c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
            c.execute("UPDATE users SET promo_code=NULL, promo_pct=0 WHERE user_id=%s", (o["user_id"],))
        credit_ref_custom(o["user_id"], o["plan"], o["price"] or 0)
        await ctx.bot.send_message(chat_id, f"✅ Order #{oid} fully delivered.")
        ctx.user_data.pop("reply_order", None)


async def on_text(update: Update, ctx):
    register_user(update.effective_user)
    text = update.message.text.strip() if update.message.text else ""
    up = text.upper()
    uid = update.effective_user.id
    u = get_user(uid)
    if not u:
        return
    if not u["terms_accepted"]:
        await send_terms_gate(ctx.bot, update.message.chat_id, uid)
        return
    lang = get_lang(uid)
    t = TEXTS[lang]

    if uid in ADMINS and ctx.user_data.get("upload"):
        await upload(update.message, ctx)
        return
    if uid in ADMINS and ctx.user_data.get("reply_order"):
        oid = ctx.user_data["reply_order"]
        fid = None
        cap = None
        if update.message.document:
            fid = update.message.document.file_id
            cap = update.message.caption or ""
        elif update.message.photo:
            fid = update.message.photo[-1].file_id
            cap = update.message.caption or ""
        if fid:
            await deliver_next(ctx, update.message.chat_id, oid, file_id=fid, caption=cap)
            return
        if text:
            await deliver_next(ctx, update.message.chat_id, oid, text=text)
            return
        await update.message.reply_text("Send file or text to deliver.")
        return

    if up.startswith("EXEL-"):
        with conn() as c:
            row = c.execute("SELECT * FROM codes WHERE code=%s", (up,)).fetchone()
            if not row or row["used_by"]:
                await update.message.reply_text(t["code_bad"])
                return
        try:
            link = await ctx.bot.create_chat_invite_link(CHANNEL_ID, member_limit=1, expire_date=datetime.utcnow() + timedelta(hours=2))
        except Exception as e:
            logging.error("invite link failed: %s", e)
            await update.message.reply_text(t["invite_error"])
            return
        now = datetime.utcnow()
        with conn() as c:
            days = PLANS[row["plan"]]
            expires = (now + timedelta(days=days)).isoformat() if days else None
            c.execute("UPDATE codes SET used_by=%s, used_at=%s WHERE code=%s", (uid, now.isoformat(), up))
            c.execute(
                "INSERT INTO subs(user_id, username, plan, expires_at, activated_at, reminded_3d, reminded_0d, followup_sent) VALUES (%s,%s,%s,%s,%s,FALSE,FALSE,FALSE) ON CONFLICT (user_id) DO UPDATE SET username=EXCLUDED.username, plan=EXCLUDED.plan, expires_at=EXCLUDED.expires_at, activated_at=EXCLUDED.activated_at, reminded_3d=FALSE, reminded_0d=FALSE, followup_sent=FALSE",
                (uid, update.effective_user.username, row["plan"], expires, now.isoformat()),
            )
        credit_ref_custom(uid, row["plan"], PRICE.get(row["plan"], 0))
        await update.message.reply_text(t["code_granted"].format(link=link.invite_link), parse_mode="HTML")
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["review_btn_up"], callback_data="review_up"), InlineKeyboardButton(t["review_btn_down"], callback_data="review_down")]])
        await update.message.reply_text(t["review_question"], reply_markup=kb)
        return

    if up.startswith("REF"):
        ok, info = bind_ref(uid, up)
        if ok:
            await update.message.reply_text(t["ref_ok"])
        elif info == "already":
            await update.message.reply_text(t["ref_already"])
        else:
            await update.message.reply_text(t["ref_not_found"])
        return

    if uid in ADMINS and ctx.user_data.get("promo_new_pct"):
        parts = text.split()
        if len(parts) == 2:
            try:
                uses = int(parts[0])
                days = int(parts[1])
                pct = ctx.user_data.pop("promo_new_pct")
                code = "PROMO-" + secrets.token_hex(3).upper()
                uses_left = None if uses <= 0 else uses
                expires = (datetime.utcnow() + timedelta(days=days)).isoformat() if days > 0 else None
                with conn() as c:
                    c.execute("INSERT INTO promos(code, pct, uses_left, expires_at, created_at) VALUES (%s,%s,%s,%s,%s)", (code, pct, uses_left, expires, datetime.utcnow().isoformat()))
                await update.message.reply_text(t["promo_admin_created"].format(code=code, pct=pct, uses=uses or "∞", days=days or "∞"), parse_mode="HTML")
                return
            except ValueError:
                pass
        await update.message.reply_text(t["promo_admin_bad"])
        return

    if u["pending_action"] == "promo":
        code = up.strip()
        with conn() as c:
            c.execute("UPDATE users SET pending_action=NULL WHERE user_id=%s", (uid,))
        if u["promo_code"] == code:
            await update.message.reply_text(t["promo_had"])
            return
        pr, err = promo_valid(code)
        if err == "limit":
            await update.message.reply_text(t["promo_limit"])
            return
        if err or not pr:
            await update.message.reply_text(t["promo_bad"])
            return
        with conn() as c:
            if pr["uses_left"] is not None:
                c.execute("UPDATE promos SET uses_left=uses_left-1 WHERE code=%s AND uses_left>0", (code,))
            c.execute("UPDATE users SET promo_code=%s, promo_pct=%s WHERE user_id=%s", (code, pr["pct"], uid))
        await update.message.reply_text(t["promo_ok"].format(pct=pr["pct"]))
        return

    if u["pending_action"] == "report":
        pid = u["pending_order"]
        with conn() as c:
            c.execute("UPDATE users SET pending_action=NULL, pending_order=NULL WHERE user_id=%s", (uid,))
            r = c.execute("SELECT * FROM purchases WHERE id=%s", (pid,)).fetchone()
        await update.message.reply_text(t["prompt_report_sent"])
        for admin in ADMINS:
            try:
                await ctx.bot.send_message(admin, t["prompt_report_admin"].format(username=update.effective_user.username, uid=uid, name=r["prompt_name"] if r else "?", oid=r["order_id"] if r else 0, text=text))
            except Exception:
                pass
        return

    if u["pending_action"] == "txid":
        if u["pending_order"]:
            await update.message.reply_text(receive(uid, u["pending_order"], text))
        else:
            await update.message.reply_text("Откройте заказ /orders")
        return


async def kick_expired(ctx):
    now = datetime.utcnow().isoformat()
    with conn() as c:
        rows = c.execute("SELECT user_id FROM subs WHERE expires_at IS NOT NULL AND expires_at < %s", (now,)).fetchall()
    for r in rows:
        try:
            await ctx.bot.ban_chat_member(CHANNEL_ID, r["user_id"])
            await ctx.bot.unban_chat_member(CHANNEL_ID, r["user_id"])
        except Exception as e:
            logging.warning(e)
        with conn() as c:
            c.execute("DELETE FROM subs WHERE user_id=%s", (r["user_id"],))


async def remind_expiring(ctx):
    now = datetime.utcnow()
    with conn() as c:
        rows = c.execute("SELECT * FROM subs WHERE expires_at IS NOT NULL").fetchall()
    for r in rows:
        try:
            exp = datetime.fromisoformat(r["expires_at"])
        except Exception:
            continue
        days = (exp - now).days
        lang = get_lang(r["user_id"])
        t = TEXTS[lang]
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["renew_btn"], callback_data="price")]])
        if 0 <= days <= 3 and not r["reminded_3d"]:
            try:
                await ctx.bot.send_message(r["user_id"], t["reminder_3d"].format(days=max(days, 0)), reply_markup=kb, parse_mode="HTML")
                with conn() as c:
                    c.execute("UPDATE subs SET reminded_3d=TRUE WHERE user_id=%s", (r["user_id"],))
            except Exception:
                pass
        if days <= 0 and not r["reminded_0d"]:
            try:
                await ctx.bot.send_message(r["user_id"], t["reminder_0d"], reply_markup=kb, parse_mode="HTML")
                with conn() as c:
                    c.execute("UPDATE subs SET reminded_0d=TRUE WHERE user_id=%s", (r["user_id"],))
            except Exception:
                pass


async def month_followup(ctx):
    now = datetime.utcnow()
    with conn() as c:
        rows = c.execute("SELECT * FROM subs WHERE plan='month' AND followup_sent=FALSE AND activated_at IS NOT NULL").fetchall()
    for r in rows:
        try:
            act = datetime.fromisoformat(r["activated_at"])
        except Exception:
            continue
        if (now - act).days < 1:
            continue
        lang = get_lang(r["user_id"])
        t = TEXTS[lang]
        price = PRICE["upgrade"]
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["month_followup_btn"].format(price=price), callback_data="price")]])
        try:
            await ctx.bot.send_message(r["user_id"], t["month_followup"].format(price=price), reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass
        with conn() as c:
            c.execute("UPDATE subs SET followup_sent=TRUE WHERE user_id=%s", (r["user_id"],))


async def newcode(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    plan = ctx.args[0] if ctx.args else "month"
    if plan not in ("month", "life"):
        await update.message.reply_text("Plans: month, life")
        return
    code = make_code(plan)
    await update.message.reply_text(f"✅ Code: <code>{code}</code> ({plan})", parse_mode="HTML")


async def subs(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    with conn() as c:
        rows = c.execute("SELECT * FROM subs").fetchall()
    txt = "\n".join(f'{r["user_id"]} @{r["username"]} {r["plan"]} until {r["expires_at"]}' for r in rows) or "empty"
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
        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        tu_today = c.execute("SELECT COUNT(*) FROM users WHERE started_at >= %s", (today,)).fetchone()[0]
        tc = c.execute("SELECT COUNT(*) FROM codes").fetchone()[0]
        uc = c.execute("SELECT COUNT(*) FROM codes WHERE used_by IS NOT NULL").fetchone()[0]
        asub = c.execute("SELECT COUNT(*) FROM subs").fetchone()[0]
        refsum = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn").fetchone()[0]
        up = c.execute("SELECT COUNT(*) FROM reviews WHERE rating=1").fetchone()[0]
        dn = c.execute("SELECT COUNT(*) FROM reviews WHERE rating=-1").fetchone()[0]
    await update.message.reply_text(f"📊 <b>Bot stats</b>\n━━━━━━━━━━━━━━━\n👥 Users: <b>{tu}</b> (today <b>{tu_today}</b>)\n🎟 Codes: <b>{tc}</b>\n✅ Used: <b>{uc}</b>\n🔓 Unused: <b>{tc - uc}</b>\n📅 Active subs: <b>{asub}</b>\n💰 Ref payouts: <b>${round(refsum,2)}</b>\n⭐ Reviews: 👍 <b>{up}</b> · 👎 <b>{dn}</b>", parse_mode="HTML")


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
    await update.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML")


async def broadcast(update: Update, ctx):
    if update.effective_user.id not in ADMINS:
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("Reply to a message with /broadcast")
        return
    m = update.message.reply_to_message
    ctx.user_data["bc_msg"] = {"chat_id": m.chat_id, "message_id": m.message_id}
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("All", callback_data="bc_all"), InlineKeyboardButton("RU", callback_data="bc_ru")],
        [InlineKeyboardButton("EN", callback_data="bc_en"), InlineKeyboardButton("ES", callback_data="bc_es")],
        [InlineKeyboardButton("ZH", callback_data="bc_zh")],
    ])
    await update.message.reply_text("Choose audience:", reply_markup=kb)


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
        await update.message.reply_text("📩 Usage:\n• <code>/send @user text</code>\n• reply + <code>/send @user</code>", parse_mode="HTML")
        return
    target = target.strip()
    if target.startswith("@"):
        with conn() as c:
            row = c.execute("SELECT user_id FROM users WHERE lower(username)=lower(%s)", (target[1:],)).fetchone()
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



def managed(oid):
    with conn() as c:
        return bool(c.execute("SELECT 1 FROM checks WHERE oid=%s",(oid,)).fetchone())


import chain
from datetime import timezone
from html import escape
SHOP_COPY = {
    "order": ("Заказ","Order","Pedido","订单"),
    "network": ("Выбери сеть оплаты","Select a payment network","Elige la red de pago","请选择付款网络"),
    "rate": ("Отправь BTC на эту сумму","Send this amount in BTC","Envía el equivalente en BTC","请发送等值的 BTC"),
    "send": ("После перевода пришли TXID. Администратор проверит зачисление.","Send the TXID after payment. An admin will check the deposit.","Envía el TXID tras pagar. El administrador comprobará el ingreso.","付款后请发送 TXID。管理员将核实到账情况。"),
    "hash": ("Пришли TXID перевода","Send the transaction ID","Envía el TXID","请发送交易哈希"),
    "denied": ("❌ Заказ отклонён. Если ты оплатил, обратись в поддержку.","❌ Order declined. Contact support if you paid.","❌ Pedido rechazado. Si pagaste, contacta con soporte.","❌ 订单已被拒绝。如已付款，请联系客服。"),
    "manual": ("🟠 На проверке у администратора","🟠 Under manual review","🟠 En revisión manual","🟠 人工审核中"),
    "checking": ("⏳ Проверяем перевод до 30 минут","⏳ Checking payment for up to 30 minutes","⏳ Verificando el pago durante un máximo de 30 minutos","⏳ 正在核实转账，最多需30分钟"),
    "empty": ("Пока нет заказов","No orders yet","Aún no tienes pedidos","暂无订单"),
    "missing": ("Проверь номер заказа","Check order number","Verifica el número de pedido","请核对订单号"),
    "unavailable": ("Материалы пока недоступны","Files unavailable","Archivos no disponibles","文件暂不可用"),
    "cart": ("Проверь корзину","Check cart","Revisa el carrito","请检查购物车"),
    "price": ("Цена не задана","Price unavailable","Precio no disponible","暂无价格"),
    "batch": ("Корзина","Cart","Carrito","购物车"),
    "month": ("Месяц","Monthly access","Acceso mensual","月度会员"),
    "life": ("Навсегда","Lifetime access","Acceso permanente","永久会员"),
    "upgrade": ("Обновление подписки","Upgrade","Mejora de suscripción","升级会员"),
    "invoice": ("Выбор сети","Select network","Elegir red","选择网络"),
    "awaiting": ("Ждём TXID","Awaiting TXID","Esperando TXID","等待 TXID"),
    "paid": ("📦 Отправляем","📦 Sending","📦 Enviando","📦 发送中"),
    "granted": ("✅ Выдано","✅ Delivered","✅ Entregado","✅ 已发送"),
    "rejected": ("❌ Отказ","❌ Declined","❌ Rechazado","❌ 已拒绝"),
}
for state in ("review","verified","delivery_error"):
    SHOP_COPY[state] = SHOP_COPY["manual"]


SHOP_COPY.update({
    "alt": ("💬 Хочешь оплатить другой криптовалютой?","💬 Prefer another cryptocurrency?","💬 ¿Prefieres pagar con otra criptomoneda?","💬 想用其他加密货币付款？"),
    "contact": ("Напиши @shopexel номер заказа, монету и сеть. Я пришлю сумму и адрес для перевода.","Send @shopexel your order number, coin and network. I’ll reply with the amount and address.","Envía a @shopexel el número de pedido, la moneda y la red. Te enviaré el importe y la dirección.","请将订单号、币种和网络发给 @shopexel。我会回复付款金额和地址。"),
    "dm": ("💬 Написать продавцу ↗","💬 Message seller ↗","💬 Escribir al vendedor ↗","💬 联系卖家 ↗"),
    "tip": ("Выбери сеть, чтобы увидеть адрес и сумму перевода.","Choose a network to see the address and amount.","Elige una red para ver la dirección y el importe.","选择网络后即可查看地址和转账金额。"),
    "feedback": ("⭐ Как прошла покупка?","⭐ How was your purchase?","⭐ ¿Qué tal tu compra?","⭐ 这次购物体验如何？"),
    "thanks": ("Спасибо за оценку!","Thanks for your feedback!","¡Gracias por tu valoración!","感谢评价！"),
    "good": ("👍 Всё отлично","👍 Great","👍 Todo bien","👍 满意"),
    "bad": ("👎 Есть проблема","👎 Had a problem","👎 Hubo un problema","👎 有问题"),
})


def feedback_kb(lang, oid):
    return keyboard([[(tr(lang,"good"),f"vote:{oid}:1"),(tr(lang,"bad"),f"vote:{oid}:-1")]])


def record_vote(uid, oid, score):
    if score not in (-1, 1):
        return False
    with conn() as c:
        return bool(c.execute("""INSERT INTO reviews(user_id,rating,at,order_id)
            SELECT user_id,%s,%s,id FROM orders WHERE id=%s AND user_id=%s AND status='granted'
            ON CONFLICT(order_id) DO NOTHING RETURNING id""",
            (score,datetime.utcnow().isoformat(),oid,uid)).fetchone())


def tr(lang, key):
    return SHOP_COPY[key][("ru","en","es","zh").index(lang)]



CATALOG = sorted({item[0] for _, items in PROMPTS.values() for item in items})
NETWORKS = {"TRC20": "USDT_TRC_ADDRESS", "BEP20": "USDT_BEP_ADDRESS"}
WINDOW = timedelta(minutes=30)


def utc():
    return datetime.now(timezone.utc)


from decimal import Decimal, ROUND_CEILING
from telegram import LabeledPrice
from telegram.ext import PreCheckoutQueryHandler

SHOP_COPY.update({
    "stars": ("Оплатить","Pay","Pagar","支付"),
    "expired": ("Счёт устарел. Открой товар заново.","Invoice expired. Reopen the product.","Factura vencida. Abre el producto de nuevo.","账单已过期，请重新打开商品。"),
    "receipt": ("✅ Оплачено. Готовим заказ.","✅ Paid. Preparing your order.","✅ Pago recibido. Preparando tu pedido.","✅ 已付款，正在准备订单。"),
    "support": ("По вопросам оплаты отправь номер заказа @shopexel","For payment help send your order number to @shopexel","Para consultas sobre pagos envía tu número de pedido a @shopexel","付款问题请将订单号发送给 @shopexel"),
    "method": ("Выбери способ оплаты","Choose a payment method","Elige el método de pago","选择付款方式"),
})


SHOP_COPY["stars_pending"] = ("Ожидает оплаты","Awaiting payment","Pendiente de pago","等待付款")
SHOP_COPY["star_error"] = SHOP_COPY["manual"]


def stars_total(price):
    return int((Decimal(str(price))*80).to_integral_value(rounding=ROUND_CEILING))


async def invoice(q, uid, oid):
    with conn() as c:
        o = read_order(c, oid, True)
        if not o or o["user_id"] != uid or o["status"] not in ("invoice","stars"):
            return
        lang = o["language"]
        amount = o["stars"] or stars_total(o["price"])
        c.execute("UPDATE checks SET stars=%s,network='XTR' WHERE oid=%s",(amount,oid))
        c.execute("UPDATE orders SET status='stars' WHERE id=%s",(oid,))
        c.execute("UPDATE users SET pending_action=NULL,pending_order=NULL WHERE user_id=%s AND pending_action='txid'",(uid,))
    title = f"{tr(lang,'order')} #{oid}"
    item = o["prompt_name"] if o["plan"]=="prompt" else tr(lang,o["plan"])
    await q.message.chat.send_invoice(title=title,description=item[:250],payload=f"stars:{oid}",
        currency="XTR",prices=[LabeledPrice(title,amount)],provider_token="",start_parameter=f"order-{oid}")


def valid_bill(o,uid,payment):
    return bool(o and o["user_id"]==uid and o["status"]=="stars" and o["network"]=="XTR"
                and payment.currency=="XTR" and payment.total_amount==o["stars"]
                and payment.invoice_payload==f"stars:{o['id']}")


async def precheck(update,ctx):
    query = update.pre_checkout_query
    uid = query.from_user.id
    oid = int(query.invoice_payload.split(":")[-1])
    with conn() as c:
        o = read_order(c,oid,True)
        ok = valid_bill(o,uid,query)
        if ok:
            ok = bool(c.execute("""UPDATE checks SET checkout_until=now()+interval '2 minutes'
                        WHERE oid=%s AND (checkout_until IS NULL OR checkout_until<now()) RETURNING oid""",(oid,)).fetchone())
    await query.answer(ok=ok,error_message=None if ok else tr(get_lang(uid),"expired"))


def book_stars(uid,payment):
    oid = int(payment.invoice_payload.split(":")[-1])
    with conn() as c:
        o = read_order(c,oid,True)
        if not c.execute("""INSERT INTO star_receipts(charge,order_id,buyer,amount,currency)
                      VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING charge""",
                      (payment.telegram_payment_charge_id,oid,uid,payment.total_amount,payment.currency)).fetchone():
            return "duplicate"
        if not valid_bill(o,uid,payment):
            return "support"
        try:
            c.execute("SAVEPOINT fulfill")
            prepare_delivery(c,o,None)
        except Exception:
            c.execute("ROLLBACK TO SAVEPOINT fulfill")
            c.execute("UPDATE orders SET status='star_error' WHERE id=%s",(oid,))
            logging.exception("Stars fulfillment #%s",oid)
            return "support"
        c.execute("UPDATE star_receipts SET accepted=TRUE WHERE charge=%s",(payment.telegram_payment_charge_id,))
        return "receipt"


async def paid_stars(update,ctx):
    payment = update.message.successful_payment
    uid = update.effective_user.id
    result = book_stars(uid,payment)
    if result=="duplicate":
        return
    oid = int(payment.invoice_payload.split(":")[-1])
    if result=="support":
        for admin in ADMINS:
            await ctx.bot.send_message(admin,f"⚠️ Stars #{oid} · {uid} · {payment.total_amount} ⭐ · Проверьте star_receipts")
    await update.message.reply_text(f"#{oid} · "+tr(get_lang(uid),result))


async def pay_support(update,ctx):
    await update.message.reply_text(tr(get_lang(update.effective_user.id),"support"))


def payment_init():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS star_receipts(charge TEXT PRIMARY KEY,order_id BIGINT,
                  buyer BIGINT,amount BIGINT,currency TEXT,accepted BOOLEAN DEFAULT FALSE,created_at TIMESTAMPTZ DEFAULT now())""")
        c.execute("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS order_id INTEGER")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS reviews_per_order ON reviews(order_id)")
        c.execute("""
            CREATE TABLE IF NOT EXISTS materials(
                product TEXT, language TEXT, document TEXT NOT NULL, instruction TEXT NOT NULL,
                revision INTEGER NOT NULL, PRIMARY KEY(product,language));
            CREATE TABLE IF NOT EXISTS checks(
                oid INTEGER PRIMARY KEY REFERENCES orders(id), language TEXT NOT NULL,
                opened TIMESTAMPTZ NOT NULL, submitted TIMESTAMPTZ,
                network TEXT, wallet TEXT, reason TEXT DEFAULT '', notified BOOLEAN DEFAULT FALSE,
                approved_by BIGINT, approved_at TIMESTAMPTZ, code TEXT,
                retry_at TIMESTAMPTZ DEFAULT now(), attempts INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS shipments(
                pid INTEGER PRIMARY KEY REFERENCES purchases(id), revision INTEGER NOT NULL,
                sent BOOLEAN DEFAULT FALSE);
            CREATE TABLE IF NOT EXISTS used_hashes(
                hash TEXT PRIMARY KEY, oid INTEGER UNIQUE REFERENCES orders(id));
            CREATE TABLE IF NOT EXISTS tx_limits(uid BIGINT PRIMARY KEY, received TIMESTAMPTZ);
            CREATE INDEX IF NOT EXISTS shop_status_idx ON orders(status,id)
        """)
        c.execute("ALTER TABLE checks ADD COLUMN IF NOT EXISTS stars INTEGER")
        c.execute("ALTER TABLE checks ADD COLUMN IF NOT EXISTS checkout_until TIMESTAMPTZ")
        c.execute("""UPDATE users SET pending_action=NULL WHERE pending_action='txid'
                  AND NOT EXISTS(SELECT 1 FROM checks JOIN orders ON oid=id
                  WHERE oid=users.pending_order AND orders.user_id=users.user_id AND status='awaiting')""")


def keyboard(rows):
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=value)
                                  for label, value in row] for row in rows])


def quote_order(user, plan, name, lang):
    uid = user["user_id"]
    items = []
    if plan == "batch":
        items = get_cart(uid)
        if not items or any(x not in CATALOG for x in items):
            raise ValueError(tr(lang,"cart"))
        name = json.dumps(items, ensure_ascii=False)
        price = cart_calc(uid, items)[2]
    elif plan == "prompt" and name in CATALOG:
        items = [name]
        price = apply_promo(prompt_price(name), uid)
    elif plan in ("life", "month", "upgrade"):
        if plan == "upgrade" and not upgrade_eligible(uid):
            raise ValueError("Upgrade unavailable")
        price = calc_price(plan, uid)
    else:
        raise ValueError("Invalid product")
    if price <= 0:
        raise ValueError(tr(lang,"price"))
    now = utc()
    with conn() as c:
        c.execute("SELECT user_id FROM users WHERE user_id=%s FOR UPDATE", (uid,))
        files = []
        for item in items:
            asset = c.execute("SELECT * FROM materials WHERE product=%s AND language=%s",
                              (item, lang)).fetchone()
            if not asset:
                raise ValueError(f"📦 {item} ({lang}) · "+tr(lang,"unavailable"))
            files.append(asset)
        oid = c.execute("""INSERT INTO orders(user_id,username,plan,status,created_at,price,promo,prompt_name)
                        VALUES(%s,%s,%s,'invoice',%s,%s,%s,%s) RETURNING id""",
                        (uid, user["username"], plan, now.replace(tzinfo=None).isoformat(),
                         price, user["promo_code"], name)).fetchone()[0]
        c.execute("INSERT INTO checks(oid,language,opened) VALUES(%s,%s,%s)", (oid, lang, now))
        for asset in files:
            pid = c.execute("""INSERT INTO purchases(user_id,order_id,kind,prompt_name,status,created_at,file_id,caption)
                            VALUES(%s,%s,'prompt',%s,'pending',%s,%s,%s) RETURNING id""",
                            (uid, oid, asset["product"], now.isoformat(), asset["document"],
                             asset["instruction"])).fetchone()[0]
            c.execute("INSERT INTO shipments(pid,revision) VALUES(%s,%s)", (pid, asset["revision"]))
    return oid, price


async def checkout(q, user, plan, name, lang):
    try:
        oid, price = quote_order(user, plan, name, lang)
    except ValueError as exc:
        await q.message.reply_text(str(exc))
        return
    buttons = [[("💵 USDT · "+net, f"net:{oid}:{net}")] for net in NETWORKS if os.getenv(NETWORKS[net])]
    if os.getenv("BTC_ADDRESS"):
        buttons.append([("₿ Bitcoin", f"net:{oid}:BTC")])
    item = name if plan == "prompt" else tr(lang,plan)
    rows = [[InlineKeyboardButton(f"⭐ {tr(lang,'stars')} · {stars_total(price)} ⭐",callback_data=f"stars:{oid}")]]
    rows.extend(keyboard(buttons).inline_keyboard)
    rows.append([InlineKeyboardButton(tr(lang,"dm"),url="https://t.me/shopexel")])
    await q.message.reply_text(
        f"🛍 <b>{tr(lang,'order')} #{oid}</b>\n📦 {escape(item)}\n💰 <b>${price}</b>\n\n"
        f"🌐 <b>{tr(lang,'method')}</b>\n{tr(lang,'tip')}\n\n"
        f"<b>{tr(lang,'alt')}</b>\n{tr(lang,'contact')}",
        parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))


def read_order(c, oid, lock=False):
    return c.execute("SELECT o.*,k.* FROM orders o JOIN checks k ON o.id=k.oid WHERE o.id=%s"
                     + (" FOR UPDATE" if lock else ""), (oid,)).fetchone()


async def network(q, uid, oid, net):
    if net not in (*NETWORKS, "BTC"):
        return
    wallet = os.getenv("BTC_ADDRESS") if net == "BTC" else os.getenv(NETWORKS[net])
    if not wallet:
        return
    with conn() as c:
        o = read_order(c, oid, True)
        if not o or o["user_id"] != uid or o["status"] != "invoice":
            return
        c.execute("UPDATE checks SET wallet=%s, network=%s,opened=now() WHERE oid=%s",
                  (wallet, net, oid))
        c.execute("UPDATE orders SET status='awaiting' WHERE id=%s", (oid,))
        c.execute("UPDATE users SET pending_action='txid', pending_order=%s WHERE user_id=%s", (oid, uid))
    lang = o["language"]
    amount = f"${o['price']} · " + tr(lang,"rate") if net == "BTC" else f"{o['price']} USDT"
    await q.message.reply_text(
        f"💳 <b>{tr(lang,'order')} #{oid}</b>\n\n💰 {amount}\n🌐 {net}\n📍 <code>{escape(wallet)}</code>\n\n"
        + tr(lang,"send"), parse_mode="HTML",
        reply_markup=keyboard([[(f"🧾 TXID #{oid}", f"tx:{oid}")]]))


def receive(uid, oid, value):
    tx = chain.normalize(value)
    now = utc()
    with conn() as c:
        c.execute("SELECT user_id FROM users WHERE user_id=%s FOR UPDATE", (uid,))
        o = read_order(c, oid, True)
        if not o or o["user_id"] != uid or o["status"] != "awaiting":
            return tr(get_lang(uid),"missing")
        last = c.execute("SELECT received FROM tx_limits WHERE uid=%s", (uid,)).fetchone()
        if last and now - last[0] < timedelta(seconds=TXID_COOLDOWN):
            return TEXTS[o["language"]]["txid_cooldown"]
        c.execute("""INSERT INTO tx_limits VALUES(%s,%s) ON CONFLICT(uid)
                   DO UPDATE SET received=excluded.received""", (uid, now))
        reason = ""
        if not tx:
            reason = "Неверный формат TXID"
        elif c.execute("""SELECT 1 FROM orders WHERE lower(regexp_replace(txid,'^0[xX]',''))=%s
                        AND status IN ('granted','paid','delivery_error')""", (tx,)).fetchone():
            reason = "TXID уже использован"
        c.execute("UPDATE orders SET txid=%s,status=%s WHERE id=%s",
                  (tx or value[:128], "review" if reason else "checking", oid))
        c.execute("UPDATE checks SET reason=%s,submitted=%s,retry_at=%s WHERE oid=%s",
                  (reason, now, now, oid))
        c.execute("UPDATE users SET pending_action=NULL,pending_order=NULL WHERE user_id=%s", (uid,))
    return f"🧾 #{oid} · " + tr(o["language"], "manual" if reason else "checking")


async def verify(oid):
    with conn() as c:
        o = read_order(c, oid)
    if o["status"] != "checking":
        return
    result = None
    if utc() < o["submitted"] + WINDOW:
        try:
            result = await chain.check(o)
        except Exception as exc:
            logging.warning("RPC #%s: %s", oid, type(exc).__name__)
    if utc() >= o["submitted"] + WINDOW:
        result = ("review", "30 минут без подтверждения сети или ответа API")
    with conn() as c:
        if result:
            status, reason = result
            c.execute("UPDATE orders SET status=%s WHERE id=%s AND status='checking' RETURNING id",
                      (status, oid))
            if c.fetchone():
                c.execute("UPDATE checks SET reason=%s WHERE oid=%s", (reason, oid))
        else:
            c.execute("UPDATE checks SET retry_at=now()+interval '30 seconds' WHERE oid=%s", (oid,))


def approve(oid, admin, manual):
    if admin not in ADMINS:
        return "Нет доступа"
    with conn() as c:
        o = read_order(c, oid, True)
        if not o or o["status"] != ("review" if manual is not None else "verified"):
            return "Статус изменился. Обновите список."
        tx = chain.normalize(o["txid"])
        if manual is not None and token_for(o) != manual:
            return "Карточка устарела"
        if not tx:
            return "Сначала укажите верный TXID через /fix номер TXID"
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (tx,))
        if c.execute("""SELECT 1 FROM orders WHERE id<>%s AND
                     lower(regexp_replace(txid,'^0[xX]',''))=%s AND status IN ('granted','paid','delivery_error')""",
                     (oid, tx)).fetchone():
            return "Перевод использован. Сверьте заказ и исправьте TXID через /fix."
        if not c.execute("""INSERT INTO used_hashes VALUES(%s,%s)
                         ON CONFLICT DO NOTHING RETURNING oid""", (tx, oid)).fetchone():
            return "Этот перевод уже зачтён"
        prepare_delivery(c,o,admin)
    return f"#{oid} · Оплата принята, выдача в очереди"


def prepare_delivery(c,o,admin):
    oid = o["id"]
    uid = o["user_id"]
    code = None
    if o["plan"] in ("month", "life"):
        code = "EXEL-" + secrets.token_hex(4).upper()
        c.execute("INSERT INTO codes(code,plan) VALUES(%s,%s)", (code, o["plan"]))
    elif o["plan"] == "upgrade":
        if not c.execute("""UPDATE subs SET plan='life',expires_at=NULL,activated_at=%s
                         WHERE user_id=%s AND plan='month' RETURNING user_id""",
                         (datetime.utcnow().isoformat(), uid)).fetchone():
            raise ValueError("Нет месячной подписки для обновления")
    user = c.execute("SELECT ref_by,cart FROM users WHERE user_id=%s FOR UPDATE", (uid,)).fetchone()
    reward = round(float(o["price"]) * REF_PCT, 2)
    if user["ref_by"] and reward > 0:
        c.execute("INSERT INTO ref_earn(owner_id,buyer_id,plan,amount,at) VALUES(%s,%s,%s,%s,%s)",
                  (user["ref_by"], uid, o["plan"], reward, datetime.utcnow().isoformat()))
    if o["plan"] == "batch" and json.loads(user["cart"] or "[]") == json.loads(o["prompt_name"]):
        c.execute("UPDATE users SET cart=NULL WHERE user_id=%s", (uid,))
    c.execute("UPDATE users SET promo_code=NULL,promo_pct=0 WHERE user_id=%s AND promo_code=%s",
              (uid, o["promo"]))
    c.execute("UPDATE checks SET approved_by=%s,approved_at=now(),code=%s,retry_at=now() WHERE oid=%s",
              (admin, code, oid))
    c.execute("UPDATE orders SET status='paid' WHERE id=%s", (oid,))


async def deliver(bot, oid):
    with conn() as c:
        o = read_order(c, oid, True)
        if o["status"] != "paid" or o["retry_at"] > utc():
            return
        c.execute("UPDATE checks SET retry_at=now()+interval '5 minutes' WHERE oid=%s", (oid,))
        parts = c.execute("""SELECT p.* FROM purchases p JOIN shipments s ON p.id=s.pid
                          WHERE p.order_id=%s AND NOT s.sent ORDER BY p.id""", (oid,)).fetchall()
    uid = o["user_id"]
    t = TEXTS[o["language"]]
    try:
        if o["code"]:
            await bot.send_message(uid, t["granted_" + o["plan"]].format(code=o["code"]), parse_mode="HTML")
        elif o["plan"] == "upgrade":
            await bot.send_message(uid, t["upgrade_success"], parse_mode="HTML")
        else:
            for p in parts:
                await bot.send_document(uid, p["file_id"], caption=p["caption"])
                with conn() as c:
                    c.execute("UPDATE shipments SET sent=TRUE WHERE pid=%s", (p["id"],))
                    c.execute("UPDATE purchases SET status='delivered' WHERE id=%s", (p["id"],))
    except Exception as exc:
        with conn() as c:
            c.execute("""UPDATE checks SET attempts=attempts+1,reason=%s,
                       retry_at=now()+interval '1 minute',notified=FALSE WHERE oid=%s""",
                      ("Сбой отправки: " + type(exc).__name__, oid))
            if o["attempts"] >= 4:
                c.execute("UPDATE orders SET status='delivery_error' WHERE id=%s", (oid,))
        return
    with conn() as c:
        c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
    lang = o["language"]
    try:
        await bot.send_message(uid, f"#{oid} · "+tr(lang,"feedback"), reply_markup=feedback_kb(lang,oid))
    except Exception as exc:
        logging.warning("Feedback #%s: %s", oid, type(exc).__name__)



async def card(bot, admin, o):
    oid = o["id"]
    status = o["status"]
    if status == "delivery_error":
        buttons = [[("Повторить отправку", f"retry:{oid}")]]
    elif status == "verified":
        buttons = [[("✅ Зачислено — выдать", f"credit:{oid}")],
                   [("🔍 Проверить вручную", f"hold:{oid}")]]
    else:
        buttons = [[("📦 Выдать вручную", f"manual:{oid}")]]
    if status in ("review","verified"):
        buttons.append([("❌ Отказать",f"deny:{oid}")])
    label = {"review":"🟠 Ручная проверка","verified":"🟢 Сеть подтвердила перевод","delivery_error":"🔴 Ошибка выдачи"}[status]
    await bot.send_message(admin,
        f"<b>{label} · #{oid}</b>\n👤 @{escape(o['username'] or '—')} ({o['user_id']})\n📦 "
        f"{escape((o['prompt_name'] or o['plan'])[:350])} · ${o['price']} · {o['network']}\n"
        f"Адрес <code>{escape(o['wallet'])}</code>\nTXID <code>{escape(o['txid'])}</code>\n"
        f"Заказ {o['opened']:%Y-%m-%d %H:%M UTC} · TXID {o['submitted']:%H:%M UTC}\n"
        f"{escape(o['reason'])}\nСверьте зачисление и плательщика в кошельке перед выдачей.",
        parse_mode="HTML", reply_markup=keyboard(buttons))


async def notify_admins(bot, oid):
    with conn() as c:
        o = read_order(c, oid)
    if o["notified"] or o["status"] not in ("verified", "review", "delivery_error"):
        return
    sent = False
    for admin in ADMINS:
        try:
            await card(bot, admin, o)
            sent = True
        except Exception as exc:
            logging.warning("Admin #%s: %s", oid, type(exc).__name__)
    if sent:
        with conn() as c:
            c.execute("UPDATE checks SET notified=TRUE WHERE oid=%s", (oid,))
        try:
            await bot.send_message(o["user_id"], f"📋 #{oid} · "+tr(o["language"],"manual"))
        except Exception:
            logging.warning("Buyer unavailable #%s", oid)


async def payments_job(ctx):
    with conn() as c:
        rows = c.execute("""SELECT id,status FROM orders JOIN checks ON id=oid
                         WHERE (status IN ('checking','paid') AND retry_at<=now())
                         OR (status IN ('review','verified','delivery_error') AND NOT notified)
                         ORDER BY retry_at LIMIT 50""").fetchall()

    async def process(row):
        oid = row["id"]
        try:
            if row["status"] == "checking":
                await verify(oid)
            if row["status"] == "paid":
                await deliver(ctx.bot, oid)
            await notify_admins(ctx.bot, oid)
        except Exception:
            logging.exception("Order #%s", oid)

    for i in range(0, len(rows), 5):
        await asyncio.gather(*(process(row) for row in rows[i:i+5]))


async def shop_command(update, ctx):
    uid = update.effective_user.id
    msg = update.message
    cmd = msg.text.split()[0].split("@")[0]
    if cmd == "/orders":
        lang = get_lang(uid)
        with conn() as c:
            rows = c.execute("""SELECT id,status,price,stars FROM orders JOIN checks ON id=oid
                              WHERE user_id=%s ORDER BY id DESC LIMIT 25""", (uid,)).fetchall()
        buttons = []
        lines = []
        for row in rows:
            oid = row["id"]
            if row["stars"]:
                lines.append(f"🧾 #{oid} · {row['stars']} ⭐ · {tr(lang,'stars_pending' if row['status']=='stars' else row['status'])}")
                continue
            lines.append(f"🧾 #{oid} · ${row['price']} · {tr(lang,'stars_pending' if row['status']=='stars' else row['status'])}")
            if row["status"] == "awaiting":
                buttons.append([(f"TXID #{oid}", f"tx:{oid}")])
        if rows:
            await msg.reply_text("\n".join(lines), reply_markup=keyboard(buttons) if buttons else None)
        if not rows:
            await msg.reply_text(tr(get_lang(uid),"empty"))
        return
    if uid not in ADMINS:
        return
    if cmd == "/fix":
        if len(ctx.args) != 2 or not ctx.args[0].isdigit() or not chain.normalize(ctx.args[1]):
            await msg.reply_text("/fix 125 TXID")
            return
        oid = int(ctx.args[0])
        with conn() as c:
            o = read_order(c, oid, True)
            if not o or o["status"] != "review":
                return
            c.execute("UPDATE orders SET txid=%s,status='checking' WHERE id=%s",
                      (chain.normalize(ctx.args[1]), oid))
            c.execute("""UPDATE checks SET submitted=now(),retry_at=now(),notified=FALSE,
                      reason='' WHERE oid=%s""", (oid,))
        await msg.reply_text(f"#{oid} · Повторная проверка")
        return
    if cmd == "/queue":
        await queue_list(ctx.bot, uid, int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 0)
        return
    if cmd == "/cancelupload":
        ctx.user_data.pop("upload", None)
        await msg.reply_text("Загрузка отменена")
        return
    await assets_list(msg)


async def queue_list(bot, uid, after):
    with conn() as c:
        rows = c.execute("""SELECT o.*,k.* FROM orders o JOIN checks k ON o.id=k.oid
                          WHERE status IN ('verified','review','delivery_error') AND id>%s
                          ORDER BY id LIMIT 6""", (after,)).fetchall()
    for o in rows[:5]:
        await card(bot, uid, o)
    if len(rows) > 5:
        await bot.send_message(uid, f"Далее /queue {rows[4]['id']}")
    if not rows:
        await bot.send_message(uid, "Очередь пуста")
    return


async def assets_list(msg):
    with conn() as c:
        assets = {(r["product"], r["language"]) for r in c.execute("SELECT * FROM materials").fetchall()}
    for start in range(0, len(CATALOG), 15):
        buttons = []
        for i in range(start, min(start+15, len(CATALOG))):
            name = CATALOG[i]
            langs = " ".join(lang for lang in TEXTS if (name, lang) in assets)
            buttons.append([(f"{name} · {langs or '—'}", f"asset:{i}")])
        await msg.reply_text("Товар · загруженные языки", reply_markup=keyboard(buttons))


async def upload(msg, ctx):
    draft = ctx.user_data["upload"]
    if "file" not in draft:
        if not msg.document:
            await msg.reply_text("Нужен документ. /cancelupload")
            return
        draft["file"] = msg.document.file_id
        await msg.reply_text("Теперь отправьте инструкцию обычным текстом до 900 символов.")
        return
    instruction = (msg.text or "").strip()
    if not instruction or len(instruction.encode("utf-16-le")) > 1800:
        await msg.reply_text("Введите от 1 до 900 символов. /cancelupload")
        return
    draft["text"] = instruction
    draft["token"] = secrets.token_hex(8)
    await msg.reply_document(draft["file"], caption=instruction,
        reply_markup=keyboard([[(f"Сохранить · {draft['name']} · {draft['lang']}", "save:" + draft["token"])]]))


def token_for(o):
    import hashlib
    return hashlib.sha256(o["txid"].encode()).hexdigest()[:16]


async def shop_button(q, ctx, uid, data):
    action, *args = data.split(":")
    if q.message.chat.type != "private":
        return
    if action == "stars":
        await invoice(q,uid,int(args[0]))
        return
    if action == "net":
        await network(q, uid, int(args[0]), args[1])
        return
    if action == "tx":
        with conn() as c:
            o = read_order(c, int(args[0]))
            if not o or o["user_id"] != uid or o["status"] != "awaiting":
                return
            c.execute("UPDATE users SET pending_action='txid', pending_order=%s WHERE user_id=%s",
                      (o["id"], uid))
        await q.message.reply_text(f"🧾 #{o['id']} · {o['network']}\n"+tr(o["language"],"hash"))
        return
    if uid not in ADMINS:
        return
    if action == "queue":
        await queue_list(ctx.bot, uid, 0)
        return
    if action == "assets":
        await assets_list(q.message)
        return
    if action == "asset":
        await q.message.reply_text(CATALOG[int(args[0])], reply_markup=keyboard(
            [[(lang, f"langfile:{args[0]}:{lang}") for lang in TEXTS]]))
        return
    if action == "langfile":
        ctx.user_data["upload"] = {"name": CATALOG[int(args[0])], "lang": args[1]}
        await q.message.reply_text("Отправьте документ. /cancelupload")
        return
    if action == "save":
        draft = ctx.user_data.get("upload", {})
        if draft.get("token") != args[0]:
            return
        with conn() as c:
            rev = c.execute("""INSERT INTO materials VALUES(%s,%s,%s,%s,1)
                            ON CONFLICT(product,language) DO UPDATE SET document=excluded.document,
                            instruction=excluded.instruction, revision=materials.revision+1 RETURNING revision""",
                            (draft["name"], draft["lang"], draft["file"], draft["text"])).fetchone()[0]
        ctx.user_data.pop("upload")
        await q.message.reply_text(f"Сохранено · версия {rev}")
        return
    oid = int(args[0])
    if action in ("deny","decline"):
        with conn() as c:
            o = read_order(c, oid, True)
            if not o or o["status"] not in ("review","verified"):
                return
            if action == "decline":
                if args[1] != token_for(o):
                    return
                c.execute("UPDATE orders SET status='rejected' WHERE id=%s", (oid,))
                c.execute("UPDATE purchases SET status='rejected' WHERE order_id=%s", (oid,))
                c.execute("UPDATE checks SET reason=%s WHERE oid=%s", (f"Отказ администратора {uid}",oid))
        if action == "deny":
            await q.message.reply_text(f"❌ Отклонить заказ #{oid}? Покупатель получит уведомление.",
                reply_markup=keyboard([[("Да, отказать",f"decline:{oid}:{token_for(o)}")]]))
        else:
            await q.message.reply_text(f"❌ Заказ #{oid} отклонён")
            await ctx.bot.send_message(o["user_id"], f"#{oid} · "+tr(o["language"],"denied"))
        return
    if action == "manual":
        with conn() as c:
            o = read_order(c, oid)
        if o and o["status"] == "review":
            await q.message.reply_text(f"#{oid} · Проверьте владельца перевода и зачисление. TXID: {o['txid']}",
                reply_markup=keyboard([[("Проверил вручную — выдать", f"accept:{oid}:{token_for(o)}")]]))
        return
    if action in ("credit", "accept"):
        try:
            result = approve(oid, uid, args[1] if action == "accept" else None)
        except ValueError as exc:
            result = str(exc)
        await q.message.reply_text(result)
        return
    with conn() as c:
        o = read_order(c, oid, True)
        if action == "hold" and o["status"] == "verified":
            c.execute("UPDATE orders SET status='review' WHERE id=%s", (oid,))
            c.execute("UPDATE checks SET reason='Дополнительная сверка',notified=FALSE WHERE oid=%s", (oid,))
        elif action == "retry" and o["status"] == "delivery_error":
            c.execute("UPDATE orders SET status='paid' WHERE id=%s", (oid,))
            c.execute("UPDATE checks SET attempts=0,retry_at=now() WHERE oid=%s", (oid,))
        else:
            return
    await q.message.reply_text(f"#{oid} · Принято")


def main():
    init()
    payment_init()
    for net, key in NETWORKS.items():
        if os.getenv(key):
            chain.recipient(net, os.environ[key])
    if not ADMINS or any(x<=0 for x in ADMINS):
        raise RuntimeError("ADMINS required")
    if os.getenv("USDT_BEP_ADDRESS") and not os.getenv("BSC_RPC_URL","").startswith("https://"):
        raise RuntimeError("BSC_RPC_URL required")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.info("photos: welcome=%s month=%s life=%s profile=%s prompts=%s",
                 bool(PHOTO_WELCOME), bool(PHOTO_MONTH), bool(PHOTO_LIFE), bool(PHOTO_PROFILE), bool(PHOTO_PROMPTS))
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(PreCheckoutQueryHandler(precheck))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT,paid_stars))
    app.add_handler(CommandHandler("paysupport",pay_support))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("lang", lang_cmd))
    app.add_handler(CommandHandler("profile", profile_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CommandHandler("find", find_cmd))
    app.add_handler(CommandHandler("newcode", newcode))
    app.add_handler(CommandHandler("subs", subs))
    app.add_handler(CommandHandler("kick", kick))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("codes", codes_cmd))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CommandHandler("send", send_user))
    app.add_handler(CommandHandler(["assets","cancelupload","orders","queue","fix"], shop_command, filters=filters.ChatType.PRIVATE))
    app.job_queue.run_repeating(payments_job, interval=10, first=2, job_kwargs={"max_instances": 1})
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & (filters.TEXT | filters.Document.ALL | filters.PHOTO) & ~filters.COMMAND, on_text))
    app.job_queue.run_repeating(kick_expired, interval=600, first=30)
    app.job_queue.run_repeating(remind_expiring, interval=6 * 3600, first=60)
    app.job_queue.run_repeating(month_followup, interval=3600, first=120)
    app.run_polling()


if __name__ == "__main__":
    main()
