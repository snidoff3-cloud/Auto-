import telebot
import subprocess
import os
import zipfile
import tempfile
import shutil
from telebot import types
import time
from datetime import datetime, timedelta
import psutil
import sqlite3
import json
import logging
import threading
import re
import sys
import uuid
import atexit
import requests

# --- Flask Keep Alive ---
from flask import Flask

app = Flask('')

@app.route('/')
def home():
    return "I'm Boss File Host"

def run_flask():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    t = threading.Thread(target=run_flask)
    t.daemon = True
    t.start()
    print("Flask Keep-Alive started.")

# --- Configuration ---
TOKEN = input("Enter your NEW Telegram bot token: ").strip()
if not TOKEN:
    raise RuntimeError("Bot token was not entered. Run the script again.")
OWNER_ID = 7827157553
ADMIN_ID = 7827157553
YOUR_USERNAME = '@RCBS01'
UPDATE_CHANNEL = 'https://t.me/+TqgE5aRFeU1mNDk1'

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_BOTS_DIR = os.path.join(BASE_DIR, 'upload_bots')
IROTECH_DIR = os.path.join(BASE_DIR, 'inf')
DATABASE_PATH = os.path.join(IROTECH_DIR, 'bot_data.db')

FREE_USER_LIMIT = 3
SUBSCRIBED_USER_LIMIT = 15
ADMIN_LIMIT = 99999
OWNER_LIMIT = float('inf')

os.makedirs(UPLOAD_BOTS_DIR, exist_ok=True)
os.makedirs(IROTECH_DIR, exist_ok=True)

bot = telebot.TeleBot(TOKEN)

# --- Data ---
bot_scripts = {}
user_subscriptions = {}
user_files = {}
active_users = set()
admin_ids = {ADMIN_ID, OWNER_ID}
bot_locked = False
pending_approvals = {}

# --- Logging ---
logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- Premium Emojis ---
PEM = {
    "ok": '<tg-emoji emoji-id="6111726981760423576">✅</tg-emoji>',
    "no": '<tg-emoji emoji-id="6311965254817423602">❌</tg-emoji>',
    "warn": '<tg-emoji emoji-id="6314510813214284503">⚠️</tg-emoji>',
    "admin": '<tg-emoji emoji-id="5353032893096567467">📊</tg-emoji>',
    "user": '<tg-emoji emoji-id="5352861489541714456">👤</tg-emoji>',
    "money": '<tg-emoji emoji-id="6111799373434197692">💸</tg-emoji>',
    "msg": '<tg-emoji emoji-id="5337302974806922068">💬</tg-emoji>',
    "rocket": '<tg-emoji emoji-id="5352597830089347330">🚀</tg-emoji>',
    "pin": '<tg-emoji emoji-id="6111410240807245099">📌</tg-emoji>',
    "hi": '<tg-emoji emoji-id="5353027129250453493">👋</tg-emoji>',
    "add": '<tg-emoji emoji-id="6188038822509418008">➕</tg-emoji>',
    "rem": '<tg-emoji emoji-id="6188343249791358585">➖</tg-emoji>',
    "view": '<tg-emoji emoji-id="6188447235244562676">👀</tg-emoji>',
    "wait": '<tg-emoji emoji-id="6233136657722251031">⏳</tg-emoji>',
    "bell": '<tg-emoji emoji-id="6260082445018731350">🔔</tg-emoji>',
    "crown": '<tg-emoji emoji-id="6183661284467152997">👑</tg-emoji>',
    "gear": '<tg-emoji emoji-id="6260111633616475361">⚙️</tg-emoji>',
    "check": '<tg-emoji emoji-id="6188038822509418008">✅</tg-emoji>',
    "file": '<tg-emoji emoji-id="5352721946054268944">📁</tg-emoji>',
    "key": '<tg-emoji emoji-id="6233302765582424442">🔑</tg-emoji>',
    "join": '<tg-emoji emoji-id="5352597830089347330">➡️</tg-emoji>',
}

# --- RAW API for sending reply keyboard with premium emoji ---
def style_message(text, parse_mode="HTML"):
    if parse_mode != "HTML":
        return text
    header = (
        "✦━━━━━━━━━━━━━━━━━━✦\n"
        "      <b><i>ＲＣ • FILE HOST</i></b> 🚀\n"
        "✦━━━━━━━━━━━━━━━━━━✦\n\n"
    )
    footer = "\n\n✦ <i>POWERED BY RC</i> ✦"
    return header + str(text) + footer


def raw_send(chat_id, text, reply_keyboard=None, parse_mode="HTML"):
    text = style_message(text, parse_mode)
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True
    }
    if reply_keyboard:
        payload["reply_markup"] = {
            "keyboard": reply_keyboard,
            "resize_keyboard": True
        }
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                          json=payload, timeout=60)
        return r.json()
    except Exception as e:
        logger.error(f"raw_send err: {e}")
        return {}

def raw_answer_cb(cb_id, text="", alert=False):
    try:
        requests.post(f"https://api.telegram.org/bot{TOKEN}/answerCallbackQuery",
                      json={"callback_query_id": cb_id, "text": text, "show_alert": alert},
                      timeout=30)
    except: pass

def rbtn(text, emoji_id=None, style=None):
    """Build reply keyboard button dict with premium emoji."""
    b = {"text": text}
    if emoji_id: b["icon_custom_emoji_id"] = emoji_id
    if style: b["style"] = style
    return b

# --- Main Reply Keyboards ---
def get_main_kb(user_id):
    if user_id in admin_ids:
        return [
            [rbtn("📢 Updates Channel", "5352597830089347330", "primary")],
            [rbtn("📤 Upload File", "5352721946054268944", "primary"),
             rbtn("📂 Check Files", "6188447235244562676", "primary")],
            [rbtn("⚡ Bot Speed", "6186175669991379791", "primary"),
             rbtn("📊 Statistics", "5353032893096567467", "success")],
            [rbtn("💳 Subscriptions", "6111799373434197692", "primary"),
             rbtn("📢 Broadcast", "5337302974806922068", "success")],
            [rbtn("🔒 Lock Bot", "6311965254817423602", "danger"),
             rbtn("🟢 Running All Code", "5352597830089347330", "success")],
            [rbtn("👑 Admin Panel", "6183661284467152997", "primary"),
             rbtn("📞 Contact Owner", "5337302974806922068", "primary")]
        ]
    else:
        return [
            [rbtn("📢 Updates Channel", "5352597830089347330", "primary")],
            [rbtn("📤 Upload File", "5352721946054268944", "primary"),
             rbtn("📂 Check Files", "6188447235244562676", "primary")],
            [rbtn("⚡ Bot Speed", "6186175669991379791", "primary"),
             rbtn("📊 Statistics", "5353032893096567467", "success")],
            [rbtn("📞 Contact Owner", "5337302974806922068", "primary")]
        ]

def get_approval_kb(aid):
    """Approval buttons for admin — reply keyboard (not inline)."""
    return [
        [rbtn(f"✅ Approve {aid}", "6111726981760423576", "success"),
         rbtn(f"❌ Reject {aid}", "6311965254817423602", "danger")]
    ]

# --- DB ---
def init_db():
    try:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute('CREATE TABLE IF NOT EXISTS subscriptions (user_id INTEGER PRIMARY KEY, expiry TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS user_files (user_id INTEGER, file_name TEXT, file_type TEXT, PRIMARY KEY (user_id, file_name))')
        c.execute('CREATE TABLE IF NOT EXISTS active_users (user_id INTEGER PRIMARY KEY)')
        c.execute('CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY)')
        c.execute('INSERT OR IGNORE INTO admins (user_id) VALUES (?)', (OWNER_ID,))
        if ADMIN_ID != OWNER_ID:
            c.execute('INSERT OR IGNORE INTO admins (user_id) VALUES (?)', (ADMIN_ID,))
        conn.commit(); conn.close()
        logger.info("DB OK.")
    except Exception as e:
        logger.error(f"DB err: {e}")

def load_data():
    try:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute('SELECT user_id, expiry FROM subscriptions')
        for u, e in c.fetchall():
            try: user_subscriptions[u] = {'expiry': datetime.fromisoformat(e)}
            except: pass
        c.execute('SELECT user_id, file_name, file_type FROM user_files')
        for u, fn, ft in c.fetchall():
            user_files.setdefault(u, []).append((fn, ft))
        c.execute('SELECT user_id FROM active_users')
        active_users.update(x for (x,) in c.fetchall())
        c.execute('SELECT user_id FROM admins')
        admin_ids.update(x for (x,) in c.fetchall())
        conn.close()
        logger.info(f"Loaded: {len(active_users)} users")
    except Exception as e:
        logger.error(f"Load err: {e}")

init_db()
load_data()

# --- Helpers ---
def get_user_folder(uid):
    f = os.path.join(UPLOAD_BOTS_DIR, str(uid))
    os.makedirs(f, exist_ok=True)
    return f

def get_user_file_limit(uid):
    if uid == OWNER_ID: return OWNER_LIMIT
    if uid in admin_ids: return ADMIN_LIMIT
    if uid in user_subscriptions and user_subscriptions[uid]['expiry'] > datetime.now():
        return SUBSCRIBED_USER_LIMIT
    return FREE_USER_LIMIT

def get_user_file_count(uid):
    return len(user_files.get(uid, []))

def is_bot_running(owner, fn):
    key = f"{owner}_{fn}"
    info = bot_scripts.get(key)
    if info and info.get('process'):
        try:
            p = psutil.Process(info['process'].pid)
            r = p.is_running() and p.status() != psutil.STATUS_ZOMBIE
            if not r:
                if 'log_file' in info and hasattr(info['log_file'], 'close') and not info['log_file'].closed:
                    try: info['log_file'].close()
                    except: pass
                bot_scripts.pop(key, None)
            return r
        except psutil.NoSuchProcess:
            if 'log_file' in info and hasattr(info['log_file'], 'close') and not info['log_file'].closed:
                try: info['log_file'].close()
                except: pass
            bot_scripts.pop(key, None)
            return False
        except: return False
    return False

def kill_process_tree(info):
    try:
        if 'log_file' in info and hasattr(info['log_file'], 'close') and not info['log_file'].closed:
            try: info['log_file'].close()
            except: pass
        p = info.get('process')
        if p and hasattr(p, 'pid'):
            pid = p.pid
            if pid:
                try:
                    parent = psutil.Process(pid)
                    children = parent.children(recursive=True)
                    for ch in children:
                        try: ch.terminate()
                        except:
                            try: ch.kill()
                            except: pass
                    gone, alive = psutil.wait_procs(children, timeout=1)
                    for x in alive:
                        try: x.kill()
                        except: pass
                    try:
                        parent.terminate()
                        try: parent.wait(timeout=1)
                        except psutil.TimeoutExpired: parent.kill()
                    except psutil.NoSuchProcess: pass
                    except:
                        try: parent.kill()
                        except: pass
                except psutil.NoSuchProcess: pass
    except Exception as e:
        logger.error(f"kill err: {e}")

# --- Auto Install ---
TELEGRAM_MODULES = {
    'telebot': 'pyTelegramBotAPI', 'telegram': 'python-telegram-bot',
    'aiogram': 'aiogram', 'pyrogram': 'pyrogram', 'telethon': 'telethon',
    'requests': 'requests', 'bs4': 'beautifulsoup4', 'pillow': 'Pillow',
    'cv2': 'opencv-python', 'yaml': 'PyYAML', 'dotenv': 'python-dotenv',
    'pandas': 'pandas', 'numpy': 'numpy', 'flask': 'Flask',
    'psutil': 'psutil', 'uuid': None, 'asyncio': None, 'json': None,
    'datetime': None, 'os': None, 'sys': None, 're': None, 'time': None,
    'math': None, 'random': None, 'logging': None, 'threading': None,
    'subprocess': None, 'zipfile': None, 'tempfile': None, 'shutil': None,
    'sqlite3': None, 'atexit': None
}

def attempt_install_pip(mod, msg):
    pkg = TELEGRAM_MODULES.get(mod.lower(), mod)
    if pkg is None: return False
    try:
        bot.reply_to(msg, f"🐍 Installing `{pkg}`...", parse_mode='Markdown')
        r = subprocess.run([sys.executable, '-m', 'pip', 'install', pkg],
                           capture_output=True, text=True, check=False,
                           encoding='utf-8', errors='ignore')
        if r.returncode == 0:
            bot.reply_to(msg, f"{PEM['ok']} Installed `{pkg}`.", parse_mode='HTML')
            return True
        else:
            err = f"{PEM['no']} Failed.\n<pre>{r.stderr or r.stdout}</pre>"
            if len(err) > 4000: err = err[:4000] + "\n..."
            bot.reply_to(msg, err, parse_mode='HTML')
            return False
    except Exception as e:
        bot.reply_to(msg, f"{PEM['no']} Error: {e}", parse_mode='HTML')
        return False

def attempt_install_npm(mod, folder, msg):
    try:
        bot.reply_to(msg, f"🟠 Installing npm `{mod}`...")
        r = subprocess.run(['npm', 'install', mod], capture_output=True, text=True,
                           check=False, cwd=folder, encoding='utf-8', errors='ignore')
        if r.returncode == 0:
            bot.reply_to(msg, f"{PEM['ok']} npm `{mod}` installed.", parse_mode='HTML')
            return True
        else:
            err = f"{PEM['no']} npm failed.\n<pre>{r.stderr or r.stdout}</pre>"
            if len(err) > 4000: err = err[:4000] + "\n..."
            bot.reply_to(msg, err, parse_mode='HTML')
            return False
    except FileNotFoundError:
        bot.reply_to(msg, f"{PEM['no']} 'npm' not found.", parse_mode='HTML')
        return False
    except Exception as e:
        bot.reply_to(msg, f"{PEM['no']} Error: {e}", parse_mode='HTML')
        return False

# --- Run Scripts ---
def run_script(path, owner, folder, fn, msg_obj, attempt=1):
    max_attempts = 2
    if attempt > max_attempts:
        bot.reply_to(msg_obj, f"{PEM['no']} Failed after {max_attempts} attempts.", parse_mode='HTML')
        return
    key = f"{owner}_{fn}"
    try:
        if not os.path.exists(path):
            bot.reply_to(msg_obj, f"{PEM['no']} Script not found.", parse_mode='HTML')
            if owner in user_files:
                user_files[owner] = [f for f in user_files.get(owner, []) if f[0] != fn]
            remove_user_file_db(owner, fn)
            return
        if attempt == 1:
            cp = None
            try:
                cp = subprocess.Popen([sys.executable, path], cwd=folder,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, encoding='utf-8', errors='ignore')
                out, err = cp.communicate(timeout=5)
                rc = cp.returncode
                if rc != 0 and err:
                    m = re.search(r"ModuleNotFoundError: No module named '(.+?)'", err)
                    if m:
                        mod = m.group(1).strip().strip("'\"")
                        if attempt_install_pip(mod, msg_obj):
                            bot.reply_to(msg_obj, f"{PEM['wait']} Retrying...", parse_mode='HTML')
                            time.sleep(2)
                            threading.Thread(target=run_script, args=(path, owner, folder, fn, msg_obj, attempt+1)).start()
                            return
                        return
                    else:
                        bot.reply_to(msg_obj, f"{PEM['no']} Error:\n<pre>{err[:500]}</pre>", parse_mode='HTML')
                        return
            except subprocess.TimeoutExpired:
                if cp and cp.poll() is None: cp.kill(); cp.communicate()
            except FileNotFoundError:
                bot.reply_to(msg_obj, f"{PEM['no']} Python not found.", parse_mode='HTML'); return
            except Exception as e:
                bot.reply_to(msg_obj, f"{PEM['no']} Error: {e}", parse_mode='HTML'); return
            finally:
                if cp and cp.poll() is None: cp.kill(); cp.communicate()
        log_path = os.path.join(folder, f"{os.path.splitext(fn)[0]}.log")
        lf = None; pr = None
        try: lf = open(log_path, 'w', encoding='utf-8', errors='ignore')
        except Exception as e:
            bot.reply_to(msg_obj, f"{PEM['no']} Log open failed: {e}", parse_mode='HTML'); return
        try:
            si = None; cf = 0
            if os.name == 'nt':
                si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = subprocess.SW_HIDE
            pr = subprocess.Popen([sys.executable, path], cwd=folder,
                                  stdout=lf, stderr=lf, stdin=subprocess.PIPE,
                                  startupinfo=si, creationflags=cf,
                                  encoding='utf-8', errors='ignore')
            bot_scripts[key] = {
                'process': pr, 'log_file': lf, 'file_name': fn,
                'chat_id': msg_obj.chat.id, 'script_owner_id': owner,
                'start_time': datetime.now(), 'user_folder': folder,
                'type': 'py', 'script_key': key
            }
            bot.reply_to(msg_obj, f"{PEM['ok']} Python script '{fn}' started! (PID: {pr.pid})", parse_mode='HTML')
        except FileNotFoundError:
            if lf and not lf.closed: lf.close()
            bot.reply_to(msg_obj, f"{PEM['no']} Python not found.", parse_mode='HTML')
            bot_scripts.pop(key, None)
        except Exception as e:
            if lf and not lf.closed: lf.close()
            bot.reply_to(msg_obj, f"{PEM['no']} Error: {e}", parse_mode='HTML')
            if pr and pr.poll() is None:
                kill_process_tree({'process': pr, 'log_file': lf, 'script_key': key})
            bot_scripts.pop(key, None)
    except Exception as e:
        bot.reply_to(msg_obj, f"{PEM['no']} Error: {e}", parse_mode='HTML')
        if key in bot_scripts:
            kill_process_tree(bot_scripts[key]); del bot_scripts[key]

def run_js_script(path, owner, folder, fn, msg_obj, attempt=1):
    max_attempts = 2
    if attempt > max_attempts:
        bot.reply_to(msg_obj, f"{PEM['no']} Failed after {max_attempts} attempts.", parse_mode='HTML')
        return
    key = f"{owner}_{fn}"
    try:
        if not os.path.exists(path):
            bot.reply_to(msg_obj, f"{PEM['no']} Script not found.", parse_mode='HTML')
            if owner in user_files:
                user_files[owner] = [f for f in user_files.get(owner, []) if f[0] != fn]
            remove_user_file_db(owner, fn)
            return
        if attempt == 1:
            cp = None
            try:
                cp = subprocess.Popen(['node', path], cwd=folder,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, encoding='utf-8', errors='ignore')
                out, err = cp.communicate(timeout=5)
                rc = cp.returncode
                if rc != 0 and err:
                    m = re.search(r"Cannot find module '(.+?)'", err)
                    if m:
                        mod = m.group(1).strip().strip("'\"")
                        if not mod.startswith('.') and not mod.startswith('/'):
                            if attempt_install_npm(mod, folder, msg_obj):
                                bot.reply_to(msg_obj, f"{PEM['wait']} Retrying...", parse_mode='HTML')
                                time.sleep(2)
                                threading.Thread(target=run_js_script, args=(path, owner, folder, fn, msg_obj, attempt+1)).start()
                                return
                            return
                    bot.reply_to(msg_obj, f"{PEM['no']} Error:\n<pre>{err[:500]}</pre>", parse_mode='HTML')
                    return
            except subprocess.TimeoutExpired:
                if cp and cp.poll() is None: cp.kill(); cp.communicate()
            except FileNotFoundError:
                bot.reply_to(msg_obj, f"{PEM['no']} 'node' not found.", parse_mode='HTML'); return
            except Exception as e:
                bot.reply_to(msg_obj, f"{PEM['no']} Error: {e}", parse_mode='HTML'); return
            finally:
                if cp and cp.poll() is None: cp.kill(); cp.communicate()
        log_path = os.path.join(folder, f"{os.path.splitext(fn)[0]}.log")
        lf = None; pr = None
        try: lf = open(log_path, 'w', encoding='utf-8', e
