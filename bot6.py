import os
import io
import json
import time
import html
import calendar
import threading
from datetime import date, datetime, timezone, timedelta
import requests
from flask import Flask, request, jsonify
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.environ.get("BOT_TOKEN")             # @translatemoviesken_bot Token
ADMIN_ID = os.environ.get("ADMIN_ID")               # သင့် Telegram User ID
LOG_CHANNEL_ID = os.environ.get("LOG_CHANNEL_ID")   # မှတ်တမ်းသိမ်းမည့် Private Channel ID (-100...)

MM_TZ = timezone(timedelta(hours=6, minutes=30))

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

db_message_id = None
db_lock = threading.Lock()
store = {
    "incomes": [],   # [{"bot", "customer", "item", "pay_type", "txn_no", "date", "time", "money"}]
    "accepts": []    # [{"bot", "channel_id", "channel", "user_id", "customer", "date", "time"}]
}

def now_mm():
    return datetime.now(MM_TZ)

def today_mm():
    return now_mm().date()

# ----------------------------------------------------
# ၁။ Database Load / Save (JSON Document ဖြင့် သိမ်း၍ Limit မပြည့်တော့ပါ)
# ----------------------------------------------------
def load_store():
    global store, db_message_id
    if not LOG_CHANNEL_ID:
        return
    with db_lock:
        try:
            chat = bot.get_chat(LOG_CHANNEL_ID)
            pm = chat.pinned_message
            if not pm:
                return
            db_message_id = pm.message_id
            raw_json = None
            if pm.document:
                finfo = bot.get_file(pm.document.file_id)
                raw_json = bot.download_file(finfo.file_path).decode("utf-8")
            elif pm.text:
                raw_json = pm.text
            if raw_json:
                loaded = json.loads(raw_json)
                if isinstance(loaded, dict):
                    store["incomes"] = loaded.get("incomes", [])
                    store["accepts"] = loaded.get("accepts", [])
                elif isinstance(loaded, list):
                    # အရင် Version List ဟောင်းရှိခဲ့ရင် Auto ပြောင်းယူမည်
                    store["incomes"] = loaded
                    store["accepts"] = []
        except Exception as e:
            print(f"Report DB load error: {e}")

def save_store():
    global db_message_id
    if not LOG_CHANNEL_ID:
        return False
    with db_lock:
        json_bytes = json.dumps(store, ensure_ascii=False, indent=2).encode("utf-8")
        bio = io.BytesIO(json_bytes)
        bio.name = "report_db.json"
        old_id = db_message_id
        try:
            msg = bot.send_document(
                LOG_CHANNEL_ID,
                bio,
                caption=f"📊 Report DB ({now_mm().strftime('%Y-%m-%d %H:%M')}) | Incomes: {len(store['incomes'])} | Accepts: {len(store['accepts'])}"
            )
            bot.pin_chat_message(LOG_CHANNEL_ID, msg.message_id, disable_notification=True)
            db_message_id = msg.message_id
            if old_id and old_id != msg.message_id:
                try:
                    bot.delete_message(LOG_CHANNEL_ID, old_id)
                except Exception:
                    pass
            return True
        except Exception as e:
            print(f"Report DB save error: {e}")
            return False

# ----------------------------------------------------
# ၂။ Flask Web Server & Incoming HTTP APIs (Bot ၂ ခုဆီမှ လက်ခံရန်)
# ----------------------------------------------------
@app.route('/')
def home():
    return "TranslateMoviesKen Report Bot running 24/7!"

@app.route('/api/add_income', methods=['POST'])
def api_add_income():
    data = request.get_json(silent=True) or {}
    if ADMIN_ID and str(data.get("admin_id", "")) != str(ADMIN_ID):
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    rec = {
        "bot": str(data.get("bot") or ""),
        "customer": str(data.get("customer") or "Customer"),
        "item": str(data.get("item") or "VIP"),
        "pay_type": str(data.get("pay_type") or "KPay"),
        "txn_no": str(data.get("txn_no") or ""),
        "date": str(data.get("date") or today_mm().strftime("%Y-%m-%d")),
        "time": str(data.get("time") or now_mm().strftime("%H:%M")),
        "money": int(data.get("money") or 0)
    }
    load_store()
    store["incomes"].append(rec)
    save_store()

    if ADMIN_ID:
        try:
            bot.send_message(
                ADMIN_ID,
                f"💵 <b>ဝင်ငွေစာရင်း အသစ်ဝင်လာသည်</b> ({html.escape(rec['bot'])})\n"
                f"👤 {html.escape(rec['customer'])}\n"
                f"🎬 {html.escape(rec['item'])}\n"
                f"💳 {html.escape(rec['pay_type'])} | 💰 <b>{rec['money']:,} Ks</b>\n"
                f"🕒 {rec['date']} {rec['time']}",
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"Admin notify income error: {e}")
    return jsonify({"ok": True})

@app.route('/api/add_accept', methods=['POST'])
def api_add_accept():
    data = request.get_json(silent=True) or {}
    if ADMIN_ID and str(data.get("admin_id", "")) != str(ADMIN_ID):
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    rec = {
        "bot": str(data.get("bot") or ""),
        "channel_id": str(data.get("channel_id") or ""),
        "channel": str(data.get("channel") or "VIP Channel"),
        "user_id": str(data.get("user_id") or ""),
        "customer": str(data.get("customer") or "Customer"),
        "date": str(data.get("date") or today_mm().strftime("%Y-%m-%d")),
        "time": str(data.get("time") or now_mm().strftime("%H:%M"))
    }
    load_store()
    # တစ်ရက်တည်း Channel တစ်ခုတည်းမှာ တစ်ယောက်တည်း ၂ ခါ မမှတ်မိအောင် စစ်ခြင်း
    for existing in store["accepts"]:
        if (existing.get("date") == rec["date"]
                and existing.get("channel_id") == rec["channel_id"]
                and existing.get("user_id") == rec["user_id"]
                and rec["user_id"]):
            return jsonify({"ok": True, "duplicate": True})

    store["accepts"].append(rec)
    save_store()

    if ADMIN_ID:
        try:
            bot.send_message(
                ADMIN_ID,
                f"🚪 <b>Channel Accept မှတ်တမ်းအသစ်</b>\n"
                f"📢 Channel: <b>{html.escape(rec['channel'])}</b>\n"
                f"👤 Customer: {html.escape(rec['customer'])}\n"
                f"🕒 {rec['date']} {rec['time']}",
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"Admin notify accept error: {e}")
    return jsonify({"ok": True})

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

def keep_alive_ping():
    while True:
        time.sleep(300)
        url = os.environ.get("RENDER_EXTERNAL_URL")
        if url:
            try:
                requests.get(url, timeout=10)
            except Exception as e:
                print(f"Ping error: {e}")

# ----------------------------------------------------
# ၃။ Filter & Report Builders (Income & Accept ၂ ခုခွဲ)
# ----------------------------------------------------
def parse_rec_date(r):
    try:
        return datetime.strptime(r.get("date", ""), "%Y-%m-%d").date()
    except Exception:
        return None

def filter_records(items, mode, param=None):
    today = today_mm()
    result = []
    for r in items:
        d = parse_rec_date(r)
        if not d:
            continue
        if mode == "day" and d == today:
            result.append(r)
        elif mode == "week" and (today - timedelta(days=6)) <= d <= today:
            result.append(r)
        elif mode == "half1" and d.year == today.year and d.month == today.month and 1 <= d.day <= 15:
            result.append(r)
        elif mode == "half2" and d.year == today.year and d.month == today.month and d.day >= 16:
            result.append(r)
        elif mode == "month" and d.year == today.year and d.month == today.month:
            result.append(r)
        elif mode == "ym" and param and r.get("date", "").startswith(param):
            result.append(r)
        elif mode == "exact" and param and r.get("date", "") == param:
            result.append(r)
    return result

def build_income_report(title, items):
    if not items:
        return f"💰 <b>{html.escape(title)}</b>\n\nမှတ်တမ်း မရှိသေးပါ။"

    total_money = sum(int(r.get("money", 0)) for r in items)
    rows = ["No | Customer | Date | Pay | Money", "------------------------------------------"]
    for idx, r in enumerate(items, 1):
        cname = str(r.get("customer", "Customer")).replace("|", "/")[:14]
        rdate = str(r.get("date", ""))[5:]  # MM-DD
        pay = str(r.get("pay_type", "KPay"))[:6]
        mval = int(r.get("money", 0))
        rows.append(f"{idx} | {cname} | {rdate} | {pay} | {mval:,}")
    rows.append("------------------------------------------")
    rows.append(f"TOTAL : {total_money:,} Ks ({len(items)} ဦး)")
    table_block = "<pre>" + html.escape("\n".join(rows)) + "</pre>"

    item_counts = {}
    pay_totals = {}
    for r in items:
        it = str(r.get("item", "VIP")).strip() or "VIP"
        item_counts[it] = item_counts.get(it, 0) + 1
        pt = str(r.get("pay_type", "KPay")).strip() or "KPay"
        pay_totals[pt] = pay_totals.get(pt, 0) + int(r.get("money", 0))

    item_lines = [f"{i}. <b>{html.escape(k)}</b> — <b>{v} ယောက်</b>" for i, (k, v) in enumerate(item_counts.items(), 1)]
    pay_lines = [f"• <b>{html.escape(k)}:</b> {v:,} Ks" for k, v in pay_totals.items()]

    return (
        f"💰 <b>{html.escape(title)}</b>\n\n"
        f"{table_block}\n\n"
        f"💳 <b>Pay အလိုက် စုစုပေါင်း</b>\n" + "\n".join(pay_lines) + "\n\n"
        f"🎬 <b>အမျိုးအစား / ဇာတ်ကားအလိုက် ဝင်ရောက်သူများ</b>\n" + "\n".join(item_lines)
    )

def build_accept_report(title, items):
    if not items:
        return f"🚪 <b>{html.escape(title)}</b>\n\nAccept မှတ်တမ်း မရှိသေးပါ။"

    ch_counts = {}
    for r in items:
        ch = str(r.get("channel", "VIP Channel")).strip() or "VIP Channel"
        ch_counts[ch] = ch_counts.get(ch, 0) + 1

    sorted_ch = sorted(ch_counts.items(), key=lambda x: x[1], reverse=True)
    ch_lines = [f"{i}. <b>{html.escape(ch)}</b> — <b>{cnt} ယောက်</b>" for i, (ch, cnt) in enumerate(sorted_ch, 1)]

    recent_lines = []
    for i, r in enumerate(items[-35:], 1):
        recent_lines.append(f"{i}. {html.escape(str(r.get('customer', 'Customer')))} — <i>{html.escape(str(r.get('channel', '')))}</i> ({r.get('date', '')[5:]})")

    return (
        f"🚪 <b>{html.escape(title)}</b>\n\n"
        f"📢 <b>Channel အမည်အလိုက် Accept ဦးရေ</b>\n"
        + "\n".join(ch_lines) + "\n\n"
        f"👥 <b>စုစုပေါင်း Accept လုပ်ထားသူ:</b> <b>{len(items)} ယောက်</b>\n\n"
        f"📋 <b>ဝင်ရောက်သူ စာရင်း (နောက်ဆုံး {len(recent_lines)} ဦး)</b>\n"
        + "\n".join(recent_lines)
    )

def send_long_html(chat_id, text, reply_markup=None):
    if len(text) <= 4000:
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=reply_markup)
        return
    parts = [text[i:i+3900] for i in range(0, len(text), 3900)]
    for idx, p in enumerate(parts):
        rm = reply_markup if idx == len(parts) - 1 else None
        bot.send_message(chat_id, p, parse_mode="HTML", reply_markup=rm)

# ----------------------------------------------------
# ၄။ Menus (ခလုတ် ၂ ခု ခွဲ + နေ့စဉ် / တစ်ပတ် / လဝက် / လကုန် / လတိုင်းရက်အလိုက်)
# ----------------------------------------------------
def get_home_markup():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("💰 ဝင်ငွေစာရင်း (Income Report)", callback_data="sec_inc"),
        InlineKeyboardButton("🚪 Channel Accept စာရင်း (Accept Report)", callback_data="sec_acc")
    )
    return markup

def get_section_markup(sec):
    today = today_mm()
    last_day = calendar.monthrange(today.year, today.month)[1]
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("📅 နေ့စဉ် စာရင်း", callback_data=f"rep_{sec}_day"),
        InlineKeyboardButton("🗓 တစ်ပတ်စာရင်း", callback_data=f"rep_{sec}_week")
    )
    markup.add(
        InlineKeyboardButton("📆 လဝက် (၁-၁၅ ရက်)", callback_data=f"rep_{sec}_half1"),
        InlineKeyboardButton(f"📆 လဝက် (၁၆-{last_day} ရက်)", callback_data=f"rep_{sec}_half2")
    )
    markup.add(
        InlineKeyboardButton("📊 လကုန်စာရင်း", callback_data=f"rep_{sec}_month"),
        InlineKeyboardButton("📁 လတိုင်း ရက်အလိုက်", callback_data=f"rep_{sec}_months")
    )
    markup.add(InlineKeyboardButton("⬅️ ပင်မမီနူးသို့ ပြန်သွားရန်", callback_data="menu_home"))
    return markup

# ----------------------------------------------------
# ၅။ Commands
# ----------------------------------------------------
@bot.message_handler(commands=['start', 'admin', 'help'])
def start_cmd(message):
    global ADMIN_ID
    if not ADMIN_ID:
        ADMIN_ID = str(message.chat.id)
    if str(message.chat.id) != str(ADMIN_ID):
        return
    load_store()
    bot.reply_to(
        message,
        f"📊 <b>TranslateMoviesKen စာရင်းချုပ် Bot</b>\n\n"
        f"💵 စုစုပေါင်း ဝင်ငွေမှတ်တမ်း: <b>{len(store['incomes'])}</b> ခု\n"
        f"🚪 စုစုပေါင်း Accept မှတ်တမ်း: <b>{len(store['accepts'])}</b> ခု\n\n"
        f"ကြည့်ရှုလိုသည့် စာရင်းအမျိုးအစားကို ရွေးချယ်ပါ—\n"
        f"<i>(ဝင်ငွေကိုယ်တိုင်ထည့်ရန်: <code>/addrec Customer | Item | 2000 | KPay</code>)</i>",
        parse_mode="HTML",
        reply_markup=get_home_markup()
    )

@bot.message_handler(commands=['addrec'])
def cmd_addrec(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = [x.strip() for x in message.text[7:].strip().split("|")]
    if len(parts) < 3:
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/addrec Aung Aung | 10 to 20 | 2000 | KPay</code>", parse_mode="HTML")
        return
    money_num = int("".join(ch for ch in parts[2] if ch.isdigit()) or "0")
    pay_type = parts[3] if len(parts) > 3 and parts[3] else "KPay"
    load_store()
    store["incomes"].append({
        "bot": "Manual",
        "customer": parts[0],
        "item": parts[1],
        "pay_type": pay_type,
        "txn_no": "",
        "date": today_mm().strftime("%Y-%m-%d"),
        "time": now_mm().strftime("%H:%M"),
        "money": money_num
    })
    save_store()
    bot.reply_to(message, f"✅ ဝင်ငွေမှတ်တမ်း ထည့်ပြီးပါပြီ ({money_num:,} Ks)။", reply_markup=get_home_markup())

# ----------------------------------------------------
# ၆။ Callback Handlers
# ----------------------------------------------------
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    if ADMIN_ID and str(call.message.chat.id) != str(ADMIN_ID):
        return
    data = call.data
    bot.answer_callback_query(call.id)

    if data == "menu_home":
        load_store()
        bot.send_message(
            call.message.chat.id,
            "📊 <b>စာရင်းချုပ် ပင်မမီနူး</b>\n\nကြည့်ရှုလိုသည့် စာရင်းကို ရွေးချယ်ပါ—",
            parse_mode="HTML",
            reply_markup=get_home_markup()
        )
        return

    if data in ("sec_inc", "sec_acc"):
        sec = data.split("_")[1]
        title = "💰 ဝင်ငွေစာရင်း (Income Report)" if sec == "inc" else "🚪 Channel Accept စာရင်း (Accept Report)"
        bot.send_message(
            call.message.chat.id,
            f"<b>{title}</b>\n\nကြည့်လိုသည့် ကာလကို ရွေးချယ်ပါ—",
            parse_mode="HTML",
            reply_markup=get_section_markup(sec)
        )
        return

    if data.startswith("rep_"):
        _, sec, mode = data.split("_", 2)
        load_store()
        items_all = store["incomes"] if sec == "inc" else store["accepts"]
        today = today_mm()
        last_day = calendar.monthrange(today.year, today.month)[1]

        # လတိုင်း ရက်အလိုက် -> လရွေးခလုတ်များ ပြခြင်း
        if mode == "months":
            months = sorted({r.get("date", "")[:7] for r in items_all if len(r.get("date", "")) >= 7}, reverse=True)
            if not months:
                bot.send_message(call.message.chat.id, "📁 လအလိုက် မှတ်တမ်း မရှိသေးပါ။", reply_markup=get_section_markup(sec))
                return
            markup = InlineKeyboardMarkup(row_width=2)
            for ym in months[:12]:
                markup.add(InlineKeyboardButton(f"📅 {ym}", callback_data=f"mon_{sec}_{ym}"))
            markup.add(InlineKeyboardButton("⬅️ နောက်သို့", callback_data=f"sec_{sec}"))
            sec_name = "ဝင်ငွေစာရင်း" if sec == "inc" else "Channel Accept စာရင်း"
            bot.send_message(call.message.chat.id, f"📁 <b>{sec_name} — ကြည့်လိုသည့် လကို ရွေးပါ</b>", parse_mode="HTML", reply_markup=markup)
            return

        titles = {
            "day": f"နေ့စဉ် စာရင်း ({today})",
            "week": f"တစ်ပတ်စာရင်း ({today - timedelta(days=6)} မှ {today})",
            "half1": f"လဝက်စာရင်း ({today.strftime('%Y-%m')}-01 မှ 15)",
            "half2": f"လဝက်စာရင်း ({today.strftime('%Y-%m')}-16 မှ {last_day})",
            "month": f"လကုန်စာရင်း ({today.strftime('%Y-%m')})"
        }
        filtered = filter_records(items_all, mode)
        text = build_income_report(titles[mode], filtered) if sec == "inc" else build_accept_report(titles[mode], filtered)
        send_long_html(call.message.chat.id, text, reply_markup=get_section_markup(sec))
        return

    # လတစ်လ ရွေးလိုက်လျှင် အဲဒီလထဲက ရက်တစ်ရက်ချင်းစီ အကျဉ်းချုပ် + ရက်ခလုတ်များ ပြခြင်း
    if data.startswith("mon_"):
        _, sec, ym = data.split("_", 2)
        load_store()
        items_all = store["incomes"] if sec == "inc" else store["accepts"]
        month_items = filter_records(items_all, "ym", ym)
        if not month_items:
            bot.send_message(call.message.chat.id, f"📅 {ym} အတွက် မှတ်တမ်း မရှိပါ။", reply_markup=get_section_markup(sec))
            return

        by_date = {}
        for r in month_items:
            dstr = r.get("date", "")
            by_date.setdefault(dstr, []).append(r)

        summary_lines = []
        markup = InlineKeyboardMarkup(row_width=2)
        for dstr in sorted(by_date.keys()):
            day_list = by_date[dstr]
            if sec == "inc":
                day_sum = sum(int(x.get("money", 0)) for x in day_list)
                summary_lines.append(f"• <b>{dstr}</b> — {len(day_list)} ဦး | <b>{day_sum:,} Ks</b>")
                markup.add(InlineKeyboardButton(f"📅 {dstr} ({day_sum:,} Ks)", callback_data=f"dt_{sec}_{dstr}"))
            else:
                summary_lines.append(f"• <b>{dstr}</b> — <b>{len(day_list)} ယောက်</b> Accept")
                markup.add(InlineKeyboardButton(f"📅 {dstr} ({len(day_list)} ယောက်)", callback_data=f"dt_{sec}_{dstr}"))

        total_line = (
            f"💰 <b>{ym} စုစုပေါင်း:</b> <b>{sum(int(x.get('money', 0)) for x in month_items):,} Ks</b> ({len(month_items)} ဦး)"
            if sec == "inc"
            else f"👥 <b>{ym} စုစုပေါင်း Accept:</b> <b>{len(month_items)} ယောက်</b>"
        )
        markup.add(InlineKeyboardButton("⬅️ လစာရင်းသို့ ပြန်သွားရန်", callback_data=f"rep_{sec}_months"))
        bot.send_message(
            call.message.chat.id,
            f"📆 <b>{ym} — ရက်အလိုက် စာရင်း</b>\n\n" + "\n".join(summary_lines) + f"\n\n{total_line}\n\n<i>(အသေးစိတ်ကြည့်ရန် အောက်မှ ရက်စွဲခလုတ်ကို နှိပ်ပါ)</i>",
            parse_mode="HTML",
            reply_markup=markup
        )
        return

    # ရက်တစ်ရက်ချင်းစီ အသေးစိတ်ကြည့်ခြင်း
    if data.startswith("dt_"):
        _, sec, dstr = data.split("_", 2)
        load_store()
        items_all = store["incomes"] if sec == "inc" else store["accepts"]
        day_items = filter_records(items_all, "exact", dstr)
        text = build_income_report(f"ရက်အလိုက် ဝင်ငွေစာရင်း ({dstr})", day_items) if sec == "inc" else build_accept_report(f"ရက်အလိုက် Accept စာရင်း ({dstr})", day_items)
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(
            InlineKeyboardButton(f"⬅️ {dstr[:7]} ရက်စာရင်းသို့ ပြန်သွားရန်", callback_data=f"mon_{sec}_{dstr[:7]}"),
            InlineKeyboardButton("🏠 ပင်မမီနူး", callback_data="menu_home")
        )
        send_long_html(call.message.chat.id, text, reply_markup=markup)
        return

def start_polling():
    load_store()
    while True:
        try:
            bot.remove_webhook()
            time.sleep(2)
            print("Report Bot စတင်အလုပ်လုပ်နေပါပြီ...")
            bot.polling(non_stop=True, interval=1, timeout=20)
        except Exception as e:
            print(f"Report polling error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    threading.Thread(target=keep_alive_ping, daemon=True).start()
    start_polling()
