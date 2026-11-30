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

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = os.environ.get("ADMIN_ID")
DB_CHANNEL_ID = os.environ.get("DB_CHANNEL_ID")  # Private Database Channel ID (-100xxxxxxxxxx)

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# ====================================================
# အခြေခံ အချက်အလက်များ
# ====================================================
KPAY_NUMBER = "09764199664"
KPAY_NAME = "Min Zayar Oo"
BOT_LINK = "http://t.me/translatemoviesken_bot"
BOT_TAG = "@translatemoviesken_bot"
CONTACT_1 = "@moon_translate25"
CONTACT_2 = "@beststoryken"

daily_members_log = {}
db_message_id = None

# Database Data (Package တစ်ခုချင်းစီမှာ Link အများကြီး သိမ်းနိုင်သည်)
db_data = {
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
    app.run(host="0.0.0.0", port=port)

def keep_alive_ping():
    while True:
        time.sleep(600)
        url = os.environ.get("RENDER_EXTERNAL_URL")
        if url:
            try:
                urllib.request.urlopen(url, timeout=10)
            except Exception as e:
                print(f"Ping error: {e}")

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
            if isinstance(loaded, dict) and "packages" in loaded:
                db_data["packages"] = normalize_packages(loaded["packages"])
                print(f"DB ဖတ်ပြီး: Packages ({len(db_data['packages'])} ခု)")
    except Exception as e:
        print(f"DB Load error: {e}")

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
        print(f"DB Save error: {e}")
        try:
            msg = bot.send_message(DB_CHANNEL_ID, json_text)
            bot.pin_chat_message(DB_CHANNEL_ID, msg.message_id, disable_notification=True)
            db_message_id = msg.message_id
            return True
        except Exception as e2:
            print(f"DB Fallback Save error: {e2}")
            return False

# ----------------------------------------------------
# ၃။ Customer Menu နှင့် Buttons
# ----------------------------------------------------
def get_user_display(user):
    full_name = f"{user.first_name or ''} {user.last_name or ''}".strip()
    safe_name = html.escape(full_name) if full_name else "Customer"
    if user.username:
        return f"{safe_name} (@{html.escape(user.username)})"
    return safe_name

def get_sorted_pkg_keys():
    return sorted(db_data["packages"].keys(), key=lambda x: int(x) if x.isdigit() else 9999)

def get_main_buttons():
    markup = InlineKeyboardMarkup(row_width=1)
    for k in get_sorted_pkg_keys():
        pkg = db_data["packages"][k]
        label = pkg.get("label", f"{k} Movies")
        price = pkg.get("price", "")
        markup.add(InlineKeyboardButton(f"🎥 {label} – {price}", callback_data=f"pkg_{k}"))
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
        label = html.escape(pkg.get("label", f"{k} Movies"))
        price = html.escape(pkg.get("price", ""))
        pkg_lines.append(f"🎥 {label} – <b>{price}</b>")
    price_block = "\n".join(pkg_lines)

    return (
        f"မင်္ဂလာပါ <b>{display_name}</b> ခင်ဗျာ 🙏\n\n"
        f"🎬 <b>VIP MEMBER PRICE LIST</b> 🎬\n\n"
        f"📌 <b>VIP ဇာတ်ကားဈေးနှုန်းများ</b>\n"
        f"{price_block}\n\n"
        f"📍 <b>မှတ်ချက်</b>\n"
        f"အထူးဇာတ်ကားအချို့သည် <b>2,000 Ks</b> ကျသင့်နိုင်ပါသည်။\n\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"🎁 <b>OLD MEMBER SPECIAL DISCOUNT</b>\n"
        f"မန်ဘာအဟောင်းများအတွက် အထူးလျှော့ဈေးအစီအစဉ် ရှိပါသည်။ ❤️\n"
        f"✨ <b>10 Movies, 20 Movies နှင့် နောက်ပိုင်း Package များအားလုံး</b> ဝယ်ယူပါက <b>50% Discount</b> ရရှိပါမည်။\n\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"💳 <b>KPay ငွေလွှဲရန်</b>\n"
        f"📱 KPay Number – <code>{KPAY_NUMBER}</code>\n"
        f"👤 Account Name – <b>{KPAY_NAME}</b>\n\n"
        f"⚠️ <b>အရေးကြီးအသိပေးချက်</b>\n"
        f"ငွေလွှဲပြီးပါက <b>ငွေလွှဲပြေစာ (Payment Slip)</b> ကို မဖြစ်မနေ ပေးပို့ပေးရန် လိုအပ်ပါသည်။\n\n"
        f"📩 <b>ဆက်သွယ်ရန်</b>\n"
        f"• {CONTACT_1}\n"
        f"• {CONTACT_2}\n"
        f"• {BOT_LINK}"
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
        bot.send_message(
            user.id,
            f"မင်္ဂလာပါ <b>{display_name}</b> ခင်ဗျာ 🙏\n\n"
            f"📢 <b>{channel_title}</b> သို့ Join Request ပေးပို့ထားတာကို တွေ့ရှိရပါသည်။\n\n"
            f"VIP ဝင်ရောက်ရန် အောက်ပါ KPay သို့ ငွေလွှဲပြီး <b>ငွေလွှဲပြေစာ (Payment Slip)</b> ကို ဒီ Bot ဆီ ပေးပို့ပေးပါဗျ။ Admin မှ စစ်ဆေးပြီး ချက်ချင်း လက်ခံ (Accept) ပေးပါမည်။\n\n"
            f"💳 <b>KPay ငွေလွှဲရန်</b>\n"
            f"📱 KPay Number – <code>{KPAY_NUMBER}</code>\n"
            f"👤 Account Name – <b>{KPAY_NAME}</b>\n\n"
            f"📩 <b>ဆက်သွယ်ရန်:</b> {CONTACT_1} / {CONTACT_2}",
            parse_mode="HTML",
            reply_markup=get_main_buttons()
        )
    except Exception as e:
        print(f"Join request DM error: {e}")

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
            print(f"Admin notify error: {e}")

# ----------------------------------------------------
# ၅။ Admin Commands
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
        f"⚙️ <b>Admin Command များ -</b>\n"
        f"1️⃣ <b>Channel Link ထပ်တိုးရန် (၂ ခု၊ ၃ ခု ထည့်နိုင်သည်):</b>\n"
        f"   <code>/addlink 1 https://t.me/+xxxxx</code>\n"
        f"   <code>/addlink 10 Channel 1 | https://t.me/+xxxxx</code>\n"
        f"   <code>/addlink 10 Channel 2 | https://t.me/+yyyyy</code>\n\n"
        f"2️⃣ <b>Link ဖျက်ရန်:</b>\n"
        f"   <code>/dellink 10 1</code> (10 Movies ရဲ့ Link နံပါတ် ၁ ကို ဖျက်ရန်)\n\n"
        f"3️⃣ <b>ဈေးနှုန်းပြင် / Package အသစ်တိုးရန်:</b>\n"
        f"   <code>/setprice 1 1,000 Ks</code>\n"
        f"   <code>/setprice 40 10,000 Ks</code>\n\n"
        f"4️⃣ <b>စစ်ဆေး/ဖျက်ရန်:</b>\n"
        f"   • /settings - လက်ရှိဈေးနှင့် Link အားလုံး ကြည့်ရန်\n"
        f"   • /delpkg 30 - 30 Movies Package ဖျက်ရန်\n"
        f"   • /today - ယနေ့ ဝင်ရောက်လာသူများ ကြည့်ရန်",
        parse_mode="HTML"
    )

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
    status = "✅ Database ထဲ သိမ်းပြီးပါပြီ!" if saved else "⚠️ ယာယီသိမ်းထားပါသည် (DB_CHANNEL_ID စစ်ပါ)"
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
    status = "✅ Database ထဲ သိမ်းပြီးပါပြီ!" if saved else "⚠️ ယာယီသိမ်းထားပါသည် (DB_CHANNEL_ID စစ်ပါ)"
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
        bot.reply_to(message, "⚠️ ဥပမာ - <code>/dellink 10 1</code> (10 Movies ရဲ့ Link နံပါတ် ၁ ကို ဖျက်ရန်)", parse_mode="HTML")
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
        label = pkg.get("label", f"{k} Movies")
        p = pkg.get("price", "")
        links = pkg.get("links", [])
        if not links:
            lines.append(f"• <b>{label}:</b> {p}\n  🔗 Link မထည့်ရသေးပါ")
        else:
            link_strs = []
