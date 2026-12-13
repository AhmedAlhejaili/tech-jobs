# -*- coding: utf-8 -*-
"""
زر «تحديث الآن» في الموقع.

الموقع ثابت على GitHub Pages وما يقدر يشغّل جهازك مباشرة، فالزر يكتب طلباً في
docs/refresh.json داخل المستودع. هذا الملف يشتغل على جهازك كل 5 دقائق (جدولة ويندوز)،
ويشيك هل فيه طلب جديد. إذا فيه، يشغّل بحث جدارات والمواقع الأخرى، ويكتب حالة التشغيل
في docs/refresh_status.json عشان تظهر في الموقع.

التفعيل مرة وحدة: شغّل setup_refresh.bat
"""
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "data" / "last_refresh_request.txt"
REQ_PATH = "docs/refresh.json"
STATUS_PATH = "docs/refresh_status.json"
log = logging.getLogger("jadarat")


def _get_request():
    repo = os.getenv("GITHUB_REPO", "AhmedAlhejaili/tech-jobs").strip()
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/contents/{REQ_PATH}?ref=main", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json", "User-Agent": "tech-jobs"})
    else:
        req = urllib.request.Request(f"https://raw.githubusercontent.com/{repo}/main/{REQ_PATH}",
                                     headers={"User-Agent": "tech-jobs", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _status(state, requested_at, **extra):
    data = {"state": state, "requested_at": requested_at, "at": datetime.now().strftime("%Y-%m-%d %H:%M"), **extra}
    try:
        from publish_github import publish
        publish({STATUS_PATH: json.dumps(data, ensure_ascii=False).encode("utf-8")}, f"حالة التحديث: {state}")
    except Exception as e:
        log.error("تعذر رفع حالة التحديث: %s", e)


def main():
    load_dotenv(BASE_DIR / ".env")
    try:
        req = _get_request()
    except Exception as e:
        print("تعذر قراءة طلب التحديث:", e)
        return
    requested_at = (req or {}).get("requested_at", "")
    last = STATE_FILE.read_text(encoding="utf-8").strip() if STATE_FILE.exists() else ""
    if not requested_at or requested_at <= last:
        return  # ما فيه طلب جديد

    import jadarat_jobs  # يضبط السجل (logs/run_YYYY-MM-DD.log)
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(requested_at, encoding="utf-8")
    log.info("=== طلب تحديث من الموقع (%s)", requested_at)
    import time
    lock = jadarat_jobs.LOCK_FILE
    if lock.exists() and time.time() - lock.stat().st_mtime < 3 * 3600:
        _status("busy", requested_at, message="فيه بحث شغّال على الجهاز حالياً، وبتظهر نتيجته لما يخلص.")
        return
    _status("running", requested_at)
    try:
        jadarat_jobs.run_locked()
        _status("done", requested_at)
    except Exception as e:
        log.exception("فشل التحديث المطلوب من الموقع: %s", e)
        _status("error", requested_at, message=str(e)[:200])


if __name__ == "__main__":
    if sys.stdout is None:  # pythonw.exe (بدون نافذة) ما له مخرجات
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    main()
