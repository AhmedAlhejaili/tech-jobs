# -*- coding: utf-8 -*-
"""
أداة جلب وظائف الحاسب الآلي من منصة جدارات (jadarat.sa)
- تبحث بكلمات مفتاحية (من config.json)
- تجمع كل الوظائف مع الرابط والتفاصيل الكاملة
- تحفظها في ملف Excel وتعلّم الوظائف الجديدة
- ترسل تنبيه بالوظائف الجديدة على تيليجرام
"""
import json
import math
import os
import re
import sys
import time
import logging
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

import job_filter

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
DATA_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

LIST_URL = "https://jadarat.sa/GlobalJobadvertisements"
API_MARK = "DataActionGetJobData"
SEARCH_INPUT = "#b3-Input_TextVar"
DB_FILE = DATA_DIR / "jobs_db.json"
LOCK_FILE = DATA_DIR / "run.lock"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / f"run_{datetime.now():%Y-%m-%d}.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("jadarat")


# ----------------------------------------------------------------- إعدادات وقاعدة بيانات
def load_config():
    with open(BASE_DIR / "config.json", encoding="utf-8") as f:
        return json.load(f)


def load_db():
    if DB_FILE.exists():
        with open(DB_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_db(db):
    tmp = DB_FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=1)
    tmp.replace(DB_FILE)


# ----------------------------------------------------------------- أدوات مساعدة
def iso_to_date(s):
    if not s:
        return ""
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return s[:10]


def parse_list_item(it, keyword):
    """تحويل عنصر من رد الـ API إلى قاموس منظم."""
    tags = (it.get("Tags") or {}).get("List") or []
    by_type = {}
    for t in tags:
        by_type.setdefault(t.get("Type", ""), []).append(t.get("Ar") or t.get("En") or "")
    return {
        "id": it.get("OriginalId") or it.get("Id"),
        "title": it.get("TitleAr") or it.get("TitleEn") or "",
        "company": it.get("DescriptionAr") or it.get("DescriptionEn") or "",
        "cities": "، ".join(by_type.get("CITY", [])),
        "skills_tags": "، ".join(by_type.get("SKILL", [])),
        "gender": "، ".join(by_type.get("GENDER", [])),
        "work_type": "، ".join(by_type.get("WORK-TYPE", [])),
        "sector": "، ".join(by_type.get("TAG", [])),
        "open_positions": it.get("OpenPositions", ""),
        "start_date": iso_to_date(it.get("StartDate")),
        "end_date": iso_to_date(it.get("EndDate")),
        "keywords": [keyword],
    }


def section(text, start_label, end_labels):
    """يقتطع نص قسم من صفحة التفاصيل بين عنوانين."""
    i = text.find(start_label)
    if i == -1:
        return ""
    i += len(start_label)
    end = len(text)
    for lab in end_labels:
        j = text.find(lab, i)
        if j != -1:
            end = min(end, j)
    return re.sub(r"\s*\n\s*", " | ", text[i:end].strip()).strip(" |")


DETAIL_LABELS = [
    "الوصف الوظيفي",
    "مسمى الوظيفة وفقا لدليل التصنيف السعودي الموحد للمهن",
    "الواجبات والمهام الرئيسية",
    "المؤهلات",
    "الخبرة العملية",
    "اللغة",
    "المهارات",
    "الرقم التعريفي للإعلان",
    "انسخ الرقم التعريفي",
    "تنبيه أمني",
]


def parse_details(text):
    d = {}
    m = re.search(r"([\d,]+)\s*الى\s*([\d,]+)", text)
    d["salary"] = f"{m.group(1)} - {m.group(2)}" if m else ""
    m = re.search(r"تاريخ نهاية النشر\s*:\s*([^\n]+)", text)
    d["end_date_hijri"] = m.group(1).strip() if m else ""

    def nxt(label):
        idx = DETAIL_LABELS.index(label)
        return DETAIL_LABELS[idx + 1:]

    d["description"] = section(text, "الوصف الوظيفي", nxt("الوصف الوظيفي"))
    d["official_title"] = section(text, DETAIL_LABELS[1], nxt(DETAIL_LABELS[1]))
    d["duties"] = section(text, "الواجبات والمهام الرئيسية", nxt("الواجبات والمهام الرئيسية"))
    d["qualifications"] = section(text, "المؤهلات", nxt("المؤهلات"))
    d["experience"] = section(text, "الخبرة العملية", nxt("الخبرة العملية"))
    d["languages"] = section(text, "اللغة", nxt("اللغة"))
    d["skills"] = section(text, "المهارات", nxt("المهارات"))
    d["ad_number"] = section(text, "الرقم التعريفي للإعلان", ["انسخ الرقم التعريفي", "تنبيه أمني"])
    return d


# ----------------------------------------------------------------- التعامل مع الموقع
class Jadarat:
    def __init__(self, page, delay):
        self.page = page
        self.delay = delay

    def pause(self):
        time.sleep(self.delay)

    def open_list(self):
        self.page.goto(LIST_URL, wait_until="domcontentloaded", timeout=90000)
        self.page.wait_for_selector(SEARCH_INPUT, state="visible", timeout=90000)
        self.page.wait_for_selector("button.pagination-button", timeout=90000)
        self.pause()

    def _api_json(self, action):
        """ينفذ إجراء وينتظر رد الـ API الخاص بقائمة الوظائف."""
        with self.page.expect_response(lambda r: API_MARK in r.url and r.request.method == "POST",
                                       timeout=45000) as resp_info:
            action()
        data = resp_info.value.json()["data"]["JobPosts"]
        self.page.wait_for_timeout(800)  # إتاحة وقت لرسم البطاقات
        return data

    def search(self, keyword):
        inp = self.page.locator(SEARCH_INPUT)

        def do_search():
            inp.fill("")
            inp.fill(keyword)
            inp.press("Enter")

        try:
            return self._api_json(do_search)
        except PWTimeout:
            # بديل: الضغط على زر البحث المجاور لمربع البحث
            btn = inp.locator("xpath=ancestor::*[.//button][1]//button").first
            return self._api_json(lambda: btn.click())

    def current_page(self):
        lab = self.page.locator("button.pagination-button.is--active").first
        try:
            return int(lab.inner_text().strip())
        except Exception:
            return 1

    def next_page(self):
        btn = self.page.locator('button[aria-label="go to next page"]').first
        if btn.count() == 0 or btn.is_disabled():
            return None
        return self._api_json(lambda: btn.click())

    def goto_page(self, n):
        """يضمن أن القائمة واقفة على الصفحة n."""
        guard = 0
        while self.current_page() < n and guard < 100:
            direct = self.page.locator(f'button[aria-label="go to page {n}"]').first
            if direct.count():
                self._api_json(lambda: direct.click())
            else:
                self.next_page()
            guard += 1
            self.pause()
        while self.current_page() > n and guard < 200:
            prev = self.page.locator('button[aria-label="go to previous page"]').first
            self._api_json(lambda: prev.click())
            guard += 1

    def details_buttons(self):
        return self.page.locator("button", has_text=re.compile(r"^\s*التفاصيل\s*$"))

    def open_details(self, index):
        """يفتح تفاصيل البطاقة رقم index ويرجع (الرابط، نص الصفحة)."""
        btns = self.details_buttons()
        btns.nth(index).scroll_into_view_if_needed()
        btns.nth(index).click()
        self.page.wait_for_url(re.compile(r".*/JobDetails\?.*Param=.+"), timeout=45000)
        self.page.wait_for_selector("text=الرقم التعريفي للإعلان", timeout=45000)
        self.page.wait_for_timeout(700)
        url = self.page.url
        text = self.page.inner_text("body")
        return url, text

    def back_to_list(self, keyword, page_no):
        self.page.go_back(wait_until="domcontentloaded")
        try:
            self.page.wait_for_selector("button.pagination-button", timeout=30000)
            self.page.wait_for_timeout(1500)
        except PWTimeout:
            pass
        # إذا ضاع البحث نعيده من جديد
        if self.page.locator(SEARCH_INPUT).input_value() != keyword:
            self.open_list()
            self.search(keyword)
        self.goto_page(page_no)


# ----------------------------------------------------------------- التشغيل الرئيسي
def run():
    cfg = load_config()
    db = load_db()
    exclude = cfg.get("exclude_title_words", [])
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    new_ids = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=cfg.get("headless", True))
        ctx = browser.new_context(locale="ar-SA", viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        site = Jadarat(page, cfg.get("delay_seconds", 2))

        for kw in cfg["keywords"]:
            log.info("=== البحث عن: %s", kw)
            try:
                site.open_list()
                data = site.search(kw)
            except Exception as e:
                log.error("فشل البحث عن %s: %s", kw, e)
                continue

            total = int(data.get("Total") or 0)
            size = int(data.get("PageSize") or 12) or 12
            pages = min(math.ceil(total / size), cfg.get("max_pages_per_keyword", 30))
            log.info("النتائج: %s وظيفة في %s صفحة", total, pages)

            # 1) جمع القائمة من كل الصفحات
            pages_items = {}
            page_no = 1
            while data and page_no <= pages:
                pages_items[page_no] = data["Items"]["List"]
                if page_no == pages:
                    break
                site.pause()
                try:
                    data = site.next_page()
                except Exception as e:
                    log.warning("تعذر الانتقال للصفحة %s: %s", page_no + 1, e)
                    break
                page_no += 1

            # 2) فتح تفاصيل الوظائف الجديدة فقط
            for pno, items in pages_items.items():
                pending = []
                for idx, it in enumerate(items):
                    job = parse_list_item(it, kw)
                    if not job["id"]:
                        continue
                    if any(w in job["title"] for w in exclude) or job_filter.title_clearly_irrelevant(job["title"]):
                        continue
                    if job["id"] in db:
                        if kw not in db[job["id"]]["keywords"]:
                            db[job["id"]]["keywords"].append(kw)
                        db[job["id"]]["last_seen"] = now
                        continue
                    pending.append((idx, job))

                if not pending:
                    continue
                site.goto_page(pno)
                for idx, job in pending:
                    try:
                        site.pause()
                        url, text = site.open_details(idx)
                        job.update(parse_details(text))
                        job["url"] = url
                    except Exception as e:
                        log.warning("تعذر فتح تفاصيل %s: %s", job["title"], e)
                        job["url"] = ""
                    job["category"] = job_filter.classify(job, exclude)
                    job["first_seen"] = now
                    job["last_seen"] = now
                    db[job["id"]] = job
                    new_ids.append(job["id"])
                    log.info("جديد: %s - %s", job["title"], job["company"])
                    save_db(db)
                    try:
                        if page.url.find("/JobDetails") != -1:
                            site.back_to_list(kw, pno)
                    except Exception as e:
                        log.warning("مشكلة في الرجوع للقائمة: %s", e)
                        site.open_list()
                        site.search(kw)
                        site.goto_page(pno)

        browser.close()

    save_db(db)
    log.info("انتهى الجلب. وظائف جديدة: %s | الإجمالي: %s", len(new_ids), len(db))

    wanted_new = [i for i in new_ids if job_filter.is_wanted(db[i], cfg)[0]]
    log.info("الوظائف الجديدة ضمن المجالات المختارة: %s", len(wanted_new))
    from excel_export import export_excel
    wanted_db = {k: v for k, v in db.items() if job_filter.is_wanted(v, cfg)[0]}
    for v in wanted_db.values():
        v["category"] = job_filter.classify(v, exclude)
    path = export_excel(wanted_db, wanted_new, BASE_DIR / cfg.get("excel_file", "jobs.xlsx"))
    log.info("تم حفظ الملف: %s", path)
    publish_site(wanted_db, wanted_new)

    if wanted_new and cfg.get("telegram_enabled"):
        try:
            from notifier_telegram import notify_new_jobs
            notify_new_jobs([db[i] for i in wanted_new])
        except Exception as e:
            log.error("فشل إرسال تنبيه تيليجرام: %s", e)


SITE_FIELDS = [
    "id", "title", "company", "cities", "category", "salary", "open_positions", "start_date", "end_date",
    "end_date_hijri", "work_type", "sector", "gender", "official_title", "description", "duties",
    "qualifications", "experience", "languages", "skills", "skills_tags", "ad_number", "url",
    "keywords", "first_seen",
]


def publish_site(wanted_db, new_ids):
    """يجهّز بيانات الموقع الثابت: يكتبها في docs/ إن وجد، ويرفعها لـ GitHub إن ضُبط التوكن."""
    jobs = [{f: j.get(f, "") for f in SITE_FIELDS} for j in wanted_db.values()]
    payload = {
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "new_ids": list(new_ids),
        "jobs": jobs,
    }
    json_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    from excel_export import export_excel
    xlsx_path = DATA_DIR / "site_jobs.xlsx"
    try:
        export_excel(wanted_db, new_ids, xlsx_path)
        xlsx_bytes = xlsx_path.read_bytes()
    except Exception as e:
        log.warning("تعذر إنشاء ملف Excel للموقع: %s", e)
        xlsx_bytes = None

    docs = BASE_DIR / "docs"
    if docs.exists():
        (docs / "jobs.json").write_bytes(json_bytes)
        if xlsx_bytes:
            (docs / "jobs.xlsx").write_bytes(xlsx_bytes)
        log.info("تم تحديث بيانات الموقع في docs: %s وظيفة", len(jobs))

    if os.getenv("GITHUB_ACTIONS") != "true":
        try:
            from publish_github import publish
            files = {"docs/jobs.json": json_bytes}
            if xlsx_bytes:
                files["docs/jobs.xlsx"] = xlsx_bytes
            publish(files, f"تحديث الوظائف {payload['updated']}")
        except Exception as e:
            log.error("فشل رفع النتائج لـ GitHub: %s", e)


def run_locked():
    """يمنع تشغيل نسختين في نفس الوقت (مثلاً الجدولة اليومية + زر بحث الآن)."""
    if os.getenv("GITHUB_ACTIONS") != "true" and LOCK_FILE.exists() and time.time() - LOCK_FILE.stat().st_mtime < 3 * 3600:
        log.warning("فيه بحث شغّال حالياً، تم إلغاء هذا التشغيل.")
        return
    LOCK_FILE.write_text(str(datetime.now()), encoding="utf-8")
    try:
        try:
            run()
        except Exception as e:
            log.exception("فشل بحث جدارات: %s", e)
        try:
            import other_sites
            other_sites.run()
        except Exception as e:
            log.exception("فشل جلب المواقع الأخرى: %s", e)
    finally:
        try:
            LOCK_FILE.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    run_locked()
