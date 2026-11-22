# -*- coding: utf-8 -*-
"""
واجهة ويب محلية لأداة وظائف جدارات.
التشغيل:  start_web.bat   ثم افتح  http://127.0.0.1:5000
"""
import json
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory, abort

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
DB_FILE = DATA_DIR / "jobs_db.json"
MARKS_FILE = DATA_DIR / "user_marks.json"
CONFIG_FILE = BASE_DIR / "config.json"
DATA_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

app = Flask(__name__, static_folder=None)
_lock = threading.Lock()
_run = {"proc": None, "started": None, "finished": None, "code": None}


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path, data):
    tmp = Path(path).with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    tmp.replace(path)


def is_running():
    p = _run["proc"]
    if p and p.poll() is not None:
        _run["code"] = p.returncode
        _run["finished"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _run["proc"] = None
    return _run["proc"] is not None


def latest_log_tail(n=40):
    logs = sorted(LOG_DIR.glob("run_*.log"))
    if not logs:
        return []
    with open(logs[-1], encoding="utf-8", errors="replace") as f:
        return [l.rstrip() for l in f.readlines()[-n:]]


# ------------------------------------------------------------------ الصفحات
@app.get("/")
def index():
    return send_from_directory(BASE_DIR / "web", "index.html")


# ------------------------------------------------------------------ API
@app.get("/api/jobs")
def api_jobs():
    import job_filter
    db = read_json(DB_FILE, {})
    marks = read_json(MARKS_FILE, {})
    cfg = read_json(CONFIG_FILE, {})
    jobs = []
    for jid, j in db.items():
        j = dict(j)
        j["id"] = jid
        j["mark"] = marks.get(jid, "")
        j["wanted"], j["category"] = job_filter.is_wanted(j, cfg)
        jobs.append(j)
    last_run = max((j.get("first_seen", "") for j in jobs if j["wanted"]), default="")
    return jsonify({"jobs": jobs, "last_new_batch": last_run,
                    "categories": job_filter.CATEGORIES + [job_filter.IRRELEVANT],
                    "enabled": cfg.get("categories_enabled", job_filter.DEFAULT_ENABLED)})


@app.post("/api/mark")
def api_mark():
    body = request.get_json(force=True)
    jid, mark = body.get("id"), body.get("mark", "")
    if not jid or mark not in ("", "fav", "applied", "hidden"):
        abort(400)
    with _lock:
        marks = read_json(MARKS_FILE, {})
        if mark:
            marks[jid] = mark
        else:
            marks.pop(jid, None)
        write_json(MARKS_FILE, marks)
    return jsonify({"ok": True})


@app.post("/api/run")
def api_run():
    with _lock:
        if is_running():
            return jsonify({"ok": False, "msg": "البحث شغّال حالياً"}), 409
        _run["proc"] = subprocess.Popen(
            [sys.executable, str(BASE_DIR / "jadarat_jobs.py")],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _run["started"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _run["finished"] = None
        _run["code"] = None
    return jsonify({"ok": True})


@app.get("/api/status")
def api_status():
    running = is_running()
    return jsonify({
        "running": running,
        "started": _run["started"],
        "finished": _run["finished"],
        "code": _run["code"],
        "log": latest_log_tail(),
    })


@app.get("/api/config")
def api_config_get():
    return jsonify(read_json(CONFIG_FILE, {}))


@app.post("/api/config")
def api_config_set():
    body = request.get_json(force=True)
    cfg = read_json(CONFIG_FILE, {})
    for key in ("keywords", "exclude_title_words"):
        if key in body:
            cfg[key] = [w.strip() for w in body[key] if str(w).strip()]
    if "categories_enabled" in body:
        cfg["categories_enabled"] = list(body["categories_enabled"])
    if "telegram_enabled" in body:
        cfg["telegram_enabled"] = bool(body["telegram_enabled"])
    if "headless" in body:
        cfg["headless"] = bool(body["headless"])
    write_json(CONFIG_FILE, cfg)
    return jsonify({"ok": True, "config": cfg})


# ------------------------------------------------------------------ السيرة الذاتية
@app.get("/api/cv")
def api_cv_status():
    import cv_tailor
    return jsonify(cv_tailor.cv_status())


@app.post("/api/cv")
def api_cv_upload():
    import cv_tailor
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"ok": False, "msg": "اختر ملف"}), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in (".pdf", ".docx", ".txt"):
        return jsonify({"ok": False, "msg": "الصيغ المدعومة: PDF أو Word (docx)"}), 400
    dest = cv_tailor.CV_DIR / f"original{ext}"
    f.save(dest)
    try:
        meta = cv_tailor.save_cv(dest, f.filename)
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    return jsonify({"ok": True, **meta})


def _get_job(job_id):
    db = read_json(DB_FILE, {})
    job = db.get(job_id)
    if not job:
        abort(404)
    job = dict(job)
    job["id"] = job_id
    return job


@app.post("/api/tailor")
def api_tailor():
    import cv_tailor
    body = request.get_json(force=True)
    job = _get_job(body.get("id"))
    try:
        cv = cv_tailor.tailor(job, force=bool(body.get("force")))
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    return jsonify({"ok": True, "cv": cv, "preview": cv_tailor.render_html(cv)})


@app.get("/api/tailor/<job_id>/<fmt>")
def api_tailor_download(job_id, fmt):
    import cv_tailor
    job = _get_job(job_id)
    try:
        cv = cv_tailor.tailor(job)
        if fmt == "pdf":
            path, name = cv_tailor.to_pdf(cv, job_id)
        elif fmt == "docx":
            path, name = cv_tailor.to_docx(cv, job_id)
        else:
            abort(400)
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    return send_file(path, as_attachment=True, download_name=name)


@app.get("/download/excel")
def download_excel():
    cfg = read_json(CONFIG_FILE, {})
    path = BASE_DIR / cfg.get("excel_file", "jobs.xlsx")
    if not path.exists():
        abort(404)
    return send_file(path, as_attachment=True, download_name="jadarat_jobs.xlsx")


if __name__ == "__main__":
    print("الواجهة تعمل على: http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
