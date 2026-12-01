import os
import json
import time
import html
import threading
import urllib.request
from datetime import date, datetime, timedelta
from flask import Flask
import telebot

BOT_TOKEN = os.environ.get("BOT_TOKEN")             # @translatemoviesken_bot Token
ADMIN_ID = os.environ.get("ADMIN_ID")               # သင့် Telegram User ID
LOG_CHANNEL_ID = os.environ.get("LOG_CHANNEL_ID")   # ဝင်ငွေမှတ်တမ်းသိမ်းမယ့် Private Channel ID (-100...)

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

db_message_id = None
records = []  # [{"customer": "...", "item": "...", "date": "2026-12-01", "money": 2000, "money_text": "2,000 Ks", "bot": "..."}]

# ----------------------------------------------------
# ၁။ Web Server & Auto-Ping
# ----------------------------------------------------
@app.route('/')
def home():
    return "TranslateMoviesKen Report Bot running 24/7!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

def keep_alive_ping():
    while True:
        time.sleep(300)
        url = os.environ.get("RENDER_EXTERNAL_URL")
        if url:
            try:
                urllib.request.urlopen(url, timeout=10)
            except Exception as e:
                print(f"Ping error: {e}")

# ----------------------------------------------------
# ၂။ Income Database Load / Save
# ----------------------------------------------------
def load_records():
    global records, db_message_id
    if not LOG_CHANNEL_ID:
        return
    try:
        chat = bot.get_chat(LOG_CHANNEL_ID)
        if chat.pinned_message and chat.pinned_message.text:
            db_message_id = chat.pinned_message.message_id
            data = json.loads(chat.pinned_message.text)
            if isinstance(data, list):
                records = data
    except Exception as e:
        print(f"Report DB load error: {e}")

def save_records():
    global db_message_id
    if not LOG_CHANNEL_ID:
        return False
    json_text = json.dumps(records, ensure_ascii=False)
    try:
        if db_message_id:
            bot.edit_message_text(json_text, chat_id=LOG_CHANNEL_ID, message_id=db_message_id)
        else:
            msg = bot.send_message(LOG_CHANNEL_ID, json_text)
            bot.pin_chat_message(LOG_CHANNEL_ID, msg.message_id, disable_notification=True)
            db_message_id = msg.message_id
        return True
    except Exception as e:
        print(f"Report DB save error: {e}")
        return False

# ----------------------------------------------------
# ၃။ Report Formatting (No, Customer Name, Date, Money + Total + Counts)
# ----------------------------------------------------
def filter_by_days(days):
    cutoff = date.today() - timedelta(days=days - 1)
    result = []
    for r in records:
        try:
            d = datetime.strptime(r.get("date", ""), "%Y-%m-%d").date()
            if d >= cutoff:
                result.append(r)
        except Exception:
            pass
    return result

def build_report_text(title, items):
    if not items:
        return f"📊 <b>{html.escape(title)}</b>\n\nမှတ်တမ်း မရှိသေးပါ။"

    total_money = sum(int(r.get("money", 0)) for r in items)

    # ဇယားပုံစံ (No | Customer Name | Date | Money)
    table_rows = ["No | Customer Name | Date | Money", "----------------------------------------"]
    for idx, r in enumerate(items, 1):
        cname = str(r.get("customer", "Customer")).replace("|", "/")[:18]
        rdate = str(r.get("date", ""))
        m_val = int(r.get("money", 0))
        table_rows.append(f"{idx} | {cname} | {rdate} | {m_val:,} Ks")
    table_rows.append("----------------------------------------")
    table_rows.append(f"TOTAL : {total_money:,} Ks")
    table_block = "<pre>" + html.escape("\n".join(table_rows)) + "</pre>"

    # ဘယ်ကား / ဘယ် Package / ဘယ် Upgrade က ဘယ်နှစ်ယောက် ဝင်ထားလဲ (အမှတ်စဉ်နဲ့)
    item_counts = {}
    for r in items:
        it = str(r.get("item", "VIP")).strip() or "VIP"
        item_counts[it] = item_counts.get(it, 0) + 1

    item_lines = [f"{i}. <b>{html.escape(k)}</b> — <b>{v} ယောက်</b>" for i, (k, v) in enumerate(item_counts.items(), 1)]
    item_block = "\n".join(item_lines)

    # စုစုပေါင်း ဝင်ရောက်သူ အရေအတွက် (အမှတ်စဉ်နဲ့)
    member_lines = [f"{i}. {html.escape(str(r.get('customer', 'Customer')))} ({html.escape(str(r.get('item', '')))})" for i, r in enumerate(items, 1)]
    member_block = "\n".join(member_lines)

    return (
        f"📊 <b>{html.escape(title)}</b>\n\n"
        f"💰 <b>ဝင်ငွေစာရင်း ဇယား</b>\n"
        f"{table_block}\n\n"
        f"🎬 <b>အမျိုးအစား / ဇာတ်ကားအလိုက် ဝင်ရောက်သူများ</b>\n"
        f"{item_block}\n\n"
        f"👥 <b>စုစုပေါင်း ဝင်ရောက်သူ ({len(items)} ယောက်)</b>\n"
        f"{member_block}"
    )

# ----------------------------------------------------
# ၄။ Commands
# ----------------------------------------------------
@bot.message_handler(commands=['start', 'admin', 'help'])
def help_cmd(message):
    global ADMIN_ID
    if not ADMIN_ID:
        ADMIN_ID = str(message.chat.id)
    if str(message.chat.id) != str(ADMIN_ID):
        return
    bot.reply_to(
        message,
        "📊 <b>TranslateMoviesKen Income Report Bot</b>\n\n"
        "• /day1 — ၁ ရက်စာ (ယနေ့) ဝင်ငွေဇယား\n"
        "• /day7 — ၇ ရက်စာ ဝင်ငွေဇယား\n"
        "• /day15 — ၁၅ ရက်စာ ဝင်ငွေဇယား\n"
        "• /month — လကုန် / ၃၀ ရက်စာ ဝင်ငွေဇယား\n"
        "• /addrec Customer | 100 တိုး | 2000 — ဝင်ငွေကိုယ်တိုင်ထည့်ရန်",
        parse_mode="HTML"
    )

@bot.message_handler(commands=['day1'])
def cmd_day1(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    load_records()
    items = filter_by_days(1)
    bot.reply_to(message, build_report_text(f"၁ ရက်စာ ဝင်ငွေစာရင်း ({date.today()})", items), parse_mode="HTML")

@bot.message_handler(commands=['day7'])
def cmd_day7(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    load_records()
    items = filter_by_days(7)
    bot.reply_to(message, build_report_text("၇ ရက်စာ ဝင်ငွေစာရင်း", items), parse_mode="HTML")

@bot.message_handler(commands=['day15'])
def cmd_day15(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    load_records()
    items = filter_by_days(15)
    bot.reply_to(message, build_report_text("၁၅ ရက်စာ ဝင်ငွေစာရင်း", items), parse_mode="HTML")

@bot.message_handler(commands=['month'])
def cmd_month(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    load_records()
    items = filter_by_days(30)
    bot.reply_to(message, build_report_text("လကုန် (၃၀ ရက်စာ) ဝင်ငွေစာရင်း", items), parse_mode="HTML")

@bot.message_handler(commands=['addrec'])
def cmd_addrec(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = [x.strip() for x in message.text[7:].strip().split("|")]
    if len(parts) < 3:
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/addrec Customer Name | 100 တိုး | 2000</code>", parse_mode="HTML")
        return
    money_num = int("".join(ch for ch in parts[2] if ch.isdigit()) or "0")
    load_records()
    records.append({
        "customer": parts[0],
        "item": parts[1],
        "date": str(date.today()),
        "money": money_num,
        "money_text": f"{money_num:,} Ks"
    })
    save_records()
    bot.reply_to(message, "✅ ဝင်ငွေမှတ်တမ်း ထည့်ပြီးပါပြီ။")

# ----------------------------------------------------
# ၅။ Bot ၂ ခုဆီမှ JSON Income Data လက်ခံခြင်း
# ----------------------------------------------------
@bot.message_handler(func=lambda message: True)
def handle_incoming_json(message):
    text = (message.text or "").strip()
    if text.startswith("{") and '"INCOME_RECORD"' in text:
        try:
            payload = json.loads(text)
            if payload.get("type") == "INCOME_RECORD":
                load_records()
                records.append({
                    "bot": payload.get("bot", ""),
                    "customer": payload.get("customer", "Customer"),
                    "item": payload.get("item", "VIP"),
                    "date": payload.get("date", str(date.today())),
                    "money": int(payload.get("money", 0)),
                    "money_text": payload.get("money_text", "0 Ks")
                })
                save_records()
                if ADMIN_ID:
                    bot.send_message(
                        ADMIN_ID,
                        f"💵 <b>ဝင်ငွေမှတ်တမ်း အသစ်ဝင်လာသည်</b>\n👤 {html.escape(str(payload.get('customer')))} | 🎬 {html.escape(str(payload.get('item')))} | 💰 <b>{int(payload.get('money', 0)):,} Ks</b>",
                        parse_mode="HTML"
                    )
        except Exception as e:
            print(f"JSON parse error: {e}")

def start_polling():
    load_records()
    while True:
        try:
            bot.remove_webhook()
            time.sleep(2)
            bot.polling(non_stop=True, interval=1, timeout=20)
        except Exception as e:
            print(f"Report polling error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    threading.Thread(target=keep_alive_ping, daemon=True).start()
    start_polling()
