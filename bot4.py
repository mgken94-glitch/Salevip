import os
import re
import json
import time
import html
import threading
import urllib.request
from datetime import date
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID = os.environ.get("ADMIN_ID", "").strip() or None
DB_CHANNEL_ID = os.environ.get("DB_CHANNEL_ID", "").strip() or None

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# ====================================================
# အခြေခံ အချက်အလက်များ
# ====================================================
BOT_TAG = "@translatemoviesken_bot"
CONTACT_1 = "@moon_translate25"
CONTACT_2 = "@beststoryken"

# Telegram Screen Action Effects
EFFECT_PARTY = "5046509860389126442"   # 🎉 Confetti / Celebration
EFFECT_THUMBS = "5107584321108051014"  # 👍 Thumbs Up

daily_members_log = {}
db_message_id = None

# Database Data (Bot ထဲကနေ Command နဲ့ အချိန်မရွေး ပြင်/ထည့်နိုင်သည်)
db_data = {
    "pay_photo": "",  # KPay / Wave Pay Logo + QR ပုံထည့်ရန် (/setpayphoto)
    "payments": [
        {"method": "KPay", "number": "09764199664", "name": "Min Zayar Oo"},
        # Wave Pay ထည့်ချင်ရင် အောက်ကစာကြောင်းရှေ့က # ဖြုတ်ပါ (သို့) Bot မှာ /addpay ရိုက်ထည့်ပါ
        # {"method": "Wave Pay", "number": "09xxxxxxxxx", "name": "Min Zayar Oo"},
    ],
    "packages": {
        "1": {"label": "1 Movie", "price": "1,000 Ks", "links": [], "discount": False},
        "10": {"label": "10 Movies", "price": "5,000 Ks", "links": [], "discount": True},
        "20": {"label": "20 Movies", "price": "6,000 Ks", "links": [], "discount": True},
        "30": {"label": "30 Movies", "price": "8,000 Ks", "links": [], "discount": True}
    }
}

# ----------------------------------------------------
# ၁။ Web Server နှင့် ၂၄ နာရီ Auto-Ping
# ----------------------------------------------------
@app.route('/')
def home():
    return "Translate Movies Ken VIP Bot is running 24/7!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, use_reloader=False)

def keep_alive_ping():
    while True:
        time.sleep(600)
        url = os.environ.get("RENDER_EXTERNAL_URL")
        if url:
            try:
                urllib.request.urlopen(url, timeout=10)
            except Exception as e:
                print(f"Ping error: {e}", flush=True)

# ----------------------------------------------------
# ၂။ Telegram Private Channel Database စနစ်
# ----------------------------------------------------
def normalize_packages(pkgs):
    for k, v in pkgs.items():
        if "links" not in v:
            old_link = v.pop("link", "").strip()
            v["links"] = [{"name": "", "url": old_link}] if old_link else []
        else:
            fixed = []
            for item in v["links"]:
                if isinstance(item, str) and item.strip():
                    fixed.append({"name": "", "url": item.strip()})
                elif isinstance(item, dict) and item.get("url"):
                    fixed.append({"name": item.get("name", ""), "url": item["url"].strip()})
            v["links"] = fixed
    return pkgs

def load_db():
    global db_data, db_message_id
    if not DB_CHANNEL_ID:
        return
    try:
        chat = bot.get_chat(DB_CHANNEL_ID)
        if chat.pinned_message and chat.pinned_message.text:
            db_message_id = chat.pinned_message.message_id
            loaded = json.loads(chat.pinned_message.text)
            if isinstance(loaded, dict):
                if "packages" in loaded and isinstance(loaded["packages"], dict):
                    db_data["packages"] = normalize_packages(loaded["packages"])
                if "payments" in loaded and isinstance(loaded["payments"], list) and loaded["payments"]:
                    db_data["payments"] = loaded["payments"]
                if "pay_photo" in loaded and isinstance(loaded["pay_photo"], str):
                    db_data["pay_photo"] = loaded["pay_photo"]
                print(f"DB ဖတ်ပြီး: Packages ({len(db_data['packages'])} ခု), Payments ({len(db_data['payments'])} ခု)", flush=True)
    except Exception as e:
        print(f"DB Load error: {e}", flush=True)

def save_db():
    global db_message_id
    if not DB_CHANNEL_ID:
        return False
    json_text = json.dumps(db_data, ensure_ascii=False)
    try:
        if db_message_id:
            bot.edit_message_text(json_text, chat_id=DB_CHANNEL_ID, message_id=db_message_id)
        else:
            msg = bot.send_message(DB_CHANNEL_ID, json_text)
            bot.pin_chat_message(DB_CHANNEL_ID, msg.message_id, disable_notification=True)
            db_message_id = msg.message_id
        return True
    except Exception as e:
        print(f"DB Save error: {e}", flush=True)
        try:
            msg = bot.send_message(DB_CHANNEL_ID, json_text)
            bot.pin_chat_message(DB_CHANNEL_ID, msg.message_id, disable_notification=True)
            db_message_id = msg.message_id
            return True
        except Exception as e2:
            print(f"DB Fallback Save error: {e2}", flush=True)
            return False

# ----------------------------------------------------
# ၃။ Icon များ၊ Action Effects နှင့် UI ဒီဇိုင်း
# ----------------------------------------------------
def send_with_effect(chat_id, text, effect_id=None, **kwargs):
    if effect_id:
        try:
            return bot.send_message(chat_id, text, message_effect_id=effect_id, **kwargs)
        except Exception:
            pass
    return bot.send_message(chat_id, text, **kwargs)

def get_package_icon(pkg_key):
    icons = {
        "1": "🎟️",
        "10": "🔥",
        "20": "💎",
        "30": "👑",
        "40": "🌟",
        "50": "🏆",
    }
    return icons.get(str(pkg_key), "🎬")

def get_button_color_badge(pkg_key):
    badges = {
        "1": "🟦",
        "10": "🟧",
        "20": "🟪",
        "30": "🟨",
        "40": "🟩",
        "50": "🟥",
    }
    return badges.get(str(pkg_key), "🔷")

def get_payment_icon(method_name):
    m = method_name.lower()
    if "kpay" in m or "kbz" in m:
        return "🔵"
    if "wave" in m:
        return "🟡"
    if "aya" in m:
        return "🔴"
    if "cb" in m:
        return "🟢"
    if "uab" in m:
        return "🟣"
    if "tng" in m or "touch" in m:
        return "🔷"
    return "💳"

def get_user_display(user):
    full_name = f"{user.first_name or ''} {user.last_name or ''}".strip()
    safe_name = html.escape(full_name) if full_name else "Customer"
    if user.username:
        return f"{safe_name} (@{html.escape(user.username)})"
    return safe_name

def get_sorted_pkg_keys():
    return sorted(db_data["packages"].keys(), key=lambda x: int(x) if x.isdigit() else 9999)

def build_payment_block():
    if not db_data["payments"]:
        return f"<blockquote>💳 <b>ငွေလွှဲရန်</b>\n{CONTACT_1}\n{CONTACT_2}</blockquote>"
    items = []
    for p in db_data["payments"]:
        method = p.get("method", "Payment")
        icon = get_payment_icon(method)
        number = html.escape(p.get("number", ""))
        name = html.escape(p.get("name", ""))
        items.append(
            f"{icon} <b>{html.escape(method)}</b>\n"
            f"📱 <code>{number}</code>\n"
            f"👤 <b>{name}</b>"
        )
    body = "\n\n".join(items)
    return (
        f"<blockquote>💳 <b>ငွေလွှဲရန် အကောင့်များ</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"{body}\n\n"
        f"💡 <i>ဖုန်းနံပါတ်ကို နှိပ်၍ Copy ယူနိုင်ပါသည်။</i></blockquote>"
    )

def build_contact_block():
    return (
        f"📩 <b>ဆက်သွယ်ရန်</b>\n"
        f"• {CONTACT_1}\n"
        f"• {CONTACT_2}\n"
        f"• {BOT_TAG}"
    )

def get_main_buttons():
    markup = InlineKeyboardMarkup(row_width=1)
    for k in get_sorted_pkg_keys():
        pkg = db_data["packages"][k]
        badge = get_button_color_badge(k)
        icon = get_package_icon(k)
        label = pkg.get("label", f"{k} Movies")
        price = pkg.get("price", "")
        markup.add(InlineKeyboardButton(f"{badge} {icon} {label}  •  {price} ▸", callback_data=f"pkg_{k}"))
    contact_url = f"https://t.me/{CONTACT_1.lstrip('@')}"
    markup.row(
        InlineKeyboardButton("💳 ငွေလွှဲအကောင့်", callback_data="show_payment"),
        InlineKeyboardButton("💬 Admin ဆက်သွယ်ရန်", url=contact_url)
    )
    return markup

def get_admin_action_buttons(user_id):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("✅ Approve စာပို့မည်", callback_data=f"approve_{user_id}"),
        InlineKeyboardButton("⚠️ Slip ပြန်ပို့ခိုင်းမည်", callback_data=f"reject_{user_id}")
    )
    return markup

def build_price_list_message(user):
    display_name = get_user_display(user)
    pkg_lines = []
    for k in get_sorted_pkg_keys():
        pkg = db_data["packages"][k]
        icon = get_package_icon(k)
        label = html.escape(pkg.get("label", f"{k} Movies"))
        price = html.escape(pkg.get("price", ""))
        pkg_lines.append(f"{icon} {label} ➔ <b>{price}</b>")
    price_block = "\n".join(pkg_lines)
    payment_block = build_payment_block()
    contact_block = build_contact_block()

    return (
        f"✨🎬 <b>WELCOME TO VIP CINEMA</b> 🎬✨\n"
        f"မင်္ဂလာပါ <b>{display_name}</b> ခင်ဗျာ 👋💫\n\n"
        f"<blockquote>👑 <b>VIP MEMBER PRICE LIST</b> 👑\n"
        f"━━━━━━━━━━━━━━\n"
        f"{price_block}\n\n"
        f"⚡ <i>အထူးဇာတ်ကားအချို့ <b>2,000 Ks</b> ကျသင့်နိုင်ပါသည်။</i></blockquote>\n\n"
        f"<blockquote>🎁 <b>OLD MEMBER SPECIAL (50% OFF)</b> 🎉\n"
        f"❤️ မန်ဘာအဟောင်းများအတွက် အထူးလျှော့ဈေးအစီအစဉ်!\n"
        f"✨ <b>10 Movies နှင့်အထက်</b> Package အားလုံး <b>50% Discount</b> ရရှိပါမည်။</blockquote>\n\n"
        f"{payment_block}\n\n"
        f"🧾 <b>အရေးကြီးအသိပေးချက်</b>\n"
        f"ငွေလွှဲပြီးပါက <b>Payment Slip (SS)</b> ကို ဒီ Bot ဆီ ပေးပို့ပေးပါဗျ ✨\n\n"
        f"{contact_block}\n\n"
        f"👇 <i>အောက်ပါ Package ခလုတ်များကို နှိပ်ပြီး ရွေးချယ်နိုင်ပါသည်</i> 👇"
    )

# ----------------------------------------------------
# ၄။ Channel Join Request Auto-Reply + Admin Accept/Decline
# ----------------------------------------------------
@bot.chat_join_request_handler()
def handle_join_request(req):
    user = req.from_user
    chat = req.chat
    display_name = get_user_display(user)
    channel_title = html.escape(chat.title or "VIP Channel")

    today_str = str(date.today())
    daily_members_log.setdefault(today_str, set()).add(display_name)

    try:
        send_with_effect(
            user.id,
            f"✨ မင်္ဂလာပါ <b>{display_name}</b> ခင်ဗျာ 👋🙏\n\n"
            f"<blockquote>📢 <b>{channel_title}</b>\n"
            f"Join Request ပေးပို့ထားတာကို တွေ့ရှိရပါသည်။ 🎬</blockquote>\n\n"
            f"VIP ဝင်ရောက်ရန် အောက်ပါအကောင့်များသို့ ငွေလွှဲပြီး <b>Payment Slip (SS)</b> ကို ဒီ Bot ဆီ ပေးပို့ပေးပါဗျ။ Admin မှ စစ်ဆေးပြီး ချက်ချင်း <b>Accept</b> လုပ်ပေးပါမည် ⚡\n\n"
            f"{build_payment_block()}\n\n"
            f"{build_contact_block()}",
            effect_id=EFFECT_PARTY,
            parse_mode="HTML",
            reply_markup=get_main_buttons()
        )
    except Exception as e:
        print(f"Join request DM error: {e}", flush=True)

    if ADMIN_ID:
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("✅ Accept (လက်ခံမည်)", callback_data=f"jr_acc_{chat.id}_{user.id}"),
            InlineKeyboardButton("❌ Decline (ငြင်းမည်)", callback_data=f"jr_dec_{chat.id}_{user.id}")
        )
        try:
            bot.send_message(
                ADMIN_ID,
                f"🚪 <b>Channel Join Request အသစ်!</b> ({BOT_TAG})\n\n"
                f"📢 Channel: <b>{channel_title}</b>\n"
                f"👤 Customer: {display_name}\n"
                f"🆔 User ID: <code>{user.id}</code>\n\n"
                f"💡 <i>(ငွေလွှဲပြေစာ စစ်ပြီးမှ Accept / Decline နှိပ်ပါ)</i>",
                parse_mode="HTML",
                reply_markup=markup
            )
        except Exception as e:
            print(f"Admin notify error: {e}", flush=True)

# ----------------------------------------------------
# ၅။ Admin & Management Commands
# ----------------------------------------------------
@bot.message_handler(commands=['admin'])
def set_admin(message):
    global ADMIN_ID
    ADMIN_ID = str(message.chat.id)
    db_status = "✅ ချိတ်ဆက်ပြီး" if DB_CHANNEL_ID else "⚠️ DB_CHANNEL_ID မထည့်ရသေးပါ"
    bot.reply_to(
        message,
        f"✅ <b>Admin အဖြစ် သတ်မှတ်ပြီးပါပြီ!</b> ({BOT_TAG})\n"
        f"🆔 Admin ID: <code>{ADMIN_ID}</code>\n"
        f"🗄 Database: {db_status}\n\n"
        f"⚙️ <b>Command များ -</b>\n"
        f"1️⃣ <b>🔵 KPay / 🟡 Wave Pay ထည့်/ပြင်ရန်:</b>\n"
        f"   <code>/addpay Wave Pay | 09xxxxxxxxx | Min Zayar Oo</code>\n"
        f"   <code>/addpay KPay | 09764199664 | Min Zayar Oo</code>\n"
        f"   <code>/delpay Wave Pay</code> (ဖျက်ရန်)\n\n"
        f"2️⃣ <b>KPay/Wave Logo + QR ပုံ ထည့်ရန်:</b>\n"
        f"   ပုံပို့ပြီး Caption မှာ <code>/setpayphoto</code> ရိုက်ပို့ပါ\n"
        f"   <code>/delpayphoto</code> (ပုံပြန်ဖျက်ရန်)\n\n"
        f"3️⃣ <b>Channel Link ထပ်တိုးရန် (၂ ခု၊ ၃ ခု ထည့်နိုင်သည်):</b>\n"
        f"   <code>/addlink 1 https://t.me/+xxxxx</code>\n"
        f"   <code>/addlink 10 Channel 1 | https://t.me/+xxxxx</code>\n"
        f"   <code>/dellink 10 1</code> (Link ဖျက်ရန်)\n\n"
        f"4️⃣ <b>ဈေးနှုန်းပြင် / Package အသစ်တိုးရန်:</b>\n"
        f"   <code>/setprice 1 1,000 Ks</code>\n"
        f"   <code>/setprice 40 10,000 Ks</code>\n\n"
        f"5️⃣ <b>စစ်ဆေး/ဖျက်ရန်:</b>\n"
        f"   • /settings - အားလုံးပြန်စစ်ရန်\n"
        f"   • /delpkg 30 - Package ဖျက်ရန်\n"
        f"   • /today - ယနေ့ ဝင်ရောက်လာသူများ ကြည့်ရန်",
        parse_mode="HTML"
    )

@bot.message_handler(commands=['delpayphoto'])
def delete_pay_photo(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    db_data["pay_photo"] = ""
    save_db()
    bot.reply_to(message, "🗑 ငွေလွှဲ Logo / QR ပုံကို ဖျက်ပြီးပါပြီ။")

@bot.message_handler(commands=['addpay', 'setpay'])
def add_payment(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or "|" not in parts[1]:
        bot.reply_to(
            message,
            "⚠️ ဥပမာ -\n"
            "<code>/addpay Wave Pay | 09xxxxxxxxx | Min Zayar Oo</code>\n"
            "<code>/addpay KPay | 09764199664 | Min Zayar Oo</code>",
            parse_mode="HTML"
        )
        return
    fields = [x.strip() for x in parts[1].split("|")]
    if len(fields) < 3 or not fields[0] or not fields[1] or not fields[2]:
        bot.reply_to(message, "⚠️ အမျိုးအစား | ဖုန်းနံပါတ် | အကောင့်နာမည် (၃) ခုလုံး ထည့်ပေးပါ။", parse_mode="HTML")
        return
    method, number, acc_name = fields[0], fields[1], fields[2]
    updated = False
    for p in db_data["payments"]:
        if p["method"].lower() == method.lower():
            p["method"] = method
            p["number"] = number
            p["name"] = acc_name
            updated = True
            break
    if not updated:
        db_data["payments"].append({"method": method, "number": number, "name": acc_name})
    saved = save_db()
    status = "✅ Database ထဲ သိမ်းပြီးပါပြီ!" if saved else "✅ ယာယီသိမ်းထားပါသည်"
    action = "ပြင်ဆင်" if updated else "ထည့်သွင်း"
    icon = get_payment_icon(method)
    bot.reply_to(
        message,
        f"{icon} <b>{html.escape(method)}</b> ကို {action}ပြီးပါပြီ!\n"
        f"📱 Number: <code>{html.escape(number)}</code>\n"
        f"👤 Name: <b>{html.escape(acc_name)}</b>\n{status}",
        parse_mode="HTML"
    )

@bot.message_handler(commands=['delpay'])
def delete_payment(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/delpay Wave Pay</code>", parse_mode="HTML")
        return
    target = parts[1].strip().lower()
    before = len(db_data["payments"])
    db_data["payments"] = [p for p in db_data["payments"] if p["method"].lower() != target]
    if len(db_data["payments"]) < before:
        save_db()
        bot.reply_to(message, f"🗑 <b>{html.escape(parts[1].strip())}</b> ကို ဖျက်ပြီးပါပြီ။", parse_mode="HTML")
    else:
        bot.reply_to(message, "❌ အဲဒီငွေလွှဲအကောင့် မတွေ့ပါ။ /settings နဲ့ ပြန်စစ်ပါ။")

@bot.message_handler(commands=['setprice'])
def set_price(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = message.text.split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit():
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/setprice 10 5,000 Ks</code>", parse_mode="HTML")
        return
    pkg_key = parts[1]
    new_price = parts[2].strip()
    if pkg_key not in db_data["packages"]:
        label = "1 Movie" if pkg_key == "1" else f"{pkg_key} Movies"
        db_data["packages"][pkg_key] = {
            "label": label,
            "price": new_price,
            "links": [],
            "discount": (pkg_key != "1")
        }
    else:
        db_data["packages"][pkg_key]["price"] = new_price
    saved = save_db()
    status = "✅ Database ထဲ သိမ်းပြီးပါပြီ!" if saved else "✅ ယာယီသိမ်းထားပါသည်"
    bot.reply_to(message, f"💰 <b>{pkg_key} Movie(s) ဈေးနှုန်း</b> ကို <b>{html.escape(new_price)}</b> သို့ ပြောင်းလဲပြီးပါပြီ!\n{status}", parse_mode="HTML")

@bot.message_handler(commands=['addlink', 'setlink'])
def add_package_link(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = message.text.split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit():
        bot.reply_to(
            message,
            "⚠️ ဥပမာ -\n<code>/addlink 10 https://t.me/+xxxxx</code>\nသို့မဟုတ် နာမည်ပါ ထည့်လိုပါက -\n<code>/addlink 10 Channel 1 | https://t.me/+xxxxx</code>",
            parse_mode="HTML"
        )
        return
    pkg_key = parts[1]
    rest = parts[2].strip()
    if "|" in rest:
        name_part, url_part = rest.split("|", 1)
        link_name = name_part.strip()
        link_url = url_part.strip()
    else:
        link_name = ""
        link_url = rest

    if pkg_key not in db_data["packages"]:
        label = "1 Movie" if pkg_key == "1" else f"{pkg_key} Movies"
        db_data["packages"][pkg_key] = {
            "label": label,
            "price": "မသတ်မှတ်ရသေးပါ",
            "links": [],
            "discount": (pkg_key != "1")
        }
    db_data["packages"][pkg_key]["links"].append({"name": link_name, "url": link_url})
    saved = save_db()
    status = "✅ Database ထဲ သိမ်းပြီးပါပြီ!" if saved else "✅ ယာယီသိမ်းထားပါသည်"
    label = db_data["packages"][pkg_key]["label"]
    count = len(db_data["packages"][pkg_key]["links"])
    bot.reply_to(
        message,
        f"🔗 <b>{label}</b> ထဲသို့ Link နံပါတ် ({count}) ထည့်သွင်းပြီးပါပြီ!\n"
        f"{html.escape(link_name) + ' - ' if link_name else ''}{link_url}\n{status}",
        parse_mode="HTML",
        disable_web_page_preview=True
    )

@bot.message_handler(commands=['dellink'])
def delete_package_link(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = message.text.split()
    if len(parts) < 3 or parts[1] not in db_data["packages"] or not parts[2].isdigit():
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/dellink 10 1</code>", parse_mode="HTML")
        return
    pkg_key = parts[1]
    idx = int(parts[2]) - 1
    links = db_data["packages"][pkg_key].get("links", [])
    if 0 <= idx < len(links):
        removed = links.pop(idx)
        save_db()
        bot.reply_to(message, f"🗑 <b>{db_data['packages'][pkg_key]['label']}</b> မှ Link ({idx+1}) ကို ဖျက်ပြီးပါပြီ။\n({removed['url']})", parse_mode="HTML", disable_web_page_preview=True)
    else:
        bot.reply_to(message, "❌ အဲဒီ Link နံပါတ် မရှိပါ။ /settings နဲ့ ပြန်စစ်ပါ။")

@bot.message_handler(commands=['delpkg'])
def delete_package(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    parts = message.text.split()
    if len(parts) < 2 or parts[1] not in db_data["packages"]:
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/delpkg 30</code>", parse_mode="HTML")
        return
    pkg_key = parts[1]
    label = db_data["packages"][pkg_key].get("label", f"{pkg_key} Movies")
    del db_data["packages"][pkg_key]
    save_db()
    bot.reply_to(message, f"🗑 <b>{label}</b> ကို ဖျက်ပြီးပါပြီ။", parse_mode="HTML")

@bot.message_handler(commands=['settings', 'links'])
def show_settings(message):
    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        return
    load_db()
    lines = []
    for k in get_sorted_pkg_keys():
        pkg = db_data["packages"][k]
        icon = get_package_icon(k)
        label = pkg.get("label", f"{k} Movies")
        p = pkg.get("price", "")
        links = pkg.get("links", [])
        if not links:
            lines.append(f"{icon} <b>{label}:</b> {p}\n  🔗 Link မထည့်ရသေးပါ")
        else:
            link_strs = []
            for i, item in enumerate(links, 1):
                nm = f" ({html.escape(item['name'])})" if item.get("name") else ""
                link_strs.append(f"  {i}. 🔗{nm} {item['url']}")
            lines.append(f"{icon} <b>{label}:</b> {p}\n" + "\n".join(link_strs))
    photo_status = "✅ ထည့်ထားပြီး" if db_data.get("pay_photo") else "❌ မထည့်ရသေးပါ (/setpayphoto)"
    bot.reply_to(
        message,
        f"⚙️ <b>လက်ရှိ Setting များ</b>\n"
        f"🖼 Payment Logo/QR ပုံ: {photo_status}\n\n"
        f"{build_payment_block()}\n\n"
        f"━━━━━━━━━━━━━━\n\n" + "\n\n".join(lines),
        parse_mode="HTML",
        disable_web_page_preview=True
    )

@bot.message_handler(commands=['today'])
def show_today_members(message):
    if not ADMIN_ID or str(message.chat.id) == str(ADMIN_ID):
        today_str = str(date.today())
        members = daily_members_log.get(today_str, set())
        if not members:
            bot.reply_to(message, f"📅 ယနေ့ ({today_str}) ဝင်ရောက်လာသူ မရှိသေးပါ။")
        else:
            member_list = "\n".join([f"• {name}" for name in members])
            bot.reply_to(message, f"📅 <b>ယနေ့ ({today_str}) ဝင်ရောက်လာသူများ ({len(members)} ဦး):</b>\n\n{member_list}", parse_mode="HTML")

# ----------------------------------------------------
# ၆။ Callback ခလုတ်များ
# ----------------------------------------------------
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    data = call.data

    if data == "show_payment":
        bot.answer_callback_query(call.id, "💳 ငွေလွှဲအကောင့်များ")
        load_db()
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🔙 ဈေးနှုန်း Menu ပြန်ကြည့်ရန်", callback_data="back_main"))
        pay_text = (
            f"✨ <b>VIP PAYMENT INFORMATION</b> ✨\n\n"
            f"{build_payment_block()}\n\n"
            f"🧾 <i>ငွေလွှဲပြီးပါက ငွေလွှဲပြေစာ (Payment Slip) ကို ဒီ Bot ဆီ တိုက်ရိုက်ပေးပို့ပေးပါဗျ 🙏</i>"
        )
        if db_data.get("pay_photo"):
            try:
                bot.send_photo(
                    call.message.chat.id,
                    db_data["pay_photo"],
                    caption=pay_text,
                    parse_mode="HTML",
                    reply_markup=markup
                )
                return
            except Exception as e:
                print(f"Send pay photo error: {e}", flush=True)
        bot.send_message(call.message.chat.id, pay_text, parse_mode="HTML", reply_markup=markup)
        return

    if data == "back_main":
        bot.answer_callback_query(call.id)
        load_db()
        bot.send_message(
            call.message.chat.id,
            build_price_list_message(call.from_user),
            parse_mode="HTML",
            reply_markup=get_main_buttons(),
            disable_web_page_preview=True
        )
        return

    if data.startswith("pkg_"):
        pkg_key = data.split("_", 1)[1]
        bot.answer_callback_query(call.id)
        load_db()
        if pkg_key not in db_data["packages"]:
            return
        pkg = db_data["packages"][pkg_key]
        icon = get_package_icon(pkg_key)
        label = pkg.get("label", f"{pkg_key} Movies")
        price = pkg.get("price", "")
        links = pkg.get("links", [])
        has_discount = pkg.get("discount", pkg_key != "1")

        if not links:
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton("💬 Admin ဆီ တိုက်ရိုက်မေးရန်", url=f"https://t.me/{CONTACT_1.lstrip('@')}"))
            bot.send_message(
                call.message.chat.id,
                f"<blockquote>{icon} <b>{html.escape(label)}</b>\n"
                f"💰 <b>ကျသင့်ငွေ:</b> {html.escape(price)}</blockquote>\n\n"
                f"⏳ <b>{html.escape(label)} Channel Link</b> ကို မကြာမီ ထပ်မံထည့်သွင်းပေးပါမည်။\n\n"
                f"{build_contact_block()}",
                parse_mode="HTML",
                reply_markup=markup
            )
            return

        markup = InlineKeyboardMarkup(row_width=1)
        link_lines = []
        for i, item in enumerate(links, 1):
            url = item["url"]
            nm = item.get("name") or (f"Channel {i}" if len(links) > 1 else label)
            link_lines.append(f"🔗 <b>{html.escape(nm)}:</b> {url}")
            if url.startswith("http"):
                btn_text = f"🍿 {nm} ဝင်ကြည့်ရန် ▸" if pkg_key == "1" else f"🚀 {nm} Join Request ရန် ▸"
                markup.add(InlineKeyboardButton(btn_text, url=url))
        markup.add(InlineKeyboardButton("🔙 Menu ပြန်သွားရန်", callback_data="back_main"))

        links_block = "\n".join(link_lines)
        payment_block = build_payment_block()

        if pkg_key == "1":
            msg_text = (
                f"<blockquote>{icon} <b>1 Movie ဇာတ်ကားစာရင်း (Catalog)</b>\n"
                f"💰 <b>ဈေးနှုန်း:</b> {html.escape(price)} (အထူးကား 2,000 Ks)</blockquote>\n\n"
                f"📌 <b>ကြည့်ရှုပုံအဆင့်ဆင့် -</b>\n"
                f"1️⃣ အောက်ပါ Link မှတစ်ဆင့် ဇာတ်ကားစာရင်း Channel ထဲ ဝင်ကြည့်ပါ။\n"
                f"2️⃣ မိမိကြည့်လိုသော ဇာတ်ကား Link ကို နှိပ်ပြီး <b>Join Request</b> ပို့ထားပါ။\n"
                f"3️⃣ ငွေလွှဲပြီး <b>Payment Slip (SS)</b> ကို ဒီ Bot ဆီ ပို့ပေးပါဗျ ✨\n\n"
                f"<blockquote>📢 <b>Catalog Channel Links</b>\n{links_block}</blockquote>\n\n"
                f"{payment_block}"
            )
        else:
            discount_note = "\n🎁 <i>Old Member 50% Discount ရရှိပါမည် ✨</i>" if has_discount else ""
            msg_text = (
                f"<blockquote>{icon} <b>Package: {html.escape(label)}</b>\n"
                f"💰 <b>ကျသင့်ငွေ:</b> {html.escape(price)}{discount_note}</blockquote>\n\n"
                f"{payment_block}\n\n"
                f"<blockquote>📢 <b>Join Request ပို့ထားရန် Channel Links</b>\n{links_block}</blockquote>\n\n"
                f"🧾 <i>ငွေလွှဲပြီးပါက <b>Payment Slip (SS)</b> ကို ဒီ Bot ဆီ ပို့ပေးပါဗျ 🙏</i>"
            )

        bot.send_message(
            call.message.chat.id,
            msg_text,
            parse_mode="HTML",
            reply_markup=markup,
            disable_web_page_preview=True
        )
        return

    if not ADMIN_ID or str(call.message.chat.id) != str(ADMIN_ID):
        return

    if data.startswith("jr_acc_"):
        parts = data.split("_")
        chat_id, target_id = int(parts[2]), int(parts[3])
        try:
            bot.approve_chat_join_request(chat_id, target_id)
            try:
                send_with_effect(
                    target_id,
                    "🎉✨ <b>ဂုဏ်ယူပါတယ်ခင်ဗျာ!</b> ✨🎉\n\n"
                    "<blockquote>✅ လူကြီးမင်း၏ VIP Channel Join Request ကို Admin မှ လက်ခံ (Accept) ပေးလိုက်ပါပြီ။\n"
                    "🍿 ဝင်ရောက်ကြည့်ရှုနိုင်ပါပြီဗျ 🙏</blockquote>",
                    effect_id=EFFECT_PARTY,
                    parse_mode="HTML"
                )
            except Exception:
                pass
            bot.answer_callback_query(call.id, "✅ Channel ထဲ လက်ခံပြီးပါပြီ!")
            bot.edit_message_text(call.message.text + "\n\n✅ [Admin မှ Channel ထဲ လက်ခံပြီးပါပြီ]", chat_id=call.message.chat.id, message_id=call.message.message_id)
        except Exception as e:
            bot.answer_callback_query(call.id, f"Accept မရပါ: {e}", show_alert=True)
        return

    if data.startswith("jr_dec_"):
        parts = data.split("_")
        chat_id, target_id = int(parts[2]), int(parts[3])
        try:
            bot.decline_chat_join_request(chat_id, target_id)
            try:
                bot.send_message(
                    target_id,
                    "⚠️ <b>Admin မှ အကြောင်းကြားစာ</b>\n\n"
                    "လူကြီးမင်း၏ Channel Join Request ကို ငြင်းပယ်ထားပါသည်။ ငွေလွှဲပြေစာ (Payment Slip) ပေးပို့ပြီးမှ ပြန်လည် Join Request နှိပ်ပေးပါခင်ဗျာ 🙏",
                    parse_mode="HTML"
                )
            except Exception:
                pass
            bot.answer_callback_query(call.id, "❌ ငြင်းပယ်ပြီးပါပြီ!")
            bot.edit_message_text(call.message.text + "\n\n❌ [Admin မှ ငြင်းပယ်ပြီးပါပြီ]", chat_id=call.message.chat.id, message_id=call.message.message_id)
        except Exception as e:
            bot.answer_callback_query(call.id, f"Decline မရပါ: {e}", show_alert=True)
        return

    if data.startswith("approve_"):
        target_id = int(data.split("_")[1])
        try:
            send_with_effect(
                target_id,
                "🎉✨ <b>ဂုဏ်ယူပါတယ်ခင်ဗျာ!</b> ✨🎉\n\n"
                "<blockquote>✅ လူကြီးမင်း၏ Payment Slip ကို Admin မှ စစ်ဆေးအတည်ပြုပြီးပါပြီ။\n"
                "📢 မိမိရွေးချယ်ထားသော Package / ဇာတ်ကား Link တွင် Join Request နှိပ်ထားပေးပါဗျ 🙏</blockquote>",
                effect_id=EFFECT_PARTY,
                parse_mode="HTML"
            )
            bot.answer_callback_query(call.id, "✅ Approve စာပို့ပြီးပါပြီ!")
            bot.edit_message_text(call.message.text + "\n\n✅ [Admin မှ Approve စာပို့ပြီးပါပြီ]", chat_id=call.message.chat.id, message_id=call.message.message_id)
        except Exception as e:
            bot.answer_callback_query(call.id, f"ပို့မရပါ: {e}", show_alert=True)

    elif data.startswith("reject_"):
        target_id = int(data.split("_")[1])
        try:
            bot.send_message(
                target_id,
                "⚠️ <b>Admin မှ အကြောင်းကြားစာ</b>\n\nလူကြီးမင်း ပေးပို့ထားသော Payment Slip ပုံမရှင်းလင်းပါသဖြင့် <b>ငွေလွှဲပြေစာ (Payment Slip)</b> ကို ပြန်လည်ပေးပို့ပေးပါခင်ဗျာ 🙏",
                parse_mode="HTML"
            )
            bot.answer_callback_query(call.id, "⚠️ ပြေစာပြန်ပို့ခိုင်းသည့်စာ ပို့ပြီးပါပြီ!")
            bot.edit_message_text(call.message.text + "\n\n⚠️ [Slip ပြန်ပို့ရန် အကြောင်းကြားပြီးပါပြီ]", chat_id=call.message.chat.id, message_id=call.message.message_id)
        except Exception as e:
            bot.answer_callback_query(call.id, f"ပို့မရပါ: {e}", show_alert=True)

# ----------------------------------------------------
# ၇။ /start နှင့် /help
# ----------------------------------------------------
@bot.message_handler(commands=['start', 'help'])
def send_welcome(message):
    try:
        bot.send_chat_action(message.chat.id, "typing")
    except Exception:
        pass
    load_db()
    user = message.from_user
    display_name = get_user_display(user)
    today_str = str(date.today())
    daily_members_log.setdefault(today_str, set()).add(display_name)

    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        bot.send_message(ADMIN_ID, f"🔔 <b>Customer အသစ် ({BOT_TAG})</b>\n👤 အမည်: {display_name}\n🆔 User ID: <code>{user.id}</code>", parse_mode="HTML")

    send_with_effect(
        message.chat.id,
        build_price_list_message(user),
        effect_id=EFFECT_PARTY,
        parse_mode="HTML",
        reply_markup=get_main_buttons(),
        disable_web_page_preview=True
    )

# ----------------------------------------------------
# ၈။ Payment Photo ထည့်ခြင်း + Customer Slip လက်ခံခြင်း
# ----------------------------------------------------
@bot.message_handler(content_types=['photo', 'document'])
def handle_media(message):
    user = message.from_user
    display_name = get_user_display(user)
    raw_caption = (message.caption or "").strip()

    # KPay / Wave Pay Logo + QR ပုံ သိမ်းရန် (/setpayphoto)
    if raw_caption.startswith("/setpayphoto"):
        if not ADMIN_ID or str(message.chat.id) == str(ADMIN_ID):
            if not message.photo:
                bot.reply_to(message, "⚠️ ဓာတ်ပုံ (Photo) အဖြစ် ပို့ပေးပါ။")
                return
            db_data["pay_photo"] = message.photo[-1].file_id
            saved = save_db()
            status = "✅ Database ထဲ သိမ်းပြီးပါပြီ!" if saved else "✅ ယာယီသိမ်းထားပါသည်"
            bot.reply_to(message, f"🖼 <b>KPay / Wave Pay Logo ပုံ</b> ကို သတ်မှတ်ပြီးပါပြီ!\nCustomer များ <b>💳 ငွေလွှဲအကောင့်</b> နှိပ်တိုင်း ဒီပုံပေါ်ပါမည်။\n{status}", parse_mode="HTML")
            return

    caption = html.escape(raw_caption) if raw_caption else "မှတ်ချက်စာသား မပါပါ"

    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        info_text = (
            f"🧾 <b>Payment Slip အသစ်!</b> ({BOT_TAG})\n"
            f"👤 ပေးပို့သူ: {display_name}\n"
            f"🆔 User ID: <code>{user.id}</code>\n"
            f"📝 မှတ်ချက်: {caption}\n\n"
            f"💡 <i>(ဤစာကို Reply ထောက်ပြီး Customer ဆီ စာပြန်နိုင်ပါသည်)</i>"
        )
        bot.forward_message(ADMIN_ID, message.chat.id, message.message_id)
        bot.send_message(ADMIN_ID, info_text, parse_mode="HTML", reply_markup=get_admin_action_buttons(user.id))

    send_with_effect(
        message.chat.id,
        f"✨ ကျေးဇူးတင်ပါတယ် <b>{display_name}</b> ခင်ဗျာ 🙏\n\n"
        f"<blockquote>✅ လူကြီးမင်း ပေးပို့သော <b>ငွေလွှဲပြေစာ (Payment Slip)</b> ကို လက်ခံရရှိပြီး Admin ထံ ပေးပို့ထားပါသည်။\n"
        f"⚡ စစ်ဆေးပြီး မကြာမီ အကြောင်းပြန်ပေးပါမည်ဗျ။</blockquote>",
        effect_id=EFFECT_THUMBS,
        parse_mode="HTML",
        reply_markup=get_main_buttons(),
        disable_web_page_preview=True
    )

# ----------------------------------------------------
# ၉။ Customer စာပို့ခြင်းနှင့် Admin Reply
# ----------------------------------------------------
def extract_target_user_id(reply_msg):
    if reply_msg.forward_from:
        return reply_msg.forward_from.id
    text_to_search = reply_msg.text or reply_msg.caption or ""
    match = re.search(r"User ID:\s*(\d+)", text_to_search)
    return int(match.group(1)) if match else None

@bot.message_handler(func=lambda message: True)
def handle_message(message):
    user = message.from_user
    display_name = get_user_display(user)

    if ADMIN_ID and str(message.chat.id) == str(ADMIN_ID):
        if message.reply_to_message:
            target_id = extract_target_user_id(message.reply_to_message)
            if target_id:
                try:
                    bot.send_message(target_id, f"📩 <b>Admin မှ အကြောင်းကြားစာ -</b>\n\n{html.escape(message.text)}", parse_mode="HTML")
                    bot.reply_to(message, "✅ Customer ဆီသို့ စာပို့ပြီးပါပြီ။")
                    return
                except Exception as e:
                    bot.reply_to(message, f"❌ ပို့မရပါ: {e}")
                    return

    if ADMIN_ID and str(message.chat.id) != str(ADMIN_ID):
        info_text = (
            f"💬 <b>Customer စာအသစ်</b> ({BOT_TAG})\n"
            f"👤 ပေးပို့သူ: {display_name}\n"
            f"🆔 User ID: <code>{user.id}</code>\n"
            f"✉️ စာသား: {html.escape(message.text)}"
        )
        bot.send_message(ADMIN_ID, info_text, parse_mode="HTML")

    bot.reply_to(message, build_price_list_message(user), parse_mode="HTML", reply_markup=get_main_buttons(), disable_web_page_preview=True)

# ----------------------------------------------------
# ၁၀။ Bot စတင်ခြင်း
# ----------------------------------------------------
def start_bot_polling():
    load_db()
    while True:
        try:
            bot.remove_webhook()
            time.sleep(2)
            print(f"{BOT_TAG} Polling စတင်ပါပြီ...", flush=True)
            bot.polling(
                non_stop=True,
                interval=1,
                timeout=20,
                allowed_updates=["message", "callback_query", "chat_join_request"]
            )
        except Exception as e:
            print(f"Polling error (restarting in 5s): {e}", flush=True)
            time.sleep(5)

if __name__ == "__main__":
    print(f"{BOT_TAG} စတင်အလုပ်လုပ်နေပါပြီ...", flush=True)
    threading.Thread(target=keep_alive_ping, daemon=True).start()
    threading.Thread(target=start_bot_polling, daemon=True).start()
    run_web()
