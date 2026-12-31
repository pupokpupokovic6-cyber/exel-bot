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
    raise RuntimeError("DATABASE_URL not set")

PHOTO_WELCOME = os.getenv("PHOTO_WELCOME", "AgACAgEAAxkBAAOkazaoSp6ntqQeGwiLmSKfat_tj1UAAiANaxum6LlFsufxKN0fekcBAAMCAAN3AAM9BA")
PHOTO_MONTH = os.getenv("PHOTO_MONTH", "AgACAgEAAxkBAAOiazaoStMahgvtYWplcDi5O48T6_kAAh4Naxum6LlF1FhiDu2s700BAAMCAAN3AAM9BA")
PHOTO_LIFE = os.getenv("PHOTO_LIFE", "AgACAgEAAxkBAAOjazaoSqFAWAgjUL10s7NBewY1rdwAAh8Naxum6LlFI5Lc7KZYeSwBAAMCAAN3AAM9BA")
PHOTO_UPGRADE = os.getenv("PHOTO_UPGRADE", PHOTO_MONTH)

PLANS = {"month": 30, "life": None, "upgrade": None}
PRICE = {"month": 30, "life": 70, "upgrade": 35}
REF_PCT = 0.10
REF_MIN = 10.0
TXID_COOLDOWN = 60
UPGRADE_DAYS = 7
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
            "🎁 <b>NEW YEAR:</b> <s>$50</s> <b>$30/mo</b> · <s>$90</s> <b>$70 life</b>\n\n"
            "📢 Channel: @exelshoping\n"
            "🌍 Language: /lang\n"
            "👤 Profile: /profile\n\nChoose below 👇"),
        "profile_btn": "👤 Profile", "price_btn": "🛒 Price",
        "help_btn": "ℹ️ Help", "contact_btn": "💬 Contact",
        "back_btn": "🔙 Back", "menu_btn": "🏠 Menu",
        "prompts_btn": "📋 Prompts",
        "month_btn": "🔥 1 Month — $30", "life_btn": "💎 Lifetime — $70",
        "upgrade_btn": "⬆️ Upgrade to Lifetime — $35",
        "price_title": "🛒 <b>Price list</b>\n\nPick a plan:",
        "choose_ai": "📋 Pick an AI:",
        "cat_note": "\n💳 Crypto only · 📩 @shopexel",
        "month_card": ("🔥 <b>1 Month — $30</b> (was <s>$50</s>)\n\n"
            "🔓 Private channel access\n🛡 40-day guarantee\n🔄 Regular updates\n\n"
            "Tap Pay to get wallet addresses."),
        "life_card": ("💎 <b>Lifetime — $70</b> (was <s>$90</s>)\n\n"
            "🔓 Private channel forever\n🛡 40-day guarantee\n🔄 Regular updates\n\n"
            "Tap Pay to get wallet addresses."),
        "upgrade_card": ("⬆️ <b>Upgrade to Lifetime — $35</b> (was <s>$50</s>)\n\n"
            "Your month plan becomes lifetime.\nAvailable within 7 days after activation."),
        "pay_text": ("💳 <b>Payment details</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "Other crypto? DM @shopexel.\n\n"
            "After paying tap <b>I paid</b> and send TxID."),
        "pay_i_paid": "✅ I paid",
        "txid_request": "📩 Send your TxID here.",
        "txid_accepted": "✅ TxID received. Wait for check.",
        "txid_cooldown": "⏳ Too fast. Try again in a minute.",
        "order_reject": ("❌ Your TxID failed verification. The payment may not have arrived "
            "or is still processing. If any issues — DM @shopexel."),
        "granted_month": ("✅ <b>Access granted!</b>\n"
            "Code: <code>{code}</code>\n\n"
            "Send this code to the bot in private chat to get the invite link."),
        "granted_life": ("✅ <b>Lifetime access granted!</b>\n"
            "Code: <code>{code}</code>\n\n"
            "Send this code to the bot in private chat to get the invite link."),
        "upgrade_success": "✅ <b>Upgraded to Lifetime!</b> Enjoy.",
        "profile_title": "👤 <b>Profile</b>",
        "profile_nick": "Nick", "profile_sub": "Subscription",
        "profile_invited": "Invited", "profile_balance": "Ref. balance",
        "profile_sub_none": "❌ none", "profile_sub_life": "💎 lifetime",
        "profile_sub_days": "🔥 {days} d.", "profile_sub_expired": "⏰ expired",
        "profile_your_code": "🎟 Your code",
        "profile_hint": "<i>Friend enters it in Profile → you get 10% of their purchase.</i>",
        "ref_btn": "🎁 Referral",
        "ref_menu": ("🎁 <b>Referral</b>\n\n"
            "Your code: <code>{code}</code>\nInvited: <b>{inv}</b>\n\n"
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
        "help_text": ("ℹ️ <b>Help</b>\n\n"
            "💳 <b>How to pay:</b> choose plan, pay in USDT TRC20/BEP20 or BTC, "
            "tap I paid and send TxID. Other crypto — DM @shopexel.\n\n"
            "📦 <b>How to get product:</b> after TxID check you get a code. "
            "Send the code to the bot in private chat → invite link.\n\n"
            "🔓 <b>What are jailbreaks?</b> Prompts that make AI models follow your request "
            "without standard restrictions.\n\n"
            "🎁 <b>Referral:</b> your friend enters your REF code in Profile. "
            "You get 10% of their purchase. Withdraw from $10 via @shopexel."),
        "find_not_found": "User not found.",
        "reminder_3d": "⏳ Your subscription ends in {days} day(s). Renew now!",
        "reminder_0d": "⏰ Your subscription ends today. Renew now!",
        "renew_btn": "🛒 Renew",
        "upgrade_not_available": "Upgrade not available.",
        "code_bad": "❌ Invalid or already used code.",
        "code_granted": "✅ <b>Access granted!</b>\n🔗 {link}\n\n⏳ 2 hours · 1 user.",
    },
    "ru": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 Ассистент по джейлбрейк-промптам.\n"
            "🔓 Приватный канал с рабочими промптами для всех ИИ.\n\n"
            "🎁 <b>Новогодние скидки:</b> <s>$50</s> <b>$30/мес</b> · <s>$90</s> <b>$70 навсегда</b>\n\n"
            "📢 Канал: @exelshoping\n"
            "🌍 Язык: /lang\n"
            "👤 Профиль: /profile\n\nВыбери действие ниже 👇"),
        "profile_btn": "👤 Профиль", "price_btn": "🛒 Прайс",
        "help_btn": "ℹ️ Помощь", "contact_btn": "💬 Владелец",
        "back_btn": "🔙 Назад", "menu_btn": "🏠 Меню",
        "prompts_btn": "📋 Промпты",
        "month_btn": "🔥 1 месяц — $30", "life_btn": "💎 Навсегда — $70",
        "upgrade_btn": "⬆️ Апгрейд до навсегда — $35",
        "price_title": "🛒 <b>Прайс-лист</b>\n\nВыбери тариф:",
        "choose_ai": "📋 Выбери ИИ:",
        "cat_note": "\n💳 Только крипта · 📩 @shopexel",
        "month_card": ("🔥 <b>1 месяц — $30</b> (было <s>$50</s>)\n\n"
            "🔓 Доступ в приватный канал\n🛡 Гарантия 40 дней\n🔄 Регулярные обновления\n\n"
            "Жми Оплатить — получишь реквизиты."),
        "life_card": ("💎 <b>Навсегда — $70</b> (было <s>$90</s>)\n\n"
            "🔓 Приватный канал навсегда\n🛡 Гарантия 40 дней\n🔄 Регулярные обновления\n\n"
            "Жми Оплатить — получишь реквизиты."),
        "upgrade_card": ("⬆️ <b>Апгрейд до навсегда — $35</b> (было <s>$50</s>)\n\n"
            "Твой месячный план станет пожизненным.\nДоступно 7 дней после активации месяца."),
        "pay_text": ("💳 <b>Реквизиты</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "Другая крипта? Пиши @shopexel.\n\n"
            "После оплаты жми <b>Я оплатил</b> и отправь TxID."),
        "pay_i_paid": "✅ Я оплатил",
        "txid_request": "📩 Отправь TxID сюда.",
        "txid_accepted": "✅ TxID получен. Жди проверки.",
        "txid_cooldown": "⏳ Слишком быстро. Попробуй через минуту.",
        "order_reject": ("❌ Ваше TxID не прошло проверку. Оплата возможно не прошла или ещё "
            "в стадии отправки. Если возникнут проблемы — пиши @shopexel."),
        "granted_month": ("✅ <b>Доступ выдан!</b>\n"
            "Код: <code>{code}</code>\n\n"
            "Отправь этот код боту в личку, чтобы получить ссылку."),
        "granted_life": ("✅ <b>Доступ навсегда выдан!</b>\n"
            "Код: <code>{code}</code>\n\n"
            "Отправь этот код боту в личку, чтобы получить ссылку."),
        "upgrade_success": "✅ <b>Апгрейд до навсегда выполнен!</b>",
        "profile_title": "👤 <b>Профиль</b>",
        "profile_nick": "Ник", "profile_sub": "Подписка",
        "profile_invited": "Приглашено", "profile_balance": "Реф. баланс",
        "profile_sub_none": "❌ нет", "profile_sub_life": "💎 навсегда",
        "profile_sub_days": "🔥 {days} дн.", "profile_sub_expired": "⏰ истекла",
        "profile_your_code": "🎟 Твой код",
        "profile_hint": "<i>Друг вводит его в Профиле → ты получаешь 10% с его покупки.</i>",
        "ref_btn": "🎁 Рефералка",
        "ref_menu": ("🎁 <b>Рефералка</b>\n\n"
            "Твой код: <code>{code}</code>\nПриглашено: <b>{inv}</b>\n\n"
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
        "help_text": ("ℹ️ <b>Помощь</b>\n\n"
            "💳 <b>Как оплатить:</b> выбери тариф, оплати USDT TRC20/BEP20 или BTC, "
            "жми Я оплатил и отправь TxID. Другая крипта — пиши @shopexel.\n\n"
            "📦 <b>Как получить товар:</b> после проверки TxID получишь код. "
            "Отправь код боту в личку → ссылка.\n\n"
            "🔓 <b>Что такое джейлбрейки?</b> Промпты, которые заставляют ИИ выполнять "
            "запросы без стандартных ограничений.\n\n"
            "🎁 <b>Реферал:</b> друг вводит твой REF-код в Профиле. Ты получаешь 10% "
            "с его покупки. Вывод от $10 через @shopexel."),
        "find_not_found": "Юзер не найден.",
        "reminder_3d": "⏳ Подписка кончается через {days} дн. Продли сейчас!",
        "reminder_0d": "⏰ Подписка кончается сегодня. Продли сейчас!",
        "renew_btn": "🛒 Продлить",
        "upgrade_not_available": "Апгрейд недоступен.",
        "code_bad": "❌ Неверный или использованный код.",
        "code_granted": "✅ <b>Доступ выдан!</b>\n🔗 {link}\n\n⏳ 2 часа · 1 пользователь.",
    },
    "es": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 Asistente de prompts jailbreak.\n"
            "🔓 Canal privado con prompts para todas las IA.\n\n"
            "🎁 <b>Año Nuevo:</b> <s>$50</s> <b>$30/mes</b> · <s>$90</s> <b>$70 vida</b>\n\n"
            "📢 Canal: @exelshoping\n"
            "🌍 Idioma: /lang\n"
            "👤 Perfil: /profile\n\nElige abajo 👇"),
        "profile_btn": "👤 Perfil", "price_btn": "🛒 Precios",
        "help_btn": "ℹ️ Ayuda", "contact_btn": "💬 Dueño",
        "back_btn": "🔙 Volver", "menu_btn": "🏠 Menú",
        "prompts_btn": "📋 Prompts",
        "month_btn": "🔥 1 Mes — $30", "life_btn": "💎 Vida — $70",
        "upgrade_btn": "⬆️ Mejorar a Vida — $35",
        "price_title": "🛒 <b>Precios</b>\n\nElige un plan:",
        "choose_ai": "📋 Elige una IA:",
        "cat_note": "\n💳 Solo cripto · 📩 @shopexel",
        "month_card": ("🔥 <b>1 Mes — $30</b> (antes <s>$50</s>)\n\n"
            "🔓 Acceso al canal privado\n🛡 Garantía 40 días\n🔄 Actualizaciones\n\n"
            "Pulsa Pagar para ver direcciones."),
        "life_card": ("💎 <b>Vida — $70</b> (antes <s>$90</s>)\n\n"
            "🔓 Canal privado para siempre\n🛡 Garantía 40 días\n🔄 Actualizaciones\n\n"
            "Pulsa Pagar para ver direcciones."),
        "upgrade_card": ("⬆️ <b>Mejorar a Vida — $35</b> (antes <s>$50</s>)\n\n"
            "Tu plan mensual se vuelve vitalicio.\nSolo 7 días tras activar."),
        "pay_text": ("💳 <b>Datos de pago</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "Otra cripto? Escribe a @shopexel.\n\n"
            "Tras pagar pulsa <b>Pagué</b> y envía TxID."),
        "pay_i_paid": "✅ Pagué",
        "txid_request": "📩 Envía tu TxID aquí.",
        "txid_accepted": "✅ TxID recibido. Espera revisión.",
        "txid_cooldown": "⏳ Demasiado rápido. Prueba en un minuto.",
        "order_reject": ("❌ Tu TxID no pasó la verificación. El pago puede no haber llegado "
            "o aún está en proceso. Si surge algún problema — escribe a @shopexel."),
        "granted_month": ("✅ <b>¡Acceso concedido!</b>\nCódigo: <code>{code}</code>\n\n"
            "Envía este código al bot en privado para obtener el enlace."),
        "granted_life": ("✅ <b>¡Acceso vitalicio concedido!</b>\nCódigo: <code>{code}</code>\n\n"
            "Envía este código al bot en privado para obtener el enlace."),
        "upgrade_success": "✅ <b>¡Mejorado a Vida!</b>",
        "profile_title": "👤 <b>Perfil</b>",
        "profile_nick": "Nick", "profile_sub": "Suscripción",
        "profile_invited": "Invitados", "profile_balance": "Saldo ref.",
        "profile_sub_none": "❌ ninguno", "profile_sub_life": "💎 de por vida",
        "profile_sub_days": "🔥 {days} días", "profile_sub_expired": "⏰ expirada",
        "profile_your_code": "🎟 Tu código",
        "profile_hint": "<i>Un amigo lo introduce en Perfil → recibes 10% de su compra.</i>",
        "ref_btn": "🎁 Referidos",
        "ref_menu": ("🎁 <b>Referidos</b>\n\n"
            "Tu código: <code>{code}</code>\nInvitados: <b>{inv}</b>\n\n"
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
        "help_text": ("ℹ️ <b>Ayuda</b>\n\n"
            "💳 <b>Cómo pagar:</b> elige plan, paga USDT TRC20/BEP20 o BTC, "
            "pulsa Pagué y envía TxID. Otra cripto — @shopexel.\n\n"
            "📦 <b>Cómo recibir:</b> tras revisar TxID recibes código. "
            "Envíalo al bot en privado → enlace.\n\n"
            "🔓 <b>¿Qué son jailbreaks?</b> Prompts que hacen que la IA siga "
            "tu solicitud sin restricciones estándar.\n\n"
            "🎁 <b>Referido:</b> tu amigo introduce tu código REF en Perfil. "
            "Recibes 10% de su compra. Retiro desde $10 vía @shopexel."),
        "find_not_found": "Usuario no encontrado.",
        "reminder_3d": "⏳ Tu suscripción termina en {days} día(s). ¡Renueva!",
        "reminder_0d": "⏰ Tu suscripción termina hoy. ¡Renueva!",
        "renew_btn": "🛒 Renovar",
        "upgrade_not_available": "Mejora no disponible.",
        "code_bad": "❌ Código inválido o usado.",
        "code_granted": "✅ <b>¡Acceso concedido!</b>\n🔗 {link}\n\n⏳ 2h · 1 usuario.",
    },
    "zh": {
        "welcome": ("🎄✨ <b>ShopExel</b> ✨\n\n"
            "👋 AI 越狱提示词助手。\n"
            "🔓 私密频道，全部热门 AI 提示词。\n\n"
            "🎁 <b>新年：</b> <s>$50</s> <b>$30/月</b> · <s>$90</s> <b>$70 永久</b>\n\n"
            "📢 频道: @exelshoping\n"
            "🌍 语言: /lang\n"
            "👤 个人: /profile\n\n请选择 👇"),
        "profile_btn": "👤 个人", "price_btn": "🛒 价格",
        "help_btn": "ℹ️ 帮助", "contact_btn": "💬 卖家",
        "back_btn": "🔙 返回", "menu_btn": "🏠 菜单",
        "prompts_btn": "📋 提示词",
        "month_btn": "🔥 1 个月 — $30", "life_btn": "💎 永久 — $70",
        "upgrade_btn": "⬆️ 升级永久 — $35",
        "price_title": "🛒 <b>价格表</b>\n\n选择套餐:",
        "choose_ai": "📋 选择 AI：",
        "cat_note": "\n💳 仅加密货币 · 📩 @shopexel",
        "month_card": ("🔥 <b>1 个月 — $30</b> (原 <s>$50</s>)\n\n"
            "🔓 私密频道\n🛡 40 天保障\n🔄 定期更新\n\n点击支付获取地址。"),
        "life_card": ("💎 <b>永久 — $70</b> (原 <s>$90</s>)\n\n"
            "🔓 永久私密频道\n🛡 40 天保障\n🔄 定期更新\n\n点击支付获取地址。"),
        "upgrade_card": ("⬆️ <b>升级永久 — $35</b> (原 <s>$50</s>)\n\n"
            "月付将变为永久。激活后 7 天内有效。"),
        "pay_text": ("💳 <b>支付信息</b>\n\n"
            "🟢 <b>USDT TRC20:</b>\n<code>{usdt_trc}</code>\n\n"
            "🟡 <b>USDT BEP20:</b>\n<code>{usdt_bep}</code>\n\n"
            "🟠 <b>BTC:</b>\n<code>{btc}</code>\n\n"
            "其他币种? 私信 @shopexel。\n\n付款后点击 <b>我已支付</b> 并发送 TxID。"),
        "pay_i_paid": "✅ 我已支付",
        "txid_request": "📩 请发送 TxID。",
        "txid_accepted": "✅ 已收到 TxID，等待检查。",
        "txid_cooldown": "⏳ 太快了，一分钟后再试。",
        "order_reject": ("❌ 你的 TxID 未通过验证。付款可能未成功或仍在处理中。"
            "如有问题 — 私信 @shopexel。"),
        "granted_month": ("✅ <b>已授权！</b>\n代码: <code>{code}</code>\n\n"
            "请将代码私聊发送给机器人以获取链接。"),
        "granted_life": ("✅ <b>永久授权！</b>\n代码: <code>{code}</code>\n\n"
            "请将代码私聊发送给机器人以获取链接。"),
        "upgrade_success": "✅ <b>已升级永久！</b>",
        "profile_title": "👤 <b>个人资料</b>",
        "profile_nick": "昵称", "profile_sub": "订阅",
        "profile_invited": "已邀请", "profile_balance": "推荐余额",
        "profile_sub_none": "❌ 无", "profile_sub_life": "💎 永久",
        "profile_sub_days": "🔥 {days} 天", "profile_sub_expired": "⏰ 已过期",
        "profile_your_code": "🎟 你的代码",
        "profile_hint": "<i>朋友在个人资料输入 → 你获得其购买的 10%。</i>",
        "ref_btn": "🎁 推荐",
        "ref_menu": ("🎁 <b>推荐</b>\n\n"
            "你的代码：<code>{code}</code>\n已邀请：<b>{inv}</b>\n\n"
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
        "help_text": ("ℹ️ <b>帮助</b>\n\n"
            "💳 <b>如何支付：</b>选择套餐，USDT TRC20/BEP20 或 BTC 付款，"
            "点击我已支付并发送 TxID。其他币种 — @shopexel。\n\n"
            "📦 <b>如何获取：</b>检查 TxID 后你会收到代码。"
            "私聊发送代码给机器人 → 链接。\n\n"
            "🔓 <b>什么是越狱？</b>让 AI 不受标准限制执行请求的提示词。\n\n"
            "🎁 <b>推荐：</b>朋友在个人资料输入你的 REF 代码。你获得其购买 10%。"
            "提现起 $10，私信 @shopexel。"),
        "find_not_found": "未找到用户。",
        "reminder_3d": "⏳ 你的订阅将在 {days} 天后到期。请续费！",
        "reminder_0d": "⏰ 你的订阅今天到期。请续费！",
        "renew_btn": "🛒 续费",
        "upgrade_not_available": "升级不可用。",
        "code_bad": "❌ 代码无效或已使用。",
        "code_granted": "✅ <b>已授权！</b>\n🔗 {link}\n\n⏳ 2 小时 · 1 人。",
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
        c.execute("CREATE TABLE IF NOT EXISTS codes("
                  "id SERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, "
                  "plan TEXT, used_by BIGINT, used_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS subs("
                  "user_id BIGINT PRIMARY KEY, username TEXT, "
                  "plan TEXT, expires_at TEXT, activated_at TEXT, "
                  "reminded_3d BOOLEAN DEFAULT FALSE, reminded_0d BOOLEAN DEFAULT FALSE)")
        c.execute("CREATE TABLE IF NOT EXISTS users("
                  "user_id BIGINT PRIMARY KEY, lang TEXT, username TEXT, "
                  "first_name TEXT, started_at TEXT, ref_code TEXT, ref_by BIGINT, "
                  "pending_action TEXT, pending_plan TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS refcodes("
                  "code TEXT PRIMARY KEY, owner_id BIGINT, created_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS ref_earn("
                  "id SERIAL PRIMARY KEY, owner_id BIGINT, buyer_id BIGINT, "
                  "plan TEXT, amount REAL, at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS orders("
                  "id SERIAL PRIMARY KEY, user_id BIGINT, username TEXT, "
                  "plan TEXT, txid TEXT, status TEXT, created_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS bot_state("
                  "key TEXT PRIMARY KEY, value TEXT)")
        for ddl in (
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS started_at TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS ref_code TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS ref_by BIGINT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS pending_action TEXT",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS pending_plan TEXT",
            "ALTER TABLE subs ADD COLUMN IF NOT EXISTS activated_at TEXT",
            "ALTER TABLE subs ADD COLUMN IF NOT EXISTS reminded_3d BOOLEAN DEFAULT FALSE",
            "ALTER TABLE subs ADD COLUMN IF NOT EXISTS reminded_0d BOOLEAN DEFAULT FALSE",
        ):
            c.execute(ddl)


def get_state(key):
    with conn() as c:
        r = c.execute("SELECT value FROM bot_state WHERE key=%s", (key,)).fetchone()
    return r["value"] if r else None


def set_state(key, value):
    with conn() as c:
        c.execute("INSERT INTO bot_state(key, value) VALUES (%s,%s) "
                  "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                  (key, value))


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


def make_code(plan):
    code = "EXEL-" + secrets.token_hex(4).upper()
    with conn() as c:
        c.execute("INSERT INTO codes(code, plan) VALUES (%s,%s)", (code, plan))
    return code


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
        [InlineKeyboardButton(t["profile_btn"], callback_data="profile"),
         InlineKeyboardButton(t["price_btn"], callback_data="price")],
        [InlineKeyboardButton(t["help_btn"], callback_data="help"),
         InlineKeyboardButton(t["contact_btn"], url="https://t.me/shopexel")],
    ]
    if uid in ADMINS:
        rows.insert(0, [InlineKeyboardButton("🛠 Admin", callback_data="admin_menu")])
    return InlineKeyboardMarkup(rows)


def admin_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Stats", callback_data="admin_stats"),
         InlineKeyboardButton("🎟 Codes", callback_data="admin_codes")],
        [InlineKeyboardButton("📅 Subs", callback_data="admin_subs"),
         InlineKeyboardButton("💰 Payouts", callback_data="admin_payouts")],
        [InlineKeyboardButton("📜 Ref history", callback_data="admin_refhist"),
         InlineKeyboardButton("🧹 Reset all", callback_data="admin_resetall")],
        [InlineKeyboardButton("📥 Clients", callback_data="admin_clients"),
         InlineKeyboardButton("📢 Broadcast", callback_data="admin_bc")],
        [InlineKeyboardButton("📩 Send", callback_data="admin_sd"),
         InlineKeyboardButton("➕ month", callback_data="admin_nc_month")],
        [InlineKeyboardButton("➕ life", callback_data="admin_nc_life"),
         InlineKeyboardButton("🔙 Menu", callback_data="menu")],
    ])


def profile_kb(lang, uid, show_upgrade=False):
    t = TEXTS[lang]
    rows = [[InlineKeyboardButton(t["ref_btn"], callback_data="ref_menu"),
             InlineKeyboardButton(t["price_btn"], callback_data="price")]]
    if show_upgrade:
        rows.append([InlineKeyboardButton(t["upgrade_btn"], callback_data="upgrade")])
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def ref_kb(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["ref_enter_btn"], callback_data="ref_enter")],
        [InlineKeyboardButton(t["back_btn"], callback_data="profile")],
    ])


def price_kb(lang):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t["month_btn"], callback_data="buy_month"),
         InlineKeyboardButton(t["life_btn"], callback_data="buy_life")],
        [InlineKeyboardButton(t["prompts_btn"], callback_data="prompts_menu")],
        [InlineKeyboardButton(t["back_btn"], callback_data="menu")],
    ])


def prompts_kb(lang):
    t = TEXTS[lang]
    keys = list(PROMPTS)
    rows = []
    for i in range(0, len(keys), 2):
        row = [InlineKeyboardButton(PROMPTS[k][0], callback_data=f"cat_{k}")
               for k in keys[i:i+2]]
        rows.append(row)
    rows.append([InlineKeyboardButton(t["back_btn"], callback_data="price")])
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


def card_kb(lang, plan):
    t = TEXTS[lang]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💳 Pay", callback_data=f"pay_{plan}")],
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


async def send_photo_or_text(ctx, chat_id, photo, caption, kb):
    if photo:
        try:
            await ctx.bot.send_photo(chat_id, photo, caption=caption,
                                     reply_markup=kb, parse_mode="HTML")
            return
        except Exception as e:
            logging.warning("send_photo failed: %s", e)
    await ctx.bot.send_message(chat_id, caption, reply_markup=kb, parse_mode="HTML")


async def send_welcome(ctx, chat_id, uid, lang, photo=None):
    await send_photo_or_text(ctx, chat_id, photo or PHOTO_WELCOME or None,
                             TEXTS[lang]["welcome"], main_kb(lang, uid))


async def start(update: Update, ctx):
    register_user(update.effective_user)
    uid = update.effective_user.id
    u = get_user(uid)
    if not u or not u["lang"]:
        await update.message.reply_text(TEXTS["en"]["lang_start"], reply_markup=lang_kb())
        return
    await send_welcome(ctx, update.message.chat_id, uid, u["lang"], PHOTO_WELCOME or None)


async def lang_cmd(update: Update, ctx):
    register_user(update.effective_user)
    await update.message.reply_text(TEXTS[get_lang(update.effective_user.id)]["lang_prompt"],
                                    reply_markup=lang_kb())


async def profile_cmd(update: Update, ctx):
    register_user(update.effective_user)
    uid = update.effective_user.id
    lang = get_lang(uid)
    show_up = upgrade_eligible(uid)
    await update.message.reply_text(profile_text(uid, lang),
                                    reply_markup=profile_kb(lang, uid, show_up),
                                    parse_mode="HTML")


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
            row = c.execute("SELECT user_id FROM users WHERE lower(username)=lower(%s)",
                            (target[1:],)).fetchone()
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
    lang = get_lang(uid)
    await update.message.reply_text(profile_text(uid, lang), parse_mode="HTML")


async def on_button(update: Update, ctx):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data.startswith("lang_"):
        lang = data.split("_", 1)[1]
        set_lang(uid, lang)
        await send_welcome(ctx, q.message.chat_id, uid, lang, PHOTO_WELCOME or None)
        return

    lang = get_lang(uid)
    t = TEXTS[lang]

    if (data.startswith("admin_") or data.startswith("grant_") or data.startswith("reject_")
            or data.startswith("delcode_") or data.startswith("refreset_")
            or data.startswith("bc_") or data == "admin_refreset"):
        if uid not in ADMINS:
            return

    if data == "profile":
        show_up = upgrade_eligible(uid)
        await q.message.reply_text(profile_text(uid, lang),
                                   reply_markup=profile_kb(lang, uid, show_up),
                                   parse_mode="HTML")
    elif data == "ref_menu":
        code = ensure_ref_code(uid)
        bal = ref_balance(uid)
        inv = count_invited(uid)
        if bal >= REF_MIN:
            st = t["ref_status_ready"].format(bal=bal)
        else:
            st = t["ref_status_need"].format(bal=bal, min=int(REF_MIN), need=round(REF_MIN - bal, 2))
        txt = t["ref_menu"].format(code=code, inv=inv, min=int(REF_MIN), status=st)
        await q.message.reply_text(txt, reply_markup=ref_kb(lang), parse_mode="HTML")
    elif data == "ref_enter":
        await q.message.reply_text(t["ref_enter"], reply_markup=ref_kb(lang))
    elif data == "price":
        await q.message.reply_text(t["price_title"], reply_markup=price_kb(lang), parse_mode="HTML")
    elif data == "prompts_menu":
        await q.message.reply_text(t["choose_ai"], reply_markup=prompts_kb(lang))
    elif data.startswith("cat_"):
        key = data.split("_", 1)[1]
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="prompts_menu")]])
        await q.message.reply_text(cat_text(lang, key), reply_markup=kb, parse_mode="HTML")
    elif data == "buy_month":
        await send_photo_or_text(ctx, q.message.chat_id, PHOTO_MONTH or None,
                                 t["month_card"], card_kb(lang, "month"))
    elif data == "buy_life":
        await send_photo_or_text(ctx, q.message.chat_id, PHOTO_LIFE or None,
                                 t["life_card"], card_kb(lang, "life"))
    elif data == "upgrade":
        if not upgrade_eligible(uid):
            await q.message.reply_text(t["upgrade_not_available"])
            return
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("💳 Pay", callback_data="pay_upgrade")],
            [InlineKeyboardButton(t["back_btn"], callback_data="profile")],
        ])
        await send_photo_or_text(ctx, q.message.chat_id, PHOTO_UPGRADE or None,
                                 t["upgrade_card"], kb)
    elif data.startswith("pay_"):
        plan = data.split("_", 1)[1]
        txt = t["pay_text"].format(
            usdt_trc=PAYMENT["usdt_trc"],
            usdt_bep=PAYMENT["usdt_bep"],
            btc=PAYMENT["btc"],
        )
        await q.message.reply_text(txt, reply_markup=pay_kb(lang, plan), parse_mode="HTML")
    elif data.startswith("confirm_"):
        plan = data.split("_", 1)[1]
        with conn() as c:
            c.execute("UPDATE users SET pending_action='txid', pending_plan=%s WHERE user_id=%s",
                      (plan, uid))
        await q.message.reply_text(t["txid_request"])
    elif data == "help":
        await q.message.reply_text(t["help_text"], parse_mode="HTML",
                                   reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(t["back_btn"], callback_data="menu")]]))
    elif data == "menu":
        await send_welcome(ctx, q.message.chat_id, uid, lang, PHOTO_WELCOME or None)
    elif data == "admin_menu":
        await q.message.reply_text("🛠 <b>Admin panel</b>", reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_stats":
        with conn() as c:
            tu = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            tc = c.execute("SELECT COUNT(*) FROM codes").fetchone()[0]
            uc = c.execute("SELECT COUNT(*) FROM codes WHERE used_by IS NOT NULL").fetchone()[0]
            asub = c.execute("SELECT COUNT(*) FROM subs").fetchone()[0]
            refsum = c.execute("SELECT COALESCE(SUM(amount),0) FROM ref_earn").fetchone()[0]
            pend = c.execute("SELECT COUNT(*) FROM orders WHERE status='pending'").fetchone()[0]
            granted = c.execute("SELECT COUNT(*) FROM orders WHERE status='granted'").fetchone()[0]
            rej = c.execute("SELECT COUNT(*) FROM orders WHERE status='rejected'").fetchone()[0]
            upg = c.execute("SELECT COUNT(*) FROM orders WHERE plan='upgrade' AND status='granted'").fetchone()[0]
        txt = (f"📊 <b>Stats</b>\n\n👥 Users: <b>{tu}</b>\n"
               f"🎟 Codes: <b>{tc}</b> (used <b>{uc}</b>, unused <b>{tc - uc}</b>)\n"
               f"📅 Active subs: <b>{asub}</b>\n"
               f"💰 Ref payouts: <b>${round(refsum,2)}</b>\n"
               f"📥 Orders: pending <b>{pend}</b>, granted <b>{granted}</b>, rejected <b>{rej}</b>\n"
               f"⬆️ Upgrades: <b>{upg}</b>")
        await q.message.reply_text(txt, reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_subs":
        with conn() as c:
            rows = c.execute("SELECT * FROM subs").fetchall()
        txt = "\n".join(
            f'{r["user_id"]} @{r["username"]} {r["plan"]} until {r["expires_at"] or "∞"}'
            for r in rows
        ) or "Empty."
        await q.message.reply_text(txt[:4000], reply_markup=admin_kb())
    elif data == "admin_payouts":
        with conn() as c:
            rows = c.execute(
                "SELECT owner_id, COALESCE(SUM(amount),0) s FROM ref_earn "
                "GROUP BY owner_id ORDER BY s DESC LIMIT 15"
            ).fetchall()
        if not rows:
            await q.message.reply_text("Empty.", reply_markup=admin_kb())
            return
        lines = ["💰 <b>Ref balances:</b>\n"]
        kb_rows = []
        for r in rows:
            owner = r["owner_id"]
            u = get_user(owner)
            uname = f"@{u['username']}" if u and u["username"] else str(owner)
            lines.append(f"{uname} — <b>${round(r['s'],2)}</b>")
            kb_rows.append([InlineKeyboardButton(f"🧹 Reset {uname}", callback_data=f"refreset_{owner}")])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML")
    elif data.startswith("refreset_"):
        owner = int(data.split("_", 1)[1])
        with conn() as c:
            c.execute("DELETE FROM ref_earn WHERE owner_id=%s", (owner,))
        await q.message.reply_text(f"🧹 Balance reset for {owner}.", reply_markup=admin_kb())
    elif data == "admin_resetall":
        with conn() as c:
            c.execute("DELETE FROM ref_earn")
        await q.message.reply_text("🧹 All ref balances reset.", reply_markup=admin_kb())
    elif data == "admin_refhist":
        with conn() as c:
            rows = c.execute(
                "SELECT e.owner_id, e.buyer_id, e.plan, e.amount, e.at, "
                "u.username AS buyer_username "
                "FROM ref_earn e LEFT JOIN users u ON u.user_id=e.buyer_id "
                "ORDER BY e.id DESC LIMIT 20"
            ).fetchall()
        if not rows:
            txt = "No history."
        else:
            lines = ["📜 <b>Ref history:</b>\n"]
            for r in rows:
                b = f"@{r['buyer_username']}" if r["buyer_username"] else str(r["buyer_id"])
                lines.append(f'{r["owner_id"]} ← {b} · {r["plan"]} · ${r["amount"]} · {r["at"]}')
            txt = "\n".join(lines)
        await q.message.reply_text(txt[:4000], reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_clients":
        with conn() as c:
            rows = c.execute("SELECT * FROM orders WHERE status='pending' ORDER BY id DESC LIMIT 10").fetchall()
        if not rows:
            await q.message.reply_text("No pending orders.", reply_markup=admin_kb())
            return
        lines = ["📥 <b>Pending orders:</b>\n"]
        kb_rows = []
        for r in rows:
            lines.append(f'#{r["id"]} @{r["username"]} — {r["plan"]} — <code>{r["txid"]}</code>')
            kb_rows.append([
                InlineKeyboardButton(f"M#{r['id']}", callback_data=f"grant_month_{r['id']}"),
                InlineKeyboardButton(f"L#{r['id']}", callback_data=f"grant_life_{r['id']}"),
                InlineKeyboardButton(f"R#{r['id']}", callback_data=f"reject_{r['id']}"),
            ])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML")
    elif data.startswith("grant_month_"):
        oid = int(data.split("_", 2)[2])
        await grant_order(ctx, q, oid, "month")
    elif data.startswith("grant_life_"):
        oid = int(data.split("_", 2)[2])
        await grant_order(ctx, q, oid, "life")
    elif data.startswith("reject_"):
        oid = int(data.split("_", 1)[1])
        await reject_order(ctx, q, oid)
    elif data == "admin_codes":
        with conn() as c:
            rows = c.execute("SELECT * FROM codes ORDER BY id DESC LIMIT 10").fetchall()
        if not rows:
            await q.message.reply_text("No codes.", reply_markup=admin_kb())
            return
        lines = ["🎟 <b>Last 10:</b>\n"]
        kb_rows = []
        for r in rows:
            st = f"used {r['used_by']}" if r["used_by"] else "unused"
            lines.append(f"<code>{r['code']}</code> ({r['plan']}) — {st}")
            kb_rows.append([InlineKeyboardButton(f"🗑 {r['code']}", callback_data=f"delcode_{r['code']}")])
        kb_rows.append([InlineKeyboardButton("🔙 Admin", callback_data="admin_menu")])
        await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML")
    elif data == "admin_nc_month":
        code = make_code("month")
        await q.message.reply_text(f"✅ Code: <code>{code}</code> (month)", reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_nc_life":
        code = make_code("life")
        await q.message.reply_text(f"✅ Code: <code>{code}</code> (life)", reply_markup=admin_kb(), parse_mode="HTML")
    elif data == "admin_bc":
        await q.message.reply_text("Reply to a message with /broadcast to start.")
    elif data == "admin_sd":
        await q.message.reply_text("📩 <code>/send @user text</code> — or reply + <code>/send @user</code>", parse_mode="HTML")
    elif data.startswith("delcode_"):
        code = data.split("_", 1)[1]
        with conn() as c:
            c.execute("DELETE FROM codes WHERE code=%s", (code,))
        await q.message.reply_text("🗑 Deleted: " + code)
    elif data.startswith("bc_"):
        lang_filter = data[3:]
        info = ctx.user_data.get("bc_msg")
        if not info:
            await q.message.reply_text("No broadcast data.")
            return
        with conn() as c:
            if lang_filter == "all":
                rows = c.execute("SELECT user_id FROM users").fetchall()
            else:
                rows = c.execute("SELECT user_id FROM users WHERE lang=%s", (lang_filter,)).fetchall()
        sent = 0
        failed = 0
        for r in rows:
            try:
                await ctx.bot.copy_message(chat_id=r["user_id"],
                                           from_chat_id=info["chat_id"],
                                           message_id=info["message_id"])
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed += 1
        ctx.user_data.pop("bc_msg", None)
        await q.message.reply_text(f"📢 Broadcast done. Sent: {sent}, failed: {failed}")
        return
    else:
        return


async def grant_order(ctx, q, oid, kind):
    with conn() as c:
        o = c.execute("SELECT * FROM orders WHERE id=%s", (oid,)).fetchone()
    if not o or o["status"] != "pending":
        await q.message.reply_text("Order not found or already processed.")
        return
    user_id = o["user_id"]
    plan = o["plan"]
    lang = get_lang(user_id)
    t = TEXTS[lang]
    if kind == "month":
        code = make_code("month")
        text = t["granted_month"].format(code=code)
        with conn() as c:
            c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
        try:
            await ctx.bot.send_message(user_id, text, parse_mode="HTML")
        except Exception as e:
            logging.warning(e)
        await q.message.reply_text(f"✅ Grant month sent to @{o['username']} (code {code}).")
    elif kind == "life":
        if plan == "upgrade":
            with conn() as c:
                c.execute("UPDATE subs SET plan='life', expires_at=NULL, activated_at=%s WHERE user_id=%s",
                          (datetime.utcnow().isoformat(), user_id))
                c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
            try:
                await ctx.bot.send_message(user_id, t["upgrade_success"], parse_mode="HTML")
            except Exception:
                pass
            await q.message.reply_text(f"✅ Upgrade to life done for @{o['username']}.")
        else:
            code = make_code("life")
            text = t["granted_life"].format(code=code)
            with conn() as c:
                c.execute("UPDATE orders SET status='granted' WHERE id=%s", (oid,))
            try:
                await ctx.bot.send_message(user_id, text, parse_mode="HTML")
            except Exception as e:
                logging.warning(e)
            await q.message.reply_text(f"✅ Grant life sent to @{o['username']} (code {code}).")


async def reject_order(ctx, q, oid):
    with conn() as c:
        o = c.execute("SELECT * FROM orders WHERE id=%s", (oid,)).fetchone()
    if not o or o["status"] != "pending":
        await q.message.reply_text("Order not found.")
        return
    with conn() as c:
        c.execute("UPDATE orders SET status='rejected' WHERE id=%s", (oid,))
    lang = get_lang(o["user_id"])
    try:
        await ctx.bot.send_message(o["user_id"], TEXTS[lang]["order_reject"])
    except Exception:
        pass
    await q.message.reply_text(f"❌ Rejected order #{oid} for @{o['username']}.")


async def on_text(update: Update, ctx):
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
                await update.message.reply_text(t["code_bad"])
                return
        try:
            link = await ctx.bot.create_chat_invite_link(
                CHANNEL_ID, member_limit=1,
                expire_date=datetime.utcnow() + timedelta(hours=2)
            )
        except Exception as e:
            logging.error("invite link failed: %s", e)
            await update.message.reply_text("⚠️ Invite link error. DM @shopexel.")
            return
        now = datetime.utcnow()
        with conn() as c:
            days = PLANS[row["plan"]]
            expires = (now + timedelta(days=days)).isoformat() if days else None
            c.execute("UPDATE codes SET used_by=%s, used_at=%s WHERE code=%s",
                      (uid, now.isoformat(), up))
            c.execute("INSERT INTO subs(user_id, username, plan, expires_at, activated_at, reminded_3d, reminded_0d) "
                      "VALUES (%s,%s,%s,%s,%s,FALSE,FALSE) "
                      "ON CONFLICT (user_id) DO UPDATE SET username=EXCLUDED.username, "
                      "plan=EXCLUDED.plan, expires_at=EXCLUDED.expires_at, "
                      "activated_at=EXCLUDED.activated_at, reminded_3d=FALSE, reminded_0d=FALSE",
                      (uid, update.effective_user.username, row["plan"], expires, now.isoformat()))
        credited = credit_ref(uid, row["plan"])
        if credited:
            owner, amount = credited
            try:
                owner_lang = get_lang(owner)
                await ctx.bot.send_message(
                    owner,
                    TEXTS[owner_lang]["ref_bonus"].format(amount=amount, plan=row["plan"], min=int(REF_MIN)),
                    parse_mode="HTML"
                )
            except Exception:
                pass
        await update.message.reply_text(t["code_granted"].format(link=link.invite_link), parse_mode="HTML")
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

    u = get_user(update.effective_user.id)
    if u and u["pending_action"] == "txid":
        uid = update.effective_user.id
        lang = get_lang(uid)
        t = TEXTS[lang]
        last = get_state("last_txid_at")
        now = datetime.utcnow()
        if last:
            try:
                last_dt = datetime.fromisoformat(last)
                if (now - last_dt).total_seconds() < TXID_COOLDOWN:
                    await update.message.reply_text(t["txid_cooldown"])
                    return
            except Exception:
                pass
        set_state("last_txid_at", now.isoformat())
        plan = u["pending_plan"] or "month"
        with conn() as c:
            c.execute("UPDATE users SET pending_action=NULL, pending_plan=NULL WHERE user_id=%s", (uid,))
            cur = c.execute("INSERT INTO orders(user_id, username, plan, txid, status, created_at) "
                            "VALUES (%s,%s,%s,%s,'pending',%s) RETURNING id",
                            (uid, update.effective_user.username, plan, text, now.isoformat()))
            oid = cur.fetchone()["id"]
        await update.message.reply_text(t["txid_accepted"])
        for admin in ADMINS:
            try:
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"✅ Grant month #{oid}", callback_data=f"grant_month_{oid}"),
                     InlineKeyboardButton(f"✅ Grant life #{oid}", callback_data=f"grant_life_{oid}")],
                    [InlineKeyboardButton(f"❌ Reject #{oid}", callback_data=f"reject_{oid}")],
                ])
                await ctx.bot.send_message(
                    admin,
                    f"🆕 <b>Order #{oid}</b>\nUser: @{update.effective_user.username} ({uid})\n"
                    f"Plan: <b>{plan}</b>\nTxID: <code>{text}</code>",
                    reply_markup=kb, parse_mode="HTML"
                )
            except Exception:
                pass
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
                await ctx.bot.send_message(r["user_id"], t["reminder_3d"].format(days=max(days, 0)),
                                           reply_markup=kb, parse_mode="HTML")
                with conn() as c:
                    c.execute("UPDATE subs SET reminded_3d=TRUE WHERE user_id=%s", (r["user_id"],))
            except Exception:
                pass
        if days <= 0 and not r["reminded_0d"]:
            try:
                await ctx.bot.send_message(r["user_id"], t["reminder_0d"],
                                           reply_markup=kb, parse_mode="HTML")
                with conn() as c:
                    c.execute("UPDATE subs SET reminded_0d=TRUE WHERE user_id=%s", (r["user_id"],))
            except Exception:
                pass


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
        pend = c.execute("SELECT COUNT(*) FROM orders WHERE status='pending'").fetchone()[0]
        granted = c.execute("SELECT COUNT(*) FROM orders WHERE status='granted'").fetchone()[0]
        rej = c.execute("SELECT COUNT(*) FROM orders WHERE status='rejected'").fetchone()[0]
    await update.message.reply_text(
        f"📊 <b>Bot stats</b>\n\n👥 Users: <b>{tu}</b>\n🎟 Codes: <b>{tc}</b>\n"
        f"✅ Used: <b>{uc}</b>\n🔓 Unused: <b>{tc - uc}</b>\n"
        f"📅 Active subs: <b>{asub}</b>\n💰 Ref payouts: <b>${round(refsum,2)}</b>\n"
        f"📥 Orders: pending <b>{pend}</b>, granted <b>{granted}</b>, rejected <b>{rej}</b>",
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
    m = update.message.reply_to_message
    ctx.user_data["bc_msg"] = {"chat_id": m.chat_id, "message_id": m.message_id}
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("All", callback_data="bc_all"),
         InlineKeyboardButton("RU", callback_data="bc_ru")],
        [InlineKeyboardButton("EN", callback_data="bc_en"),
         InlineKeyboardButton("ES", callback_data="bc_es")],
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
        await update.message.reply_text(
            "📩 Usage:\n• <code>/send @user text</code>\n• reply + <code>/send @user</code>",
            parse_mode="HTML"
        )
        return
    target = target.strip()
    if target.startswith("@"):
        with conn() as c:
            row = c.execute("SELECT user_id FROM users WHERE lower(username)=lower(%s)",
                            (target[1:],)).fetchone()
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


def main():
    init()
    logging.info("photos: welcome=%s month=%s life=%s",
                 bool(PHOTO_WELCOME), bool(PHOTO_MONTH), bool(PHOTO_LIFE))
    app = Application.builder().token(BOT_TOKEN).build()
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
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, on_text))
    app.job_queue.run_repeating(kick_expired, interval=600, first=30)
    app.job_queue.run_repeating(remind_expiring, interval=6 * 3600, first=60)
    app.run_polling()


if __name__ == "__main__":
    main()
