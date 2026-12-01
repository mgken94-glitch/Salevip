import os
import io
import re
import json
import time
import html
import uuid
import base64
import calendar
import threading
from datetime import datetime, timezone, timedelta
import requests
from flask import Flask, request, jsonify
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.environ.get("BOT_TOKEN")             # @translatemoviesken_bot Token
ADMIN_ID = (os.environ.get("ADMIN_ID") or "").strip()
LOG_CHANNEL_ID = os.environ.get("LOG_CHANNEL_ID")   # Slip ပုံ + DB သိမ်းမည့် Private Channel ID (-100...)
GEMINI_API_KEY = (os.environ.get("GEMINI_API_KEY") or "").strip()   # လကုန်စစ်ချင်မှ Render 3 မှာ ထည့်ပါ
GEMINI_MODEL = (os.environ.get("GEMINI_MODEL") or "").strip()

MM_TZ = timezone(timedelta(hours=6, minutes=30))

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

db_message_id = None
db_lock = threading.Lock()
scan_lock = threading.Lock()
is_scanning = False

store = {
    "slips": [],     # Auto-saved slips in LOG_CHANNEL_ID (API scan မလုပ်ရသေးရင် scanned=False)
    "accepts": []    # Channel Accept records
}

def now_mm():
    return datetime.now(MM_TZ)

def today_mm():
    return now_mm().date()

def parse_money_amount(val):
    if val is None:
        return 0
    if isinstance(val, (int, float)):
        return int(round(abs(val)))
    s = str(val).replace(",", "").strip()
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    return int(round(float(m.group(1)))) if m else 0

# ----------------------------------------------------
# ၁။ Database Load / Save (Pinned JSON Document — Slip ပုံများကို မဖျက်ပါ)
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
                    store["slips"] = loaded.get("slips", [])
                    store["accepts"] = loaded.get("accepts", [])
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
                caption=f"📊 Report DB ({now_mm().strftime('%Y-%m-%d %H:%M')}) | Slips: {len(store['slips'])} | Accepts: {len(store['accepts'])}"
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
# ၂။ Flask Web Server — Silent Auto-Save APIs (Admin ဆီ စာမပို့ပါ)
# ----------------------------------------------------
@app.route('/')
def home():
    return "TranslateMoviesKen Report Bot running 24/7!"

@app.route('/api/save_slip', methods=['POST'])
def api_save_slip():
    if ADMIN_ID and str(request.form.get("admin_id", "")) != str(ADMIN_ID):
        return jsonify({"ok": False, "error": "Unauthorized"}), 403
    if not LOG_CHANNEL_ID:
        return jsonify({"ok": False, "error": "LOG_CHANNEL_ID missing"}), 500

    file = request.files.get("slip")
    if not file:
        return jsonify({"ok": False, "error": "No slip image"}), 400
    file_bytes = file.read()
    if not file_bytes:
        return jsonify({"ok": False, "error": "Empty file"}), 400

    bot_name = (request.form.get("bot") or "").strip()
    user_id = (request.form.get("user_id") or "").strip()
    customer = (request.form.get("customer") or "Customer").strip()
    item = (request.form.get("item") or "VIP").strip()
    pay_type = (request.form.get("pay_type") or "KPay").strip()
    note = (request.form.get("note") or "").strip()
    rdate = (request.form.get("date") or today_mm().strftime("%Y-%m-%d")).strip()
    rtime = (request.form.get("time") or now_mm().strftime("%H:%M")).strip()

    # Private Channel ထဲသို့ ပြေစာပုံ တိုက်ရိုက် Auto-Save တင်သိမ်းမည်
    photo_io = io.BytesIO(file_bytes)
    photo_io.name = file.filename or "slip.jpg"
    cap = (
        f"🧾 <b>Saved Slip</b> ({html.escape(bot_name)})\n"
        f"👤 {html.escape(customer)} (ID: <code>{html.escape(user_id)}</code>)\n"
        f"🎬 {html.escape(item)} | 💳 {html.escape(pay_type)}\n"
        f"🕒 {rdate} {rtime}"
        + (f"\n📝 {html.escape(note)}" if note else "")
    )
    try:
        sent = bot.send_photo(LOG_CHANNEL_ID, photo_io, caption=cap[:1020], parse_mode="HTML")
        photo_file_id = sent.photo[-1].file_id
        ch_msg_id = sent.message_id
    except Exception as e:
        print(f"Save slip to LOG_CHANNEL error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500

    load_store()
    store["slips"].append({
        "id": uuid.uuid4().hex[:8],
        "bot": bot_name,
        "user_id": user_id,
        "customer": customer,
        "item": item,
        "pay_type": pay_type,
        "note": note,
        "date": rdate,
        "time": rtime,
        "file_id": photo_file_id,
        "channel_msg_id": ch_msg_id,
        "scanned": False,
        "amount": 0,
        "txn_no": "",
        "ai_pay": "",
        "receiver": "",
        "is_dup_txn": False
    })
    save_store()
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
    for existing in store["accepts"]:
        if (existing.get("date") == rec["date"]
                and existing.get("channel_id") == rec["channel_id"]
                and existing.get("user_id") == rec["user_id"]
                and rec["user_id"]):
            return jsonify({"ok": True, "duplicate": True})

    store["accepts"].append(rec)
    save_store()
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
# ၃။ On-Demand Gemini API Batch Scanner (လကုန်/စစ်ချင်မှ ခေါ်သုံးရန်)
# ----------------------------------------------------
def scan_single_slip_gemini(image_bytes):
    if not GEMINI_API_KEY:
        return None, "GEMINI_API_KEY မထည့်ရသေးပါ"
    b64_img = base64.b64encode(image_bytes).decode("utf-8")
    prompt = (
        "Analyze this Myanmar mobile payment slip screenshot (KPay, WavePay, CB Pay, AYA Pay). "
        "Note: KBZPay often displays transfer amount as negative like '-2,000.00 Ks'. Always return positive integer Kyats. "
        "Return ONLY valid JSON with these exact keys:\n"
        '{"amount": 0, "transaction_no": "", "pay_type": "", "receiver": ""}\n'
        "- amount: positive integer in MMK (e.g. 2000 for -2,000.00 Ks). 0 if unreadable.\n"
        "- transaction_no: exact transaction number string without spaces.\n"
        "- pay_type: e.g. KPay, WavePay.\n"
        "- receiver: recipient name or phone."
    )
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}
            ]
        }],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}
    }

    candidates = []
    if GEMINI_MODEL:
        candidates.append(GEMINI_MODEL)
    for m in ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest"]:
        if m not in candidates:
            candidates.append(m)

    last_err = "Unknown error"
    for model_name in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
        try:
            resp = requests.post(url, json=payload, timeout=25)
            if resp.status_code == 200:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
                parsed = json.loads(text)
                return {
                    "amount": parse_money_amount(parsed.get("amount", 0)),
                    "txn_no": re.sub(r"\s+", "", str(parsed.get("transaction_no") or "")).strip(),
                    "ai_pay": str(parsed.get("pay_type") or "").strip(),
                    "receiver": str(parsed.get("receiver") or "").strip()
                }, None
            elif resp.status_code == 404:
                last_err = f"{model_name}: 404"
                continue
            else:
                last_err = f"{model_name}: HTTP {resp.status_code}"
                if resp.status_code == 429:
                    time.sleep(4)
                    continue
        except Exception as e:
            last_err = str(e)
    return None, last_err

def run_batch_scan_thread(chat_id, target_ym):
    global is_scanning
    with scan_lock:
        is_scanning = True
        try:
            load_store()
            seen_txns = {s.get("txn_no") for s in store["slips"] if s.get("scanned") and s.get("txn_no") and not s.get("is_dup_txn")}
            targets = [s for s in store["slips"] if not s.get("scanned") and (target_ym == "ALL" or s.get("date", "").startswith(target_ym))]

            if not targets:
                bot.send_message(chat_id, f"✅ <b>{target_ym}</b> အတွက် စစ်ဆေးရန်ကျန်သော ပြေစာမရှိပါ (အကုန်စစ်ပြီးသားပါ)။", parse_mode="HTML", reply_markup=get_home_markup())
                return

            bot.send_message(chat_id, f"⏳ <b>{target_ym}</b> မှ ပြေစာ <b>{len(targets)} ပုံ</b> ကို Gemini API ဖြင့် စတင်စစ်ဆေးနေပါပြီ...", parse_mode="HTML")

            ok_cnt, fail_cnt, dup_cnt = 0, 0, 0
            last_error = ""
            for idx, rec in enumerate(targets, 1):
                fid = rec.get("file_id")
                if not fid:
                    fail_cnt += 1
                    continue
                try:
                    finfo = bot.get_file(fid)
                    img_bytes = bot.download_file(finfo.file_path)
                    res, err = scan_single_slip_gemini(img_bytes)
                    if res:
                        rec["amount"] = res["amount"]
                        rec["txn_no"] = res["txn_no"]
                        if res["ai_pay"]:
                            rec["ai_pay"] = res["ai_pay"]
                        rec["receiver"] = res["receiver"]
                        rec["scanned"] = True
                        if res["txn_no"] and len(res["txn_no"]) >= 6:
                            if res["txn_no"] in seen_txns:
                                rec["is_dup_txn"] = True
                                dup_cnt += 1
                            else:
                                seen_txns.add(res["txn_no"])
                                rec["is_dup_txn"] = False
                        ok_cnt += 1
                    else:
                        fail_cnt += 1
                        last_error = err or ""
                except Exception as e:
                    fail_cnt += 1
                    last_error = str(e)

                if idx % 10 == 0:
                    save_store()
                time.sleep(1.5)

            save_store()
            err_line = f"\n⚠️ နောက်ဆုံး Error: <code>{html.escape(last_error[:120])}</code>" if fail_cnt > 0 and last_error else ""
            bot.send_message(
                chat_id,
                f"✅ <b>API စစ်ဆေးခြင်း ပြီးဆုံးပါပြီ ({target_ym})!</b>\n\n"
                f"• ဖတ်ပြီးအောင်မြင်: <b>{ok_cnt} ပုံ</b>\n"
                f"• Txn No. ထပ်နေသည် (ဖယ်ထုတ်ပြီး): <b>{dup_cnt} ပုံ</b>\n"
                f"• ဖတ်မရ/Error: <b>{fail_cnt} ပုံ</b>{err_line}\n\n"
                f"အခု <b>💰 ဝင်ငွေစာရင်း</b> ခလုတ်မှာ လချုပ်စာရင်း ထုတ်ကြည့်နိုင်ပါပြီ။",
                parse_mode="HTML",
                reply_markup=get_home_markup()
            )
        finally:
            is_scanning = False

# ----------------------------------------------------
# ၄။ Filter & Report Builders (Income & Accept ၂ ခုခွဲ)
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
        return f"💰 <b>{html.escape(title)}</b>\n\nပြေစာမှတ်တမ်း မရှိသေးပါ။"

    valid_items = [r for r in items if not r.get("is_dup_txn")]
    dup_items = [r for r in items if r.get("is_dup_txn")]
    unscanned_cnt = sum(1 for r in valid_items if not r.get("scanned"))
    total_money = sum(int(r.get("amount", 0)) for r in valid_items)

    rows = ["No | Customer | Date | Pay | Money", "------------------------------------------"]
    for idx, r in enumerate(valid_items, 1):
        cname = str(r.get("customer", "Customer")).replace("|", "/")[:14]
        rdate = str(r.get("date", ""))[5:]
        pay = str(r.get("ai_pay") or r.get("pay_type") or "KPay")[:6]
        m_str = f"{int(r.get('amount', 0)):,}" if r.get("scanned") else "မစစ်ရသေး"
        rows.append(f"{idx} | {cname} | {rdate} | {pay} | {m_str}")
    rows.append("------------------------------------------")
    rows.append(f"TOTAL : {total_money:,} Ks ({len(valid_items)} စောင်)")
    table_block = "<pre>" + html.escape("\n".join(rows)) + "</pre>"

    item_counts = {}
    pay_totals = {}
    for r in valid_items:
        it = str(r.get("item", "VIP")).strip() or "VIP"
        item_counts[it] = item_counts.get(it, 0) + 1
        pt = str(r.get("ai_pay") or r.get("pay_type") or "KPay").strip()
        pay_totals[pt] = pay_totals.get(pt, 0) + int(r.get("amount", 0))

    item_lines = [f"{i}. <b>{html.escape(k)}</b> — <b>{v} စောင်</b>" for i, (k, v) in enumerate(item_counts.items(), 1)]
    pay_lines = [f"• <b>{html.escape(k)}:</b> {v:,} Ks" for k, v in pay_totals.items()]

    extra_notes = []
    if unscanned_cnt > 0:
        extra_notes.append(f"⏳ <i>API မစစ်ရသေးသော ပြေစာ {unscanned_cnt} ပုံ ကျန်နေပါသည် (🔍 API ဖြင့် စစ်ရန် နှိပ်ပါ)</i>")
    if dup_items:
        extra_notes.append(f"🚨 <i>Txn No. ထပ်နေ၍ ဖယ်ထုတ်ထားသော ပြေစာ: {len(dup_items)} ပုံ</i>")
    note_block = ("\n\n" + "\n".join(extra_notes)) if extra_notes else ""

    return (
        f"💰 <b>{html.escape(title)}</b>\n\n"
        f"{table_block}\n\n"
        f"💳 <b>Pay အလိုက် စုစုပေါင်း</b>\n" + "\n".join(pay_lines) + "\n\n"
        f"🎬 <b>အမျိုးအစားအလိုက် ပြေစာအရေအတွက်</b>\n" + "\n".join(item_lines)
        + note_block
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
# ၅။ Menus (ခလုတ် ၂ ခုခွဲ + API Scan ခလုတ်)
# ----------------------------------------------------
def get_home_markup():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("💰 ဝင်ငွေစာရင်း (Income Report)", callback_data="sec_inc"),
        InlineKeyboardButton("🚪 Channel Accept စာရင်း (Accept Report)", callback_data="sec_acc"),
        InlineKeyboardButton("🔍 API ဖြင့် ပြေစာများ စစ်ရန် (Monthly Audit)", callback_data="scan_menu")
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
# ၆။ Commands & Callbacks
# ----------------------------------------------------
@bot.message_handler(commands=['start', 'admin', 'help'])
def start_cmd(message):
    global ADMIN_ID
    if not ADMIN_ID:
        ADMIN_ID = str(message.chat.id)
    if str(message.chat.id) != str(ADMIN_ID):
        return
    load_store()
    unscanned = sum(1 for s in store["slips"] if not s.get("scanned"))
    api_status = "✅ ထည့်ပြီး" if GEMINI_API_KEY else "⏳ မထည့်ရသေးပါ (လကုန်မှ ထည့်နိုင်သည်)"
    bot.reply_to(
        message,
        f"📊 <b>TranslateMoviesKen စာရင်းချုပ် Bot</b>\n\n"
        f"🧾 Channel ထဲ Auto-Save ထားသော ပြေစာ: <b>{len(store['slips'])} ပုံ</b> <i>(မစစ်ရသေး: {unscanned} ပုံ)</i>\n"
        f"🚪 Channel Accept မှတ်တမ်း: <b>{len(store['accepts'])} ခု</b>\n"
        f"🤖 Gemini API Key: {api_status}\n\n"
        f"ကြည့်ရှုလိုသည့် ခလုတ်ကို ရွေးနှိပ်ပါ—",
        parse_mode="HTML",
        reply_markup=get_home_markup()
    )

@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    if ADMIN_ID and str(call.message.chat.id) != str(ADMIN_ID):
        return
    data = call.data
    bot.answer_callback_query(call.id)

    if data == "menu_home":
        load_store()
        unscanned = sum(1 for s in store["slips"] if not s.get("scanned"))
        bot.send_message(
            call.message.chat.id,
            f"📊 <b>စာရင်းချုပ် ပင်မမီနူး</b>\n🧾 သိမ်းထားသော ပြေစာ: <b>{len(store['slips'])}</b> (မစစ်ရသေး: {unscanned}) | 🚪 Accept: <b>{len(store['accepts'])}</b>",
            parse_mode="HTML",
            reply_markup=get_home_markup()
        )
        return

    if data == "scan_menu":
        if not GEMINI_API_KEY:
            bot.send_message(
                call.message.chat.id,
                "⚠️ <b>Render 3 (@translatemoviesken_bot)</b> ရဲ့ Environment ထဲမှာ <code>GEMINI_API_KEY</code> မထည့်ရသေးပါ။\n\n"
                "ပြေစာတွေကို Channel ထဲမှာ Auto-Save သိမ်းပေးနေပါတယ် — လကုန်စာရင်း စစ်ချင်တဲ့အခါကျမှ Render 3 မှာ <code>GEMINI_API_KEY</code> ထည့်ပြီး ဒီခလုတ်ကို ပြန်နှိပ်လိုက်ရုံပါပဲ။",
                parse_mode="HTML",
                reply_markup=get_home_markup()
            )
            return
        if is_scanning:
            bot.send_message(call.message.chat.id, "⏳ လက်ရှိ စစ်ဆေးနေဆဲဖြစ်ပါသည်၊ ခေတ္တစောင့်ပေးပါ။")
            return
        load_store()
        months = sorted({s.get("date", "")[:7] for s in store["slips"] if not s.get("scanned") and len(s.get("date", "")) >= 7}, reverse=True)
        if not months:
            bot.send_message(call.message.chat.id, "✅ မစစ်ရသေးသော ပြေစာမရှိပါ (အားလုံး စစ်ပြီးသားပါ)။", reply_markup=get_home_markup())
            return
        markup = InlineKeyboardMarkup(row_width=2)
        for ym in months[:10]:
            cnt = sum(1 for s in store["slips"] if not s.get("scanned") and s.get("date", "").startswith(ym))
            markup.add(InlineKeyboardButton(f"🔍 {ym} ({cnt} ပုံ)", callback_data=f"doscan_{ym}"))
        markup.add(InlineKeyboardButton("🔍 မစစ်ရသေးသမျှ အကုန်စစ်မည်", callback_data="doscan_ALL"))
        markup.add(InlineKeyboardButton("⬅️ ပင်မမီနူး", callback_data="menu_home"))
        bot.send_message(call.message.chat.id, "🔍 <b>API ဖြင့် စစ်ဆေးလိုသည့် လကို ရွေးချယ်ပါ</b>", parse_mode="HTML", reply_markup=markup)
        return

    if data.startswith("doscan_"):
        target_ym = data.split("_", 1)[1]
        if is_scanning:
            bot.send_message(call.message.chat.id, "⏳ လက်ရှိ စစ်ဆေးနေဆဲဖြစ်ပါသည်။")
            return
        threading.Thread(target=run_batch_scan_thread, args=(call.message.chat.id, target_ym), daemon=True).start()
        return

    if data in ("sec_inc", "sec_acc"):
        sec = data.split("_")[1]
        title = "💰 ဝင်ငွေစာရင်း (Income Report)" if sec == "inc" else "🚪 Channel Accept စာရင်း (Accept Report)"
        bot.send_message(call.message.chat.id, f"<b>{title}</b>\n\nကြည့်လိုသည့် ကာလကို ရွေးချယ်ပါ—", parse_mode="HTML", reply_markup=get_section_markup(sec))
        return

    if data.startswith("rep_"):
        _, sec, mode = data.split("_", 2)
        load_store()
        items_all = store["slips"] if sec == "inc" else store["accepts"]
        today = today_mm()
        last_day = calendar.monthrange(today.year, today.month)[1]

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

    if data.startswith("mon_"):
        _, sec, ym = data.split("_", 2)
        load_store()
        items_all = store["slips"] if sec == "inc" else store["accepts"]
        month_items = filter_records(items_all, "ym", ym)
        if not month_items:
            bot.send_message(call.message.chat.id, f"📅 {ym} အတွက် မှတ်တမ်း မရှိပါ။", reply_markup=get_section_markup(sec))
            return

        by_date = {}
        for r in month_items:
            by_date.setdefault(r.get("date", ""), []).append(r)

        summary_lines = []
        markup = InlineKeyboardMarkup(row_width=2)
        for dstr in sorted(by_date.keys()):
            day_list = by_date[dstr]
            if sec == "inc":
                valid_day = [x for x in day_list if not x.get("is_dup_txn")]
                day_sum = sum(int(x.get("amount", 0)) for x in valid_day)
                summary_lines.append(f"• <b>{dstr}</b> — {len(valid_day)} စောင် | <b>{day_sum:,} Ks</b>")
                markup.add(InlineKeyboardButton(f"📅 {dstr} ({day_sum:,} Ks)", callback_data=f"dt_{sec}_{dstr}"))
            else:
                summary_lines.append(f"• <b>{dstr}</b> — <b>{len(day_list)} ယောက်</b> Accept")
                markup.add(InlineKeyboardButton(f"📅 {dstr} ({len(day_list)} ယောက်)", callback_data=f"dt_{sec}_{dstr}"))

        if sec == "inc":
            valid_m = [x for x in month_items if not x.get("is_dup_txn")]
            total_line = f"💰 <b>{ym} စုစုပေါင်း:</b> <b>{sum(int(x.get('amount', 0)) for x in valid_m):,} Ks</b> ({len(valid_m)} စောင်)"
        else:
            total_line = f"👥 <b>{ym} စုစုပေါင်း Accept:</b> <b>{len(month_items)} ယောက်</b>"

        markup.add(InlineKeyboardButton("⬅️ လစာရင်းသို့ ပြန်သွားရန်", callback_data=f"rep_{sec}_months"))
        bot.send_message(
            call.message.chat.id,
            f"📆 <b>{ym} — ရက်အလိုက် စာရင်း</b>\n\n" + "\n".join(summary_lines) + f"\n\n{total_line}\n\n<i>(အသေးစိတ်ကြည့်ရန် ရက်စွဲခလုတ်ကို နှိပ်ပါ)</i>",
            parse_mode="HTML",
            reply_markup=markup
        )
        return

    if data.startswith("dt_"):
        _, sec, dstr = data.split("_", 2)
        load_store()
        items_all = store["slips"] if sec == "inc" else store["accepts"]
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
