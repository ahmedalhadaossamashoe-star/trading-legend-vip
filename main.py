# -*- coding: utf-8 -*-
import os
import io
import time
import json
import math
import sqlite3
import datetime
import threading
import requests
from concurrent.futures import ThreadPoolExecutor

BRAND = "👑 Trading Legend Bot VIP 👑"
VERSION = "👑 V26 PRO (15m) Strong Candle 👑"
TAG = "👑"
TOKEN = os.environ.get("TOKEN", "")
CHAT_ID = "6178241932"
ADMIN_ID = "6178241932"
UPGRADE_LINK = "https://t.me/TradingLegendBot20"
AFFILIATE_LINK = "https://pocket-friends.co/r/ltklvl5rgy"
AFFILIATE_CODE = "FRIENDLTKLVL5RGY"
BASE_URL = "https://api.telegram.org/bot" + TOKEN
try:
    me = requests.get(BASE_URL + "/getMe", timeout=10).json()
    print("BOT USERNAME:", me.get("result", {}).get("username"), flush=True)
    print("deleteWebhook:", requests.get(BASE_URL + "/deleteWebhook", params={"drop_pending_updates": "true"}, timeout=10).json(), flush=True)
except Exception as e:
    print("getMe error:", e, flush=True)
IMAGE_PATH = "logo.jpg"
IMAGE_BYTES = None
UPGRADE_IMAGE_PATH = "vip.jpg"
UPGRADE_IMAGE_BYTES = None
PAYOUT = 0.85

PAIRS = [
    "EUR-USD", "GBP-USD", "USD-JPY", "AUD-USD",
    "USD-CAD", "EUR-JPY", "GBP-JPY", "NZD-USD",
    "Gold", "Silver", "Brent Oil", "Natural Gas",
    "S&P 500", "Dow Jones", "DAX", "FTSE 100",
    "BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD",
    "EUR-USD OTC", "GBP-USD OTC", "Gold OTC",
    "USD-JPY OTC", "AUD-CAD OTC",
]

SYMBOLS = {
    "Gold": "GC=F", "Silver": "SI=F",
    "Brent Oil": "BZ=F", "Natural Gas": "NG=F",
    "S&P 500": "^GSPC", "Dow Jones": "^DJI",
    "DAX": "^GDAXI", "FTSE 100": "^FTSE",
    "BTC-USD": "BTC-USD", "ETH-USD": "ETH-USD",
    "SOL-USD": "SOL-USD", "XRP-USD": "XRP-USD",
    "EUR-USD OTC": "EURUSD=X", "GBP-USD OTC": "GBPUSD=X",
    "Gold OTC": "GC=F", "USD-JPY OTC": "USDJPY=X",
    "AUD-CAD OTC": "AUDCAD=X",
}

http_tg = requests.Session()
http_price = requests.Session()
db = sqlite3.connect("legend_v26.db", check_same_thread=False)
db.execute("CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY AUTOINCREMENT,pair TEXT,direction TEXT,stake REAL,result TEXT,profit REAL,date_str TEXT,timestamp INTEGER,chat_id TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS users (chat_id TEXT PRIMARY KEY, uid TEXT, approved INTEGER DEFAULT 0)")
db.execute("CREATE TABLE IF NOT EXISTS pending (chat_id TEXT PRIMARY KEY, uid TEXT, username TEXT, timestamp INTEGER)")
db.commit()
db_lock = threading.Lock()
state_lock = threading.Lock()

def load_setting(key, default):
    with db_lock:
        row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else str(default)

def save_setting(key, value):
    with db_lock:
        db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
        db.commit()

CONFIG = {}
CONFIG["active"] = load_setting("active", "1") == "1"
CONFIG["capital"] = float(load_setting("capital", "100.0"))
CONFIG["risk_pct"] = float(load_setting("risk_pct", "1.0"))
CONFIG["max_consecutive_losses"] = 2
CONFIG["awaiting_capital"] = False
CONFIG["awaiting_capital_for"] = ""

prices = {}
candles_15m = {}
active_trades = 0
MAX_CONCURRENT_TRADES = 1
consecutive_losses = 0
pair_cooldown_until = {}

def load_image():
    global IMAGE_BYTES, UPGRADE_IMAGE_BYTES
    for path, name in [(IMAGE_PATH, "logo"), (UPGRADE_IMAGE_PATH, "vip")]:
        try:
            if os.path.exists(path):
                with open(path, "rb") as f:
                    data = f.read()
                if name == "logo":
                    IMAGE_BYTES = data
                else:
                    UPGRADE_IMAGE_BYTES = data
        except Exception:
            pass

def get_user_capital(chat_id):
    if str(chat_id) == str(ADMIN_ID):
        return CONFIG["capital"]
    with db_lock:
        row = db.execute("SELECT value FROM settings WHERE key=?", (f"capital_{chat_id}",)).fetchone()
    return float(row[0]) if row else 100.0

def save_user_capital(chat_id, new_cap):
    if str(chat_id) == str(ADMIN_ID):
        CONFIG["capital"] = round(new_cap, 2)
        save_setting("capital", CONFIG["capital"])
    else:
        save_setting(f"capital_{chat_id}", round(new_cap, 2))

def get_user_stake(chat_id):
    return round(get_user_capital(chat_id) * 0.01, 2)

def main_menu_keyboard():
    status_btn = "🔴 إيقاف البوت يدوياً" if CONFIG["active"] else "🟢 تشغيل البوت"
    return {"keyboard": [[{"text": "👑 الترقية"}], [{"text": status_btn}], [{"text": "💰 تعديل رأس المال"}], [{"text": "📅 تقرير اليوم"}, {"text": "📆 التقرير الأسبوعي"}], [{"text": "📊 تقرير الشهر"}], [{"text": "🔄 تصفير عداد الخسائر"}], [{"text": "🔽 إخفاء اللوحة"}]], "resize_keyboard": True, "is_persistent": True}

def member_menu_keyboard():
    return {"keyboard": [[{"text": "👑 الترقية"}], [{"text": "💰 رأس مالي"}], [{"text": "📅 تقرير اليوم"}, {"text": "📆 التقرير الأسبوعي"}], [{"text": "📊 تقرير الشهر"}], [{"text": "🔽 إخفاء اللوحة"}]], "resize_keyboard": True, "is_persistent": True}

def get_menu_for(chat_id):
    return main_menu_keyboard() if str(chat_id) == str(ADMIN_ID) else member_menu_keyboard()

def hide_keyboard():
    return {"remove_keyboard": True}

def affiliate_keyboard():
    return {"inline_keyboard": [
        [{"text": "👑 الترقية / تجديد الاشتراك", "url": UPGRADE_LINK}],
        [{"text": "🔗 Join VIP REGISTER HERE", "url": AFFILIATE_LINK}],
    ]}

def affiliate_text():
    return f'\n\n🔗 <a href="{AFFILIATE_LINK}">Join VIP REGISTER HERE</a>\nCODE: ({AFFILIATE_CODE}) Deposit Bonus'

def is_approved(chat_id):
    if str(chat_id) == str(ADMIN_ID):
        return True
    with db_lock:
        row = db.execute("SELECT approved FROM users WHERE chat_id=?", (str(chat_id),)).fetchone()
        return bool(row and row[0] == 1)

def send_tg(text, chat_id=None, reply_markup=None):
    try:
        payload = {"chat_id": str(chat_id or CHAT_ID), "text": text, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return http_tg.post(BASE_URL + "/sendMessage", json=payload, timeout=15).status_code == 200
    except Exception:
        return False

def send_tg_thread(text, chat_id=None, reply_markup=None):
    threading.Thread(target=lambda: send_tg(text, chat_id, reply_markup), daemon=True).start()

def all_targets(chat_id=None):
    if chat_id:
        return {str(chat_id)}
    targets = {str(ADMIN_ID)}
    with db_lock:
        for r in db.execute("SELECT chat_id FROM users WHERE approved=1").fetchall():
            targets.add(str(r[0]))
    return targets

def send_signal(text, chat_id=None, reply_markup=None):
    targets = all_targets(chat_id)
    def do_send():
        for target in targets:
            sent = False
            for _ in range(3):
                try:
                    if IMAGE_BYTES and len(IMAGE_BYTES) > 1000:
                        data = {"chat_id": target, "caption": text, "parse_mode": "HTML"}
                        if reply_markup:
                            data["reply_markup"] = json.dumps(reply_markup)
                        r = http_tg.post(BASE_URL + "/sendPhoto", data=data, files={"photo": ("logo.jpg", io.BytesIO(IMAGE_BYTES), "image/jpeg")}, timeout=20)
                        if r.status_code == 200:
                            sent = True
                            break
                except Exception:
                    pass
                time.sleep(1)
            if not sent:
                send_tg(text, chat_id=target, reply_markup=reply_markup)
    threading.Thread(target=do_send, daemon=True).start()

def send_result(text, chat_id=None):
    for target in all_targets(chat_id):
        for _ in range(3):
            if send_tg(text, chat_id=target):
                break
            time.sleep(2)

def send_upgrade(chat_id):
    text = (
        "👑 TRADING LEGEND VIP CLUB 👑\n"
        "━━━━━━━━━━━━━━━\n"
        "🔥 تعبت من الخسارة؟ وقتك تصير أسطورة 🔥\n\n"
        "📈 إشارات ذهب وعملات يومياً\n"
        "🤖 بوت تداول ذكي يشتغل عنك\n"
        "👥 نسخ صفقات المحترفين\n"
        "🎓 تعليم من الصفر للاحتراف\n"
        "💎 +2,450 عضو نشط معنا\n\n"
        "━━━━━━━━━━━━━━━\n"
        "🎁 ابدأ مجاناً مع البوت العادي:\n"
        "👉 https://t.me/trading_legend_2026_free_bot\n\n"
        "👑 للانضمام VIP والإشارات الذهبية:\n"
        "👉 https://t.me/trading_legend_signals_bot\n\n"
        "🌐 موقعنا الرسمي:\n"
        "👉 https://ahmedalhadaossamashoe-star.github.io/trading-legend-vip/\n\n"
        "📩 للاستفسار والدعم:\n"
        "👉 https://t.me/TradingLegendBot20\n"
        "━━━━━━━━━━━━━━━\n"
        "⚡ الأماكن محدودة، لا تفوت الفرصة ⚡\n"
        "👑 TRADING LEGEND 👑"
    )
    kb = {"inline_keyboard": [
        [{"text": "👑 الترقية", "url": UPGRADE_LINK}],
        [{"text": "🔗 REGISTER HERE", "url": AFFILIATE_LINK}],
    ]}
    if UPGRADE_IMAGE_BYTES and len(UPGRADE_IMAGE_BYTES) > 1000:
        for attempt in range(3):
            try:
                r = http_tg.post(BASE_URL + "/sendPhoto",
                    data={"chat_id": str(chat_id), "caption": text, "reply_markup": json.dumps(kb)},
                    files={"photo": ("vip.jpg", io.BytesIO(UPGRADE_IMAGE_BYTES), "image/jpeg")}, timeout=60)
                print("send_upgrade photo:", r.status_code, flush=True)
                if r.status_code == 200:
                    return
            except Exception as e:
                print("send_upgrade photo retry", attempt + 1, e, flush=True)
                time.sleep(2)
    send_tg(text, chat_id=chat_id, reply_markup=kb)

def get_report(days=1, chat_id=None):
    since = int(time.time()) - days * 86400
    with db_lock:
        if chat_id and str(chat_id) != str(ADMIN_ID):
            rows = db.execute("SELECT pair, result, profit FROM trades WHERE timestamp >= ? AND chat_id=?", (since, str(chat_id))).fetchall()
        else:
            rows = db.execute("SELECT pair, result, profit FROM trades WHERE timestamp >= ?", (since,)).fetchall()
    title = "📅 <b>تقرير اليوم</b>" if days == 1 else "📆 <b>التقرير الأسبوعي</b>" if days == 7 else "📊 <b>تقرير الشهر (30 يوماً)</b>"
    if not rows:
        return f"<b>{BRAND}</b>\n{title} {TAG}\n\nلا توجد صفقات.\n\n<b>{BRAND}</b>"
    w = sum(1 for r in rows if "ربح" in r[1])
    l = len(rows) - w
    net = round(sum(r[2] for r in rows), 2)
    wr = round(w / len(rows) * 100, 1)
    sg = "+" if net > 0 else ""
    my_cap = get_user_capital(chat_id or ADMIN_ID)
    return f"<b>{BRAND}</b>\n{title} {TAG}\n\n• الصفقات: <b>{len(rows)}</b> ({w} ربح / {l} خسارة)\n• النجاح: <b>{wr}%</b>\n• صافي الربح: <b>{sg}${net}</b>\n• رأس مالك: <b>${round(my_cap, 2)}</b>\n\n<b>{BRAND}</b>"

def handle_menu_text(txt, sender_id):
    global consecutive_losses
    is_admin = str(sender_id) == str(ADMIN_ID)
    if txt == "👑 الترقية":
        threading.Thread(target=send_upgrade, args=(sender_id,), daemon=True).start()
        return True
    if txt == "💰 رأس مالي":
        send_tg_thread(f"<b>{BRAND}</b>\n💰 <b>رأس مالك:</b> <code>${get_user_capital(sender_id)}</code>\n💵 <b>دخولك (1%):</b> <code>${get_user_stake(sender_id)}</code>\n\nأرسل رقم رأس مالك الجديد:", chat_id=sender_id, reply_markup=get_menu_for(sender_id))
        CONFIG["awaiting_capital"] = True
        CONFIG["awaiting_capital_for"] = str(sender_id)
        return True
    if txt == "🔽 إخفاء اللوحة":
        send_tg_thread(f"<b>{BRAND}</b>\n🔽 <b>تم إخفاء اللوحة، لإظهارها أرسل /start</b>", chat_id=sender_id, reply_markup=hide_keyboard())
        return True
    if txt in ["📅 تقرير اليوم", "📆 التقرير الأسبوعي", "📊 تقرير الشهر"]:
        days = 1 if "اليوم" in txt else 7 if "الأسبوعي" in txt else 30
        send_tg_thread(get_report(days, chat_id=sender_id), chat_id=sender_id, reply_markup=get_menu_for(sender_id))
        return True
    if not is_admin:
        return False
    if txt in ["🔴 إيقاف البوت يدوياً", "🟢 تشغيل البوت"]:
        CONFIG["active"] = not CONFIG["active"]
        save_setting("active", "1" if CONFIG["active"] else "0")
        msg = f"<b>{BRAND}</b>\n🟢 <b>تم التشغيل بنجاح</b> {TAG}" if CONFIG["active"] else f"<b>{BRAND}</b>\n🔴 <b>تم الإيقاف المؤقت</b>"
        send_tg_thread(msg, chat_id=sender_id, reply_markup=main_menu_keyboard())
        return True
    if txt == "💰 تعديل رأس المال":
        CONFIG["awaiting_capital"] = True
        CONFIG["awaiting_capital_for"] = str(sender_id)
        send_tg_thread(f"<b>{BRAND}</b>\n💰 <b>أرسل رقم رأس مالك الجديد بالدولار:</b>", chat_id=sender_id, reply_markup=main_menu_keyboard())
        return True
    if txt == "🔄 تصفير عداد الخسائر":
        consecutive_losses = 0
        pair_cooldown_until.clear()
        send_tg_thread(f"<b>{BRAND}</b>\n🔄 <b>تم تصفير عداد الخسائر وإعادة تفعيل جميع الأزواج</b>", chat_id=sender_id, reply_markup=main_menu_keyboard())
        return True
    return False

def telegram_listener():
    global IMAGE_BYTES, UPGRADE_IMAGE_BYTES
    offset = 0
    while True:
        try:
            r = http_tg.get(BASE_URL + "/getUpdates", params={"offset": offset, "timeout": 20}, timeout=25).json()
            if r.get("ok"):
                for u in r.get("result", []):
                    offset = u["update_id"] + 1
                    if "callback_query" in u:
                        cb = u["callback_query"]
                        data = cb.get("data", "")
                        http_tg.post(BASE_URL + "/answerCallbackQuery", json={"callback_query_id": cb["id"]}, timeout=5)
                        if data.startswith("approve_"):
                            uid_chat = data.split("_")[1]
                            with db_lock:
                                db.execute("UPDATE users SET approved=1 WHERE chat_id=?", (uid_chat,))
                                db.execute("DELETE FROM pending WHERE chat_id=?", (uid_chat,))
                                db.commit()
                            send_tg_thread(f"✅ <b>تم تفعيل العضو <code>{uid_chat}</code></b>", chat_id=ADMIN_ID)
                            send_tg_thread(f"<b>{BRAND}</b>\n\n🎉 <b>تم قبول عضويتك وتفعيل حسابك بنجاح!</b>\n\n<b>{BRAND}</b>", chat_id=uid_chat, reply_markup=member_menu_keyboard())
                        elif data.startswith("reject_"):
                            uid_chat = data.split("_")[1]
                            with db_lock:
                                db.execute("DELETE FROM pending WHERE chat_id=?", (uid_chat,))
                                db.commit()
                            send_tg_thread(f"❌ <b>تم رفض طلب العضو <code>{uid_chat}</code>.</b>", chat_id=ADMIN_ID)
                        continue
                    msg = u.get("message", {})
                    sender_id = str(msg.get("chat", {}).get("id", ""))
                    if not sender_id:
                        continue
                    txt = msg.get("text", "").strip()
                    username = msg.get("from", {}).get("username", "بدون_معرف")
                    if "photo" in msg and sender_id == str(ADMIN_ID):
                        caption = msg.get("caption", "")
                        fid = msg["photo"][-1]["file_id"]
                        info = http_tg.get(BASE_URL + "/getFile", params={"file_id": fid}, timeout=10).json()
                        if info.get("ok"):
                            path = info["result"]["file_path"]
                            img = http_tg.get("https://api.telegram.org/file/bot" + TOKEN + "/" + path, timeout=15).content
                            if "vip" in caption.lower() or "ترقية" in caption:
                                with open(UPGRADE_IMAGE_PATH, "wb") as f:
                                    f.write(img)
                                UPGRADE_IMAGE_BYTES = img
                                send_tg_thread(f"<b>{BRAND}</b>\n✅ <b>تم حفظ صورة الترقية!</b> {TAG}", chat_id=sender_id, reply_markup=main_menu_keyboard())
                            else:
                                with open(IMAGE_PATH, "wb") as f:
                                    f.write(img)
                                IMAGE_BYTES = img
                                send_tg_thread(f"<b>{BRAND}</b>\n✅ <b>تم حفظ صورتك الذهبية بنجاح!</b> {TAG}", chat_id=sender_id, reply_markup=main_menu_keyboard())
                        continue
                    if not txt:
                        continue
                    if not is_approved(sender_id):
                        if txt == "👑 الترقية":
                            threading.Thread(target=send_upgrade, args=(sender_id,), daemon=True).start()
                        elif txt.isdigit() and len(txt) >= 5:
                            with db_lock:
                                db.execute("INSERT OR REPLACE INTO users (chat_id, uid, approved) VALUES (?, ?, 0)", (sender_id, txt))
                                db.execute("INSERT OR REPLACE INTO pending (chat_id, uid, username, timestamp) VALUES (?, ?, ?, ?)", (sender_id, txt, username, int(time.time())))
                                db.commit()
                            send_tg_thread(f"<b>{BRAND}</b>\n\n⏳ <b>تم استلام رقم حسابك (UID: <code>{txt}</code>)</b>\nجاري المراجعة من الإدارة.", chat_id=sender_id)
                            admin_kb = {"inline_keyboard": [[{"text": "✅ قبول وتفعيل", "callback_data": f"approve_{sender_id}"}, {"text": "❌ رفض", "callback_data": f"reject_{sender_id}"}]]}
                            send_tg_thread(f"🔔 <b>طلب مشترك جديد</b>\n• الآيدي: <code>{sender_id}</code>\n• المعرف: @{username}\n• رقم <b>UID</b>: <code>{txt}</code>", chat_id=ADMIN_ID, reply_markup=admin_kb)
                        else:
                            send_tg_thread(f"<b>{BRAND}</b>\n\n🔒 <b>أرسل رقم حسابك (UID) بعد التسجيل عبر الرابط لتفعيل البوت:</b>{affiliate_text()}", chat_id=sender_id, reply_markup=affiliate_keyboard())
                        continue
                    if CONFIG["awaiting_capital"] and CONFIG["awaiting_capital_for"] == sender_id:
                        try:
                            nc = float(txt)
                            if nc > 0:
                                save_user_capital(sender_id, nc)
                                CONFIG["awaiting_capital"] = False
                                CONFIG["awaiting_capital_for"] = ""
                                send_tg_thread(f"<b>{BRAND}</b>\n✅ <b>تم تحديث رأس مالك:</b> <code>${round(nc, 2)}</code>\n💵 <b>دخولك (1%):</b> <code>${get_user_stake(sender_id)}</code>", chat_id=sender_id, reply_markup=get_menu_for(sender_id))
                            else:
                                send_tg_thread("⚠️ أدخل رقماً أكبر من الصفر.", chat_id=sender_id)
                        except Exception:
                            send_tg_thread("⚠️ يرجى إرسال أرقام فقط.", chat_id=sender_id)
                        continue
                    if handle_menu_text(txt, sender_id):
                        continue
                    if txt.lower() in ["/start", "/menu", "القائمة"]:
                        send_tg_thread(f"<b>{BRAND}</b>\n<b>{VERSION}</b>\n\n• رأس مالك: <code>${round(get_user_capital(sender_id), 2)}</code> | دخولك (1%): <code>${get_user_stake(sender_id)}</code>\n• الاستراتيجية: <b>بولينجر + RSI + شمعة قوية 60% / 70% (15m)</b>\n\n<b>{BRAND}</b>", chat_id=sender_id, reply_markup=get_menu_for(sender_id))
        except Exception:
            time.sleep(2)

def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return 50.0
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(-period, 0)]
    losses = [max(-(closes[i] - closes[i - 1]), 0.0) for i in range(-period, 0)]
    avg_g = sum(gains) / period
    avg_l = sum(losses) / period
    if avg_l == 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + (avg_g / avg_l)))

def calc_bollinger(closes, period=20, mult=2.0):
    if len(closes) < period:
        return closes[-1], closes[-1], closes[-1]
    window = closes[-period:]
    sma = sum(window) / period
    std = math.sqrt(sum((x - sma) ** 2 for x in window) / period)
    return sma + mult * std, sma, sma - mult * std

def is_forex_open():
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    wd = now_utc.weekday()
    if wd == 5:
        return False
    if wd == 6 and now_utc.hour < 22:
        return False
    if wd == 4 and now_utc.hour >= 22:
        return False
    return True

def fetch_one_forex_15m(sym):
    if not is_forex_open():
        return
    ticker = SYMBOLS.get(sym, sym.replace("-", "") + "=X")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(ticker, safe='')}?interval=15m&range=5d"
    try:
        res = http_price.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10).json()
        chart = res["chart"]["result"][0]
        quote = chart["indicators"]["quote"][0]
        parsed = []
        for t, o, h, l, c in zip(chart["timestamp"], quote["open"], quote["high"], quote["low"], quote["close"]):
            if o is not None and h is not None and l is not None and c is not None:
                parsed.append((int(t), float(o), float(h), float(l), float(c)))
        if len(parsed) >= 60:
            candles_15m[sym] = parsed[-80:]
            prices[sym] = parsed[-1][4]
        time.sleep(0.3)
    except Exception:
        pass

def fetch_candles_loop():
    with ThreadPoolExecutor(max_workers=6) as ex:
        while True:
            if not CONFIG["active"] or not is_forex_open():
                time.sleep(10)
                continue
            list(ex.map(fetch_one_forex_15m, PAIRS))
            time.sleep(20)

def evaluate_15m_strategy(sym):
    if pair_cooldown_until.get(sym, 0) > time.time():
        return None
    c15 = candles_15m.get(sym, [])
    if len(c15) < 60:
        return None
    closed = c15[:-1]
    candle_ts, last_o, last_h, last_l, last_c = closed[-1]
    closes_last = [x[4] for x in closed]
    bb_up, _, bb_low = calc_bollinger(closes_last, 20, 2.0)
    rsi_last = calc_rsi(closes_last, 14)
    rng = last_h - last_l
    strength = abs(last_c - last_o) / rng * 100 if rng > 0 else 0
    if strength < 60:
        return None
    label = "🔥 قوية" if strength >= 70 else "📍 عادية"
    entry_time = candle_ts + 900
    if last_l <= bb_low and rsi_last <= 30 and last_c > last_o:
        return ("صعود 🟢 (CALL)", f"بولينجر + RSI ({round(rsi_last, 1)}) | شمعة {round(strength, 1)}% {label}", strength, entry_time)
    if last_h >= bb_up and rsi_last >= 70 and last_c < last_o:
        return ("هبوط 🔴 (PUT)", f"بولينجر + RSI ({round(rsi_last, 1)}) | شمعة {round(strength, 1)}% {label}", strength, entry_time)
    return None

def live_analysis_loop():
    while True:
        try:
            if CONFIG["active"] and is_forex_open():
                print("\n🔎 تحليل مباشر", datetime.datetime.now().strftime("%H:%M:%S"), flush=True)
                found = False
                for sym in PAIRS:
                    c15 = candles_15m.get(sym, [])
                    if len(c15) < 60:
                        continue
                    _, o, h, l, c = c15[-1]
                    closes = [x[4] for x in c15]
                    bb_up, _, bb_low = calc_bollinger(closes, 20, 2.0)
                    r = calc_rsi(closes, 14)
                    rng = h - l
                    strength = abs(c - o) / rng * 100 if rng > 0 else 0
                    if l <= bb_low and r <= 35:
                        print(sym, "قريب CALL | RSI:", round(r, 1), "| قوة:", round(strength, 1), "%", flush=True)
                        found = True
                    elif h >= bb_up and r >= 65:
                        print(sym, "قريب PUT | RSI:", round(r, 1), "| قوة:", round(strength, 1), "%", flush=True)
                        found = True
                if not found:
                    print("لا إشارة قريبة، جاري المراقبة...", flush=True)
            time.sleep(60)
        except Exception:
            time.sleep(20)

def track_trade_multi_user(sym, sig, ep, entry_time):
    global active_trades, consecutive_losses
    try:
        expiry = entry_time + 900
        wait = expiry + 5 - int(time.time())
        if wait > 0:
            time.sleep(wait)
        entry_open = None
        entry_close = None
        for _ in range(6):
            fetch_one_forex_15m(sym)
            for candle in candles_15m.get(sym, []):
                if candle[0] == entry_time:
                    entry_open = candle[1]
                    entry_close = candle[4]
            if entry_open is not None:
                break
            time.sleep(10)
        if entry_open is None:
            entry_open = ep
            entry_close = prices.get(sym, ep)
        win = (entry_close > entry_open and "صعود" in sig) or (entry_close < entry_open and "هبوط" in sig)
        with state_lock:
            if win:
                res = "ربح ✅"
                consecutive_losses = 0
            else:
                res = "خسارة ❌"
                consecutive_losses += 1
                pair_cooldown_until[sym] = time.time() + 3600
            for tid in all_targets():
                u_cap = get_user_capital(tid)
                u_stake = get_user_stake(tid)
                u_prof = round(u_stake * PAYOUT, 2) if win else -u_stake
                new_cap = round(u_cap + u_prof, 2)
                save_user_capital(tid, new_cap)
                with db_lock:
                    db.execute("INSERT INTO trades (pair,direction,stake,result,profit,date_str,timestamp,chat_id) VALUES (?,?,?,?,?,?,?,?)", (sym, sig, u_stake, res, u_prof, datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"), int(time.time()), str(tid)))
                    db.commit()
                sg = "+" if u_prof > 0 else ""
                send_result(f"<b>{BRAND}</b>\n\n🏁 <b>نتيجة {sym} (15m) | {res} ({sg}${u_prof})</b>\n💼 <b>رأس مالك:</b> <code>${new_cap}</code>\n\n<b>{BRAND}</b>", chat_id=tid)
    finally:
        with state_lock:
            active_trades = max(0, active_trades - 1)

def sniper_loop():
    global active_trades, consecutive_losses
    sent_candles = {}
    while True:
        try:
            if not CONFIG["active"] or active_trades >= MAX_CONCURRENT_TRADES or not is_forex_open():
                time.sleep(3)
                continue
            if consecutive_losses >= CONFIG["max_consecutive_losses"]:
                send_tg_thread(f"<b>{BRAND}</b>\n🛡️ <b>توقف حماية تلقائي</b> بعد {CONFIG['max_consecutive_losses']} خسائر متتالية.", chat_id=ADMIN_ID)
                CONFIG["active"] = False
                save_setting("active", "0")
                continue
            for sym in PAIRS:
                if active_trades >= MAX_CONCURRENT_TRADES:
                    break
                c15 = candles_15m.get(sym, [])
                if len(c15) < 60:
                    continue
                candle_ts = c15[-2][0]
                if sent_candles.get(sym) == candle_ts:
                    continue
                res = evaluate_15m_strategy(sym)
                if res:
                    sig, strat_name, strength, entry_time = res
                    sent_candles[sym] = candle_ts
                    ep = prices.get(sym, c15[-1][4])
                    with state_lock:
                        active_trades += 1
                    for tid in all_targets():
                        msg_txt = f"<b>{BRAND}</b>\n\n🪙 <b>الزوج:</b> <code>{sym}</code>\n🎯 <b>الاتجاه:</b> <b>{sig}</b>\n⏱️ <b>المدة:</b> <code>15 دقيقة (15m)</code>\n💵 <b>دخولك (1%):</b> <code>${get_user_stake(tid)}</code>\n📊 <b>الاستراتيجية:</b> <code>{strat_name}</code>{affiliate_text()}\n\n<b>{BRAND}</b>"
                        send_signal(msg_txt, chat_id=tid, reply_markup=affiliate_keyboard())
                    threading.Thread(target=track_trade_multi_user, args=(sym, sig, ep, entry_time), daemon=True).start()
            time.sleep(3)
        except Exception:
            time.sleep(2)

def main():
    load_image()
    print(f"🚀 {BRAND} - {VERSION} Started...", flush=True)
    print("TOKEN loaded:", bool(TOKEN), "length:", len(TOKEN), flush=True)
    threading.Thread(target=fetch_candles_loop, daemon=True).start()
    threading.Thread(target=telegram_listener, daemon=True).start()
    threading.Thread(target=live_analysis_loop, daemon=True).start()
    time.sleep(5)
    send_tg_thread(f"<b>{BRAND}</b>\n<b>{VERSION}</b>\n\n🎯 <b>الاستراتيجية:</b> بولينجر + RSI + شمعة قوية 60% / 70% (15m)\n🔎 <b>تحليل مباشر:</b> كل دقيقة\n🏁 <b>النتيجة:</b> بعد كل إشارة مباشرة\n👥 <b>الحسابات المستقلة:</b> مفعّلة\n💼 <b>رأس مالك:</b> <code>${CONFIG['capital']}</code>\n\n<b>{BRAND}</b>", chat_id=ADMIN_ID, reply_markup=main_menu_keyboard())
    sniper_loop()

if __name__ == "__main__":
    main()
