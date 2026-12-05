# -*- coding: utf-8 -*-
"""
رفع بيانات الموقع (jobs.json و jobs.xlsx) إلى مستودع GitHub من جهازك.

جدارات لا تفتح لسيرفرات GitHub، فالبحث يشتغل على جهازك (الجدولة اليومية)،
وبعد كل تشغيل يرفع هذا الملف النتائج للموقع المستضاف على GitHub Pages.

الإعداد في ملف .env:
  GITHUB_TOKEN=github_pat_...      (Fine-grained token بصلاحية Contents: Read and write على المستودع فقط)
  GITHUB_REPO=AhmedAlhejaili/tech-jobs
"""
import base64
import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
log = logging.getLogger("jadarat")
API = "https://api.github.com"


def _req(method, url, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "tech-jobs-publisher",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        if e.code == 404 and method == "GET":
            return None
        msg = e.read().decode("utf-8", "replace")[:300]
        if e.code == 401:
            raise RuntimeError("GITHUB_TOKEN غير صحيح أو منتهي الصلاحية.")
        if e.code == 403:
            raise RuntimeError(f"التوكن ما عنده صلاحية الكتابة على المستودع (Contents: Read and write). {msg}")
        raise RuntimeError(f"GitHub API ({e.code}): {msg}")


def _put_file(repo, token, path, content: bytes, message):
    url = f"{API}/repos/{repo}/contents/{path}"
    current = _req("GET", url + "?ref=main", token)
    if current and current.get("sha"):
        if current.get("content") and base64.b64decode(current["content"]) == content:
            return False  # بدون تغيير
    body = {"message": message, "content": base64.b64encode(content).decode("ascii"), "branch": "main"}
    if current and current.get("sha"):
        body["sha"] = current["sha"]
    _req("PUT", url, token, body)
    return True


def publish(files: dict, message: str):
    """files: {"docs/jobs.json": bytes, ...}"""
    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("GITHUB_TOKEN", "").strip()
    repo = os.getenv("GITHUB_REPO", "").strip()
    if not token or not repo:
        log.warning("ما تم الرفع للموقع: %s فاضي في ملف .env", "GITHUB_TOKEN" if not token else "GITHUB_REPO")
        return False
    changed = []
    for path, content in files.items():
        if _put_file(repo, token, path, content, message):
            changed.append(path)
    log.info("رفع للموقع على GitHub: %s", ", ".join(changed) if changed else "لا توجد تغييرات")
    return True
