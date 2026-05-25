import logging
import random
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes
)
import anthropic

# Logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Clients
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# ─────────────────────────────────────────
# Foydalanuvchi holati (xotira)
# ─────────────────────────────────────────
user_states = {}   # {user_id: {"mode": ..., "data": ...}}

def get_state(user_id):
    if user_id not in user_states:
        user_states[user_id] = {"mode": None, "data": {}}
    return user_states[user_id]

# ─────────────────────────────────────────
# Claude yordamchi funksiyasi
# ─────────────────────────────────────────
def ask_claude(prompt: str, system: str = "") -> str:
    kwargs = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system
    response = claude.messages.create(**kwargs)
    return response.content[0].text.strip()

# ─────────────────────────────────────────
# /start
# ─────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📝 Test ishlash", callback_data="menu_test")],
        [InlineKeyboardButton("🔤 So'z tarjimasi", callback_data="menu_translate")],
        [InlineKeyboardButton("📅 Kunlik yangi so'z", callback_data="menu_daily")],
        [InlineKeyboardButton("✍️ Essay tekshirish", callback_data="menu_essay")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "👋 *Ingliz tili o'rganish botiga xush kelibsiz!*\n\n"
        "Quyidagi bo'limlardan birini tanlang:",
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

# ─────────────────────────────────────────
# /help
# ─────────────────────────────────────────
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "📚 *Buyruqlar:*\n\n"
        "/start — Bosh menyu\n"
        "/test — Yangi test boshlash\n"
        "/translate [so'z] — So'z tarjimasi\n"
        "/daily — Kunlik yangi so'z\n"
        "/essay — Essay tekshirish\n"
        "/help — Yordam\n"
    )
    await update.message.reply_text(text, parse_mode="Markdown")

# ─────────────────────────────────────────
# TEST — yangi savol generatsiya
# ─────────────────────────────────────────
TOPICS = ["grammar", "vocabulary", "tenses", "prepositions", "phrasal verbs"]

async def generate_test_question(topic: str) -> dict:
    prompt = f"""
Ingliz tili bo'yicha {topic} mavzusida 1 ta test savoli yarat.
Faqat JSON formatda qaytargil, boshqa matn yo'q:
{{
  "question": "savol matni",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
  "answer": "A",
  "explanation": "o'zbekcha tushuntirish"
}}
"""
    import json, re
    raw = ask_claude(prompt)
    # JSON ni ajratib olish
    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if match:
        return json.loads(match.group())
    return None

async def send_test_question(update_or_query, context, topic=None):
    """Test savolini yuborish (Message yoki CallbackQuery uchun)"""
    if topic is None:
        topic = random.choice(TOPICS)

    # Foydalanuvchi ID
    if hasattr(update_or_query, 'message'):
        user_id = update_or_query.message.chat_id
        send = update_or_query.message.reply_text
    else:
        user_id = update_or_query.message.chat_id
        send = update_or_query.message.reply_text

    await send("⏳ Savol tayyorlanmoqda...")

    q = await generate_test_question(topic)
    if not q:
        await send("❌ Savol yaratishda xatolik. Qayta urinib ko'ring.")
        return

    # Holatni saqlash
    state = get_state(user_id)
    state["mode"] = "test"
    state["data"] = {"question": q, "topic": topic}

    opts = q["options"]
    keyboard = [
        [InlineKeyboardButton(f"A) {opts['A']}", callback_data="ans_A"),
         InlineKeyboardButton(f"B) {opts['B']}", callback_data="ans_B")],
        [InlineKeyboardButton(f"C) {opts['C']}", callback_data="ans_C"),
         InlineKeyboardButton(f"D) {opts['D']}", callback_data="ans_D")],
        [InlineKeyboardButton("🔄 Boshqa savol", callback_data="menu_test")],
    ]
    text = f"📝 *Mavzu: {topic.upper()}*\n\n{q['question']}"
    await send(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

async def test_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    topic = context.args[0] if context.args else random.choice(TOPICS)
    await send_test_question(update, context, topic)

# ─────────────────────────────────────────
# TARJIMA
# ─────────────────────────────────────────
async def translate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        state = get_state(update.message.chat_id)
        state["mode"] = "translate_wait"
        await update.message.reply_text(
            "🔤 Tarjima qilmoqchi bo'lgan so'z yoki jumlani yuboring:"
        )
        return
    word = " ".join(context.args)
    await do_translate(update.message, word)

async def do_translate(message, word: str):
    prompt = f"""
"{word}" so'zi/jumlasini inglizcha-o'zbekcha tarjima qil.
Quyidagi formatda yoz:
📖 So'z: {word}
🇺🇿 Tarjima: [o'zbekcha]
🔊 Talaffuz: [transkripsiya]
📝 Misol: [inglizcha misol jumla]
🇺🇿 Misol tarjimasi: [misolning o'zbekchasi]
"""
    result = ask_claude(prompt)
    await message.reply_text(result)

# ─────────────────────────────────────────
# KUNLIK SO'Z
# ─────────────────────────────────────────
async def daily_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_daily_word(update.message)

async def send_daily_word(message):
    prompt = """
Ingliz tilida o'rganish uchun foydali 1 ta yangi so'z tanlang (B1-B2 daraja).
Quyidagi formatda yoz:
🌟 Bugungi so'z: [so'z]
📚 So'z turkumi: [noun/verb/adjective...]
🇺🇿 Ma'nosi: [o'zbekcha]
🔊 Talaffuz: [IPA yoki transkripsiya]
✏️ Misol 1: [inglizcha jumla]
✏️ Misol 2: [inglizcha jumla]
💡 Eslab qolish uchun: [qiziqarli trick yoki assotsiatsiya]
"""
    result = ask_claude(prompt)
    keyboard = [[InlineKeyboardButton("🔄 Yana bir so'z", callback_data="menu_daily")]]
    await message.reply_text(result, reply_markup=InlineKeyboardMarkup(keyboard))

# ─────────────────────────────────────────
# ESSAY TEKSHIRISH
# ─────────────────────────────────────────
async def essay_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = get_state(update.message.chat_id)
    state["mode"] = "essay_wait"
    await update.message.reply_text(
        "✍️ *Essay tekshirish*\n\n"
        "Inglizcha yozgan matningizni yuboring, men:\n"
        "• Grammatik xatolarni ko'rsataman\n"
        "• Yaxshilangan variantini taklif qilaman\n"
        "• Baho beraman (1-10)\n",
        parse_mode="Markdown"
    )

async def check_essay(message, essay_text: str):
    prompt = f"""
Quyidagi inglizcha matnni tekshir:

{essay_text}

Quyidagi formatda javob ber:
📊 BAHO: [1-10]

❌ XATOLAR:
[Har bir xatoni ko'rsat va tushuntir]

✅ TO'G'RILANGAN MATN:
[Yaxshilangan to'liq matn]

💡 MASLAHATLAR:
[Yaxshilash bo'yicha 2-3 maslahat]
"""
    result = ask_claude(prompt, system="Siz ingliz tili o'qituvchisisiz. Foydalanuvchiga o'zbek tilida javob bering.")
    await message.reply_text(result)

# ─────────────────────────────────────────
# CALLBACK HANDLER (tugma bosilganda)
# ─────────────────────────────────────────
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.message.chat_id
    data = query.data

    # Menyu
    if data == "menu_test":
        topic = random.choice(TOPICS)
        state = get_state(user_id)
        state["mode"] = "test"
        await query.message.reply_text("⏳ Savol tayyorlanmoqda...")
        q = await generate_test_question(topic)
        if not q:
            await query.message.reply_text("❌ Xatolik. Qayta urinib ko'ring.")
            return
        state["data"] = {"question": q, "topic": topic}
        opts = q["options"]
        keyboard = [
            [InlineKeyboardButton(f"A) {opts['A']}", callback_data="ans_A"),
             InlineKeyboardButton(f"B) {opts['B']}", callback_data="ans_B")],
            [InlineKeyboardButton(f"C) {opts['C']}", callback_data="ans_C"),
             InlineKeyboardButton(f"D) {opts['D']}", callback_data="ans_D")],
            [InlineKeyboardButton("🔄 Boshqa savol", callback_data="menu_test")],
        ]
        await query.message.reply_text(
            f"📝 *Mavzu: {topic.upper()}*\n\n{q['question']}",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == "menu_translate":
        state = get_state(user_id)
        state["mode"] = "translate_wait"
        await query.message.reply_text("🔤 Tarjima qilmoqchi bo'lgan so'z yoki jumlani yuboring:")

    elif data == "menu_daily":
        await send_daily_word(query.message)

    elif data == "menu_essay":
        state = get_state(user_id)
        state["mode"] = "essay_wait"
        await query.message.reply_text(
            "✍️ *Essay tekshirish*\n\nInglizchamatnni yuboring:",
            parse_mode="Markdown"
        )

    # Test javobi
    elif data.startswith("ans_"):
        chosen = data.split("_")[1]  # A, B, C, D
        state = get_state(user_id)
        if state["mode"] != "test" or "question" not in state["data"]:
            await query.message.reply_text("❓ Avval /test buyrug'ini yuboring.")
            return
        q = state["data"]["question"]
        correct = q["answer"]
        if chosen == correct:
            result_text = f"✅ *To'g'ri!* Javob: {correct}\n\n💡 {q['explanation']}"
        else:
            result_text = (
                f"❌ *Noto'g'ri.* Siz: {chosen}, To'g'ri: {correct}\n\n"
                f"💡 {q['explanation']}"
            )
        keyboard = [[InlineKeyboardButton("▶️ Keyingi savol", callback_data="menu_test")]]
        await query.message.reply_text(
            result_text, parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        state["mode"] = None

# ─────────────────────────────────────────
# ODDIY XABAR HANDLER
# ─────────────────────────────────────────
async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.chat_id
    text = update.message.text
    state = get_state(user_id)
    mode = state.get("mode")

    if mode == "translate_wait":
        state["mode"] = None
        await do_translate(update.message, text)

    elif mode == "essay_wait":
        state["mode"] = None
        await update.message.reply_text("⏳ Matn tekshirilmoqda...")
        await check_essay(update.message, text)

    else:
        # Oddiy suhbat — Claude bilan
        reply = ask_claude(
            text,
            system="Siz ingliz tili o'qituvchisisiz. Qisqa va foydali javob bering. O'zbek tilida gaplashing."
        )
        await update.message.reply_text(reply)

# ─────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("test", test_command))
    app.add_handler(CommandHandler("translate", translate_command))
    app.add_handler(CommandHandler("daily", daily_command))
    app.add_handler(CommandHandler("essay", essay_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))

    logger.info("Bot ishga tushdi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
