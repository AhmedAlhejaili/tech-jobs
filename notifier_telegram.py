# -*- coding: utf-8 -*-
"""
إرسال تنبيه بالوظائف الجديدة عبر بوت تيليجرام (API رسمي ومجاني).
البيانات تُقرأ من ملف .env:
  TELEGRAM_BOT_TOKEN  توكن البوت من @BotFather
  TELEGRAM_CHAT_ID    رقم المحادثة (شغّل: python notifier_telegram.py --get-chat-id)
"""
import html
import json
import logging
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
log = logging.getLogger("jadarat")
MAX_LEN = 3900  # حد تيليجرام 4096 حرف للرسالة


def _env():
    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token:
        raise RuntimeError("أكمل TELEGRAM_BOT_TOKEN في ملف .env")
    return token, chat_id


def _call(token, method, params):
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(url, data=data, timeout=30) as r:
        res = json.loads(r.read().decode())
    if not res.get("ok"):
        raise RuntimeError(f"Telegram error: {res}")
    return res["result"]


def _send(token, chat_id, text):
    _call(token, "sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    })
    time.sleep(1)


def _job_block(j):
    e = lambda s: html.escape(str(s or ""))
    lines = [f"💼 <b>{e(j.get('title'))}</b>", f"🏢 {e(j.get('company'))}"]
    loc = f"📍 {e(j.get('cities'))}"
    if j.get("salary"):
        loc += f" | 💰 {e(j['salary'])}"
    lines.append(loc)
    lines.append(f"⏳ ينتهي: {e(j.get('end_date'))} | الشواغر: {e(j.get('open_positions'))}")
    if j.get("experience"):
        lines.append(f"🎓 الخبرة: {e(j['experience'])}")
    if j.get("url"):
        lines.append(f'🔗 <a href="{e(j["url"])}">فتح الإعلان</a>')
    return "\n".join(lines)


def notify_new_jobs(jobs):
    token, chat_id = _env()
    if not chat_id:
        raise RuntimeError("أكمل TELEGRAM_CHAT_ID في ملف .env")

    header = f"🔔 <b>{len(jobs)} وظيفة حاسب جديدة في جدارات</b>\n\n"
    msg = header
    for j in jobs:
        block = _job_block(j) + "\n\n"
        if len(msg) + len(block) > MAX_LEN:
            _send(token, chat_id, msg.strip())
            msg = ""
        msg += block
    if msg.strip():
        _send(token, chat_id, msg.strip())
    log.info("تم إرسال %s وظيفة جديدة على تيليجرام", len(jobs))


def get_chat_id():
    """اطبع رقم المحادثة بعد ما ترسل أي رسالة للبوت."""
    token, _ = _env()
    updates = _call(token, "getUpdates", {})
    if not updates:
        print("ما فيه رسائل. افتح البوت في تيليجرام واضغط Start أو أرسل له أي رسالة، ثم أعد التشغيل.")
        return
    seen = set()
    for u in updates:
        chat = (u.get("message") or u.get("channel_post") or {}).get("chat")
        if chat and chat["id"] not in seen:
            seen.add(chat["id"])
            name = chat.get("title") or chat.get("first_name") or ""
            print(f"TELEGRAM_CHAT_ID={chat['id']}   ({name})")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if "--get-chat-id" in sys.argv:
        get_chat_id()
    else:
        notify_new_jobs([{
            "title": "رسالة تجريبية", "company": "أداة وظائف جدارات", "cities": "-",
            "end_date": "-", "open_positions": "-", "url": "https://jadarat.sa",
        }])
        print("تم إرسال رسالة تجريبية.")
