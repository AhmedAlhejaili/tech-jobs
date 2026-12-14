# -*- coding: utf-8 -*-
"""
جلب وظائف الحاسب من مواقع توظيف أخرى غير جدارات
(مثل بوابة توظيف الهيئة الملكية للجبيل وينبع، أو صفحة الوظائف في موقع أي شركة).

- قائمة المواقع في docs/sites.json داخل المستودع. تضيفها من الموقع (زر «إضافة موقع»)
  أو تكتبها يدوياً في الملف.
- يفتح كل موقع بمتصفح حقيقي (Playwright) عشان المواقع اللي تحمّل الوظائف بالجافاسكربت.
- يستخرج قائمة الوظائف بالذكاء الاصطناعي إذا ضُبط مفتاح في .env، وإلا بطريقة تلقائية من الروابط.
- يفتح كل وظيفة تقنية جديدة ويحفظ نص إعلانها، ثم يرفع النتائج للموقع (docs/other_jobs.json)
  ويرسل تنبيه تيليجرام بالجديد.

التشغيل لحاله:  .venv\\Scripts\\python.exe other_sites.py
ويشتغل تلقائياً بعد بحث جدارات اليومي.
"""
import hashlib
import json
import logging
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

from dotenv import load_dotenv

import job_filter

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_FILE = DATA_DIR / "other_jobs_db.json"
SITES_PATH = "docs/sites.json"
OUT_PATH = "docs/other_jobs.json"
log = logging.getLogger("jadarat")

MAX_PAGES = 3          # صفحات القائمة لكل موقع
MAX_DETAILS = 40       # أقصى عدد إعلانات جديدة تُفتح لكل موقع في التشغيل الواحد
GENERIC_LINK = re.compile(
    r"^(تفاصيل(\s*الوظيفة)?|التفاصيل|تقدم(\s*الآن)?|قدّم(\s*الآن)?|التقديم|اقرأ المزيد|المزيد|عرض|"
    r"apply(\s*now)?|details|view|more|read more|learn more|see more|"
    r"عربي|العربية|english|en|ar|اللغة|language|تسجيل الدخول|login|sign in|careers?|الوظائف|وظائف|jobs?(\s*\d+)?|"
    r"skip.*|تجاوز.*|التبديل إلى.*|switch to.*|our story|about( us)?|media hub|home|الرئيسية|"
    r"jobs powered by.*|go to.*|sign up|sitemap|search jobs|ابحث عن وظيفة|البحث عن وظيفة|view all jobs|عرض كل الوظائف)$", re.I)
# كلمات لازم تكون في بطاقة الوظيفة (عشان ما نحسب الأخبار والخدمات وظائف)
JOB_SIGNAL = re.compile(r"(وظيف|الخبرة|خبرة|المؤهل|التقديم|تقدم|دوام|عقد|شاغر|"
                        r"job|experience|qualification|apply|full[- ]time|vacanc|position|requisition)", re.I)
JOB_HREF = re.compile(r"/(jobs?|vacanc|opening|position|requisition|wazaif|وظائف|وظيفة)", re.I)
# منصات توظيف معروفة: أي رابط فيه رقم أو معرّف طويل غالباً إعلان وظيفة
ATS_HOST = re.compile(r"(lever\.co|workable\.com|icims\.com|greenhouse\.io|smartrecruiters\.com|bamboohr\.com|"
                      r"recruitee\.com|teamtailor\.com|zohorecruit|oraclecloud\.com|myworkdayjobs\.com|"
                      r"successfactors|sapsf\.com|taleo\.net|talentera\.com|jobvite\.com|breezy\.hr|personio)", re.I)
NON_JOB_EXTRA = re.compile(r"(news|blog|media|policy|story|support|talent-?community|sign-?up|sitemap|/join|\.pdf|objectstorage|/training|/events?/)", re.I)
ATS_ID = re.compile(r"(/j/[a-z0-9]{6,}|\d{3,}|[0-9a-f]{8}-[0-9a-f]{4}-|[0-9a-f]{20,})", re.I)
NON_JOB_HREF = re.compile(r"(job-search|search-results|login|register|signin|sign-in|faq|privacy|terms|"
                          r"feedback|contact|site-map|sitemap|job-application|/apply)", re.I)

EXTRACT_SYSTEM = """أنت مساعد يستخرج قائمة الوظائف من صفحة موقع توظيف.
القواعد:
1. استخرج الوظائف المعروضة في الصفحة فقط، ولا تخترع أي وظيفة أو معلومة.
2. رابط كل وظيفة لازم يكون رقمه من قائمة الروابط المرقمة [n]. إذا ما لها رابط خاص، اكتب -1.
3. next_page: رقم رابط الصفحة التالية من نتائج الوظائف إن وجد، وإلا -1.
4. أرجع JSON فقط بهذا الشكل:
{"jobs":[{"title":"","link":-1,"company":"","city":"","date":"","deadline":""}],"next_page":-1}"""


def _id(url, title):
    return "o-" + hashlib.sha1(f"{url}|{title}".encode("utf-8")).hexdigest()[:16]


def _host(url):
    return urlparse(url).hostname.replace("www.", "") if url else ""


# ----------------------------------------------------------------- قائمة المواقع
def load_sites():
    """من المستودع أولاً (عشان المواقع المضافة من الموقع)، وإلا من الملف المحلي."""
    load_dotenv(BASE_DIR / ".env")
    repo = os.getenv("GITHUB_REPO", "AhmedAlhejaili/tech-jobs").strip()
    token = os.getenv("GITHUB_TOKEN", "").strip()
    data = None
    try:
        if token:
            req = urllib.request.Request(f"https://api.github.com/repos/{repo}/contents/{SITES_PATH}?ref=main", headers={
                "Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json",
                "User-Agent": "tech-jobs"})
        else:
            req = urllib.request.Request(f"https://raw.githubusercontent.com/{repo}/main/{SITES_PATH}",
                                         headers={"User-Agent": "tech-jobs"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        (BASE_DIR / SITES_PATH).parent.mkdir(exist_ok=True)
        (BASE_DIR / SITES_PATH).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.warning("تعذر قراءة قائمة المواقع من GitHub (%s)، أستخدم النسخة المحلية.", e)
        try:
            data = json.loads((BASE_DIR / SITES_PATH).read_text(encoding="utf-8"))
        except Exception:
            data = {"sites": []}
    sites = [s for s in data.get("sites", []) if s.get("url", "").startswith("http")]
    for s in sites:
        s.setdefault("name", _host(s["url"]))
        s["id"] = s.get("id") or hashlib.sha1(s["url"].encode()).hexdigest()[:10]
    return sites


# ----------------------------------------------------------------- قراءة الصفحات
def _goto(page, url, timeout=60000):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    except Exception as e:
        # بعض المواقع تحوّل لصفحة ثانية أثناء التحميل: نكمل على الصفحة اللي وصلنا لها
        if "interrupted by another navigation" not in str(e):
            raise
        page.wait_for_load_state("domcontentloaded", timeout=timeout)


def read_page(page, url):
    _goto(page, url)
    return page_snapshot(page, wait=True)


def page_snapshot(page, wait=False):
    if not wait:
        return _snapshot(page)
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    for _ in range(4):  # بعض المواقع تحمّل باقي الوظائف عند النزول
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(700)
    return _snapshot(page)


LINKS_JS = """() => {
        const seen = new Set(), out = [];
        for (const a of document.querySelectorAll('a[href]')) {
            const h = a.href, t = (a.innerText || a.getAttribute('aria-label') || a.title || '').replace(/\\s+/g,' ').trim();
            if (!/^https?:/.test(h) || !t) continue;
            const k = h + '|' + t; if (seen.has(k)) continue; seen.add(k);
            let ctx = '', el = a;
            for (let i = 0; i < 4 && el; i++) { el = el.parentElement; if (el && el.innerText.length > t.length + 15) { ctx = el.innerText; break; } }
            out.push({t: t.slice(0, 160), h, ctx: ctx.replace(/\\s+/g,' ').trim().slice(0, 300)});
        }
        return out;
    }"""


def _snapshot(page):
    # الروابط من الصفحة ومن الإطارات الداخلية (مثل iCIMS اللي يعرض الوظائف داخل iframe)
    links, seen = [], set()
    for fr in page.frames:
        try:
            for l in fr.evaluate(LINKS_JS):
                k = l["h"] + "|" + l["t"]
                if k not in seen:
                    seen.add(k)
                    links.append(l)
        except Exception:
            pass
    # بطاقات الوظائف اللي ما فيها روابط (زر «تفاصيل» بدل رابط)، مثل موقع سدايا
    cards = page.evaluate("""() => {
        const BTN = /(تفاصيل|التفاصيل|عرض الوظيفة|تقدم|قدّم|التقديم|details|view job|apply)/i;
        const btns = [...document.querySelectorAll('a,button,[role=button]')].filter(e => BTN.test((e.innerText||'').trim()) && (e.innerText||'').trim().length < 30);
        const count = el => btns.filter(b => el.contains(b)).length;
        const seen = new Set(), out = [];
        for (const b of btns) {
            let card = b;
            while (card.parentElement && card.parentElement !== document.body && count(card.parentElement) === 1) card = card.parentElement;
            if (seen.has(card) || card === b) continue; seen.add(card);
            const text = (card.innerText || '').trim();
            if (text.length < 15 || text.length > 3000) continue;
            const h = card.querySelector('h1,h2,h3,h4,h5,h6,[class*=title]');
            const a = [...card.querySelectorAll('a[href]')].find(x => /^https?:/.test(x.href) && !/#$/.test(x.href));
            out.push({title: h ? h.innerText.trim() : '', text: text.slice(0, 1500), h: a ? a.href : ''});
        }
        return out;
    }""")
    text = page.evaluate("() => (document.querySelector('main') || document.body).innerText")
    return links, cards, re.sub(r"\n\s*\n+", "\n", text or "")


def _ai_ready():
    load_dotenv(BASE_DIR / ".env", override=True)
    prov = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
    if prov == "gemini":
        return bool(os.getenv("GEMINI_API_KEY", "").strip())
    if prov == "anthropic":
        return bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    return prov == "openai"


def extract_ai(url, links, text):
    from cv_tailor import _ask_llm, _parse_json
    L = links[:250]
    numbered = "\n".join(f"[{i}] {l['t']} -> {l['h']}" for i, l in enumerate(L))
    prompt = f"رابط الصفحة: {url}\n\n# نص الصفحة\n{text[:9000]}\n\n# الروابط المرقمة\n{numbered}\n\nاستخرج الوظائف وأرجع JSON فقط."
    d = _parse_json(_ask_llm(prompt, system=EXTRACT_SYSTEM))
    jobs = []
    for j in d.get("jobs", []):
        title = str(j.get("title") or "").strip()
        if not title:
            continue
        i = j.get("link", -1)
        link = L[i]["h"] if isinstance(i, int) and 0 <= i < len(L) else ""
        jobs.append({"title": title, "url": link, "company": j.get("company") or "", "cities": j.get("city") or "",
                     "date": j.get("date") or "", "deadline": j.get("deadline") or ""})
    n = d.get("next_page", -1)
    nxt = L[n]["h"] if isinstance(n, int) and 0 <= n < len(L) else ""
    return jobs, nxt


def extract_links(url, links):
    """بدون ذكاء اصطناعي: روابط شكلها روابط إعلانات وظائف."""
    host = _host(url)
    by_href = {}
    for l in links:
        h = l["h"].split("#")[0]
        if (_host(h) != host and not ATS_HOST.search(h)) or h.rstrip("/") == url.rstrip("/"):
            continue
        pu = urlparse(h)
        path, tail = pu.path, pu.path + "?" + pu.query
        segs = [x for x in path.split("/") if x]
        has_id = bool(ATS_ID.search(tail))
        is_job = (JOB_HREF.search(path) and (has_id or len(segs) >= 3)) or (ATS_HOST.search(pu.hostname or "") and has_id)
        if not is_job or NON_JOB_HREF.search(h) or NON_JOB_EXTRA.search(tail):
            continue
        t = re.sub(r"^(title|job title|العنوان|المسمى( الوظيفي)?)\s*[:：]?\s+", "", l["t"], flags=re.I)
        if GENERIC_LINK.match(t) or len(t) < 3 or len(t) > 140:
            by_href.setdefault(h, None)
            continue
        if not by_href.get(h):
            by_href[h] = t
    jobs = [{"title": t, "url": h, "company": "", "cities": "", "date": "", "deadline": ""}
            for h, t in by_href.items() if t]
    nxt = ""
    for l in links:
        if re.fullmatch(r"(التالي|الصفحة التالية|next|›|»|>)", l["t"].strip(), re.I) and _host(l["h"]) == host:
            nxt = l["h"]
            break
    return jobs, nxt


SKIP_LINE = re.compile(r"(تم النشر|منذ|نشر في|الرقم الوظيفي|المستوى التعليمي|سنوات الخبرة|موقع العمل|posted|ago|job id)", re.I)


def extract_cards(url, cards):
    jobs = []
    if len(cards) < 2:  # بطاقة وحدة غالباً جزء من القائمة العلوية مو وظيفة
        return jobs
    for c in cards:
        title = (c.get("title") or "").strip().split("\n")[0]
        if not title or len(title) > 140:
            lines = [l.strip() for l in c["text"].split("\n") if l.strip()]
            title = next((l for l in lines if 3 <= len(l) <= 140 and not SKIP_LINE.search(l) and not GENERIC_LINK.match(l)), "")
        if not title or GENERIC_LINK.match(title) or not JOB_SIGNAL.search(c["text"]):
            continue
        jobs.append({"title": title, "url": c.get("h") or "", "company": "", "cities": "", "date": "", "deadline": "",
                     "description": c["text"]})
    return jobs


def read_details(page, url):
    try:
        _goto(page, url, timeout=45000)
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        text = page.evaluate("() => (document.querySelector('main, article, [role=main]') || document.body).innerText")
        text = re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", text or "")).strip()
        return text[:6000]
    except Exception as e:
        log.warning("تعذر فتح تفاصيل %s: %s", url, e)
        return ""


# ----------------------------------------------------------------- التشغيل
AI_OFF = [False]


def scrape_site(page, site, use_ai):
    found, url, seen_pages = [], site["url"], set()
    method = "ai" if use_ai else "links"
    for _ in range(MAX_PAGES):
        if not url or url in seen_pages:
            break
        seen_pages.add(url)
        links, cards, text = read_page(page, url)
        jobs, nxt = [], ""
        if use_ai and not AI_OFF[0]:
            try:
                try:
                    jobs, nxt = extract_ai(url, links, text)
                except Exception as e:
                    # المستوى المجاني في Gemini له حد للطلبات بالدقيقة: ننتظر ونعيد مرة وحدة
                    if not re.search(r"(تجاوزت حد|مشغولة|429|503)", str(e)):
                        raise
                    log.info("حد الطلبات في الذكاء الاصطناعي، أنتظر دقيقة ثم أعيد المحاولة لـ %s", site["name"])
                    page.wait_for_timeout(60000)
                    jobs, nxt = extract_ai(url, links, text)
            except Exception as e:
                log.warning("الاستخراج بالذكاء الاصطناعي فشل لـ %s (%s)، أجرّب الروابط.", site["name"], e)
                method = "links"
                if re.search(r"(رصيد|غير صحيح|ملغى|credit|invalid|401)", str(e)):
                    AI_OFF[0] = True  # مشكلة في المفتاح أو الرصيد: ما نعيد المحاولة مع باقي المواقع
                    log.warning("أوقفت الذكاء الاصطناعي لباقي المواقع في هذا التشغيل.")
        if not jobs:
            jobs, nxt = extract_links(url, links)
            if jobs:
                method = "links"
        if not jobs:
            jobs = extract_cards(url, cards)
            if jobs:
                method = "cards"
        if not jobs and not found:
            # بعض المواقع تتأخر في عرض الوظائف: ننتظر شوي ونقرأ الصفحة مرة ثانية
            page.wait_for_timeout(8000)
            links, cards, text = page_snapshot(page)
            jobs, nxt = extract_links(url, links)
            if not jobs:
                jobs = extract_cards(url, cards)
                method = "cards" if jobs else method
        for j in jobs:
            j["url"] = j["url"] or url
        found.extend(jobs)
        url = nxt
    uniq = {}
    for j in found:
        uniq.setdefault(_id(j["url"], j["title"]), j)
    return list(uniq.values()), method


def _friendly(e):
    m = str(e).split("\n")[0]
    if "ERR_NAME_NOT_RESOLVED" in m:
        return "الرابط غير موجود (اسم الموقع ما له عنوان). تأكد من الرابط."
    if "ERR_CERT" in m or "SSL" in m:
        return "شهادة أمان الموقع فيها مشكلة."
    if "Timeout" in m or "ERR_TIMED_OUT" in m:
        return "الموقع ما رد في الوقت المحدد، أو يحجب الطلبات الآلية."
    if "ERR_CONNECTION" in m:
        return "تعذر الاتصال بالموقع."
    return "تعذر فتح الموقع: " + m[:150]


def run():
    load_dotenv(BASE_DIR / ".env")
    sites = load_sites()
    if not sites:
        log.info("لا توجد مواقع إضافية في %s", SITES_PATH)
        publish({"updated": datetime.now().strftime("%Y-%m-%d %H:%M"), "new_ids": [], "sites": [], "jobs": []})
        return []
    cfg = json.loads((BASE_DIR / "config.json").read_text(encoding="utf-8"))
    try:
        db = json.loads(DB_FILE.read_text(encoding="utf-8"))
    except Exception:
        db = {}
    use_ai = _ai_ready()
    log.info("=== مواقع أخرى: %s موقع (الاستخراج: %s)", len(sites), "ذكاء اصطناعي" if use_ai else "روابط")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    new_ids, statuses, current = [], [], set()

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=cfg.get("headless", True))
        ctx = browser.new_context(locale="ar-SA", viewport={"width": 1366, "height": 900}, ignore_https_errors=True)
        for s in sites:
            page = ctx.new_page()  # صفحة جديدة لكل موقع عشان خطأ موقع ما يأثر على اللي بعده
            st = {"id": s["id"], "name": s["name"], "url": s["url"], "checked": now, "total": 0, "tech": 0, "error": ""}
            try:
                jobs, method = scrape_site(page, s, use_ai)
                st["method"] = method
                opened = 0
                for j in jobs:
                    jid = _id(j["url"], j["title"])
                    rec = db.get(jid)
                    if not rec:
                        rec = {"id": jid, "title": j["title"], "url": j["url"], "first_seen": now,
                               "cities": "", "description": "", "end_date": ""}
                    rec.update({k: v for k, v in j.items() if v})
                    rec.update({"site_id": s["id"], "site": s["name"], "company": rec.get("company") or s["name"],
                                "last_seen": now})
                    wanted, cat = job_filter.is_wanted(rec, cfg)
                    rec["category"] = cat
                    if wanted and not rec.get("description") and rec["url"] != s["url"] and opened < MAX_DETAILS:
                        rec["description"] = read_details(page, rec["url"])
                        opened += 1
                        wanted, cat = job_filter.is_wanted(rec, cfg)
                        rec["category"] = cat
                    if jid not in db and wanted:
                        new_ids.append(jid)
                    db[jid] = rec
                    current.add(jid)
                    st["total"] += 1
                    st["tech"] += 1 if wanted else 0
                if not jobs:
                    st["error"] = "ما لقيت وظائف في الصفحة. تأكد إن الرابط لصفحة قائمة الوظائف نفسها."
                log.info("%s: %s وظيفة، منها %s تقنية", s["name"], st["total"], st["tech"])
            except Exception as e:
                st["error"] = _friendly(e)
                log.error("فشل موقع %s: %s", s["name"], e)
                # نحتفظ بوظائفه السابقة إذا فشل الفتح مؤقتاً
                current.update(k for k, v in db.items() if v.get("site_id") == s["id"])
            finally:
                try:
                    page.close()
                except Exception:
                    pass
            statuses.append(st)
        browser.close()

    # الوظائف اللي اختفت من مواقعها أو مواقع محذوفة: تنشال
    site_ids = {s["id"] for s in sites}
    db = {k: v for k, v in db.items() if k in current and v.get("site_id") in site_ids}
    DB_FILE.write_text(json.dumps(db, ensure_ascii=False, indent=1), encoding="utf-8")

    jobs = list(db.values())  # كل الوظائف، والموقع يفلتر حسب المجال
    publish({"updated": now, "new_ids": new_ids, "sites": statuses, "jobs": jobs})

    if new_ids and cfg.get("telegram_enabled"):
        try:
            from notifier_telegram import notify_new_jobs
            notify_new_jobs([db[i] for i in new_ids])
        except Exception as e:
            log.error("فشل تنبيه تيليجرام للمواقع الأخرى: %s", e)
    return new_ids


def publish(payload):
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    docs = BASE_DIR / "docs"
    if docs.exists():
        (docs / "other_jobs.json").write_bytes(data)
    if os.getenv("GITHUB_ACTIONS") != "true":
        try:
            from publish_github import publish as gh
            gh({OUT_PATH: data}, f"تحديث وظائف المواقع الأخرى {payload['updated']}")
        except Exception as e:
            log.error("فشل رفع وظائف المواقع الأخرى لـ GitHub: %s", e)


if __name__ == "__main__":
    if not log.handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s",
                            handlers=[logging.StreamHandler(sys.stdout)])
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    run()
