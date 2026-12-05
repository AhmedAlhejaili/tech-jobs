# -*- coding: utf-8 -*-
"""
تخصيص السيرة الذاتية لكل وظيفة باستخدام الذكاء الاصطناعي،
وتصديرها إلى PDF أو Word.

مزوّد الذكاء الاصطناعي يُضبط من ملف .env:
  AI_PROVIDER=gemini            (أو anthropic، أو openai للمزودات المتوافقة مثل LM Studio المحلي)
  GEMINI_API_KEY=...
  ANTHROPIC_API_KEY=...
  ANTHROPIC_MODEL=claude-sonnet-5-5
  OPENAI_BASE_URL=http://localhost:1234/v1
  OPENAI_API_KEY=lm-studio
  OPENAI_MODEL=...
"""
import html
import json
import os
import re
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
CV_DIR = BASE_DIR / "data" / "cv"
TAILORED_DIR = CV_DIR / "tailored"
OUT_DIR = CV_DIR / "output"
for d in (CV_DIR, TAILORED_DIR, OUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

CV_TEXT_FILE = CV_DIR / "cv_text.txt"
CV_META_FILE = CV_DIR / "meta.json"


# ================================================================ قراءة السيرة
def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        text = "\n".join((p.extract_text() or "") for p in reader.pages)
    elif ext == ".docx":
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        text = "\n".join(parts)
    elif ext == ".txt":
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        raise ValueError("الصيغ المدعومة: PDF أو DOCX أو TXT")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 80:
        raise ValueError("ما قدرت أقرأ نص كافي من الملف. لو الـ PDF عبارة عن صورة (سكان)، ارفع نسخة Word.")
    return text


def save_cv(upload_path: Path, original_name: str):
    text = extract_text(upload_path)
    CV_TEXT_FILE.write_text(text, encoding="utf-8")
    meta = {"file": upload_path.name, "original_name": original_name, "chars": len(text)}
    CV_META_FILE.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    # السيرة تغيرت: نحذف التخصيصات القديمة
    for f in TAILORED_DIR.glob("*.json"):
        f.unlink()
    return meta


def cv_status():
    if CV_TEXT_FILE.exists() and CV_META_FILE.exists():
        meta = json.loads(CV_META_FILE.read_text(encoding="utf-8"))
        meta["uploaded"] = True
        return meta
    return {"uploaded": False}


# ================================================================ الذكاء الاصطناعي
SYSTEM_PROMPT = """أنت خبير توظيف وكتابة سير ذاتية في السوق السعودي ومتخصص في أنظمة فرز السير (ATS).
مهمتك: إعادة صياغة السيرة الذاتية للمرشح لتناسب وظيفة محددة.

قواعد صارمة:
1. لا تخترع أي معلومة: لا شهادات ولا جهات عمل ولا سنوات خبرة ولا مهارات غير موجودة في السيرة الأصلية.
2. مسموح: إعادة ترتيب الأقسام والمهارات، إبراز الخبرات الأقرب للوظيفة، إعادة صياغة النقاط بأفعال قوية واستخدام مصطلحات الإعلان الوظيفي حين تصف خبرة حقيقية موجودة فعلاً، كتابة ملخص مهني موجه للوظيفة، وحذف ما لا علاقة له إذا كان يطيل السيرة.
3. اكتب السيرة بنفس لغة السيرة الأصلية (عربي أو إنجليزي).
4. المتطلبات التي في الإعلان ولا يملكها المرشح ضعها في "gaps" فقط، ولا تضعها في السيرة.
5. أرجع JSON فقط بدون أي نص قبله أو بعده، بهذا الشكل:
{
 "language": "ar" أو "en",
 "name": "",
 "headline": "مسمى مهني موجه للوظيفة",
 "contact": ["الجوال", "البريد", "المدينة", "LinkedIn"...],
 "summary": "ملخص مهني 3-4 أسطر",
 "skills": ["..."],
 "experience": [{"role":"","company":"","period":"","location":"","bullets":["..."]}],
 "education": [{"degree":"","school":"","period":"","details":""}],
 "certifications": ["..."],
 "projects": [{"name":"","description":""}],
 "languages": ["..."],
 "extra_sections": [{"title":"","items":["..."]}],
 "changes": ["ماذا عدّلت ولماذا، بالعربي، 3-6 نقاط"],
 "gaps": ["متطلبات في الإعلان غير موجودة في السيرة، بالعربي"],
 "match_score": رقم من 0 إلى 100 يمثل مدى مطابقة المرشح للوظيفة
}
اترك أي قسم فارغاً [] إذا لم يوجد في السيرة الأصلية."""


def _job_text(job):
    fields = [
        ("المسمى", "title"), ("الجهة", "company"), ("المدينة", "cities"),
        ("المسمى حسب التصنيف", "official_title"), ("الوصف", "description"),
        ("المهام", "duties"), ("المؤهلات", "qualifications"), ("الخبرة", "experience"),
        ("اللغة", "languages"), ("المهارات", "skills"), ("مهارات إضافية", "skills_tags"),
    ]
    return "\n".join(f"{label}: {job.get(k)}" for label, k in fields if job.get(k))


def _post_json(url, headers, body, timeout=180):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if "credit balance is too low" in body:
            raise RuntimeError("رصيد حساب Anthropic API غير كافٍ. اشحن الرصيد من console.anthropic.com ← Plans & Billing، أو استخدم LM Studio المجاني (AI_PROVIDER=openai في ملف .env).")
        if e.code == 401 or "API_KEY_INVALID" in body or "API key not valid" in body:
            raise RuntimeError("مفتاح الذكاء الاصطناعي غير صحيح أو ملغى. راجع المفتاح في ملف .env.")
        if e.code == 429:
            raise RuntimeError("تجاوزت حد الطلبات المسموح مؤقتاً. انتظر دقيقة وجرّب مرة ثانية.")
        if e.code in (500, 502, 503, 529):
            raise RuntimeError("خدمة الذكاء الاصطناعي مشغولة حالياً. جرّب بعد قليل.")
        raise RuntimeError(f"خطأ من مزوّد الذكاء الاصطناعي ({e.code}): {body[:300]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"تعذر الاتصال بمزوّد الذكاء الاصطناعي: {e.reason}. لو تستخدم LM Studio تأكد إن Local Server شغّال.")


def _ask_llm(user_prompt, system=None, json_mode=True):
    load_dotenv(BASE_DIR / ".env", override=True)
    provider = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
    system = system or SYSTEM_PROMPT

    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("أضف GEMINI_API_KEY في ملف .env (مفتاح مجاني من aistudio.google.com/apikey)")
        model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"maxOutputTokens": 16384, "temperature": 0.3,
                                 **({"responseMimeType": "application/json"} if json_mode else {})},
        }
        url = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
        try:
            res = _post_json(url.format(model), {"x-goog-api-key": key}, body)
        except RuntimeError as e:
            if "(404)" in str(e) and not os.getenv("GEMINI_MODEL", "").strip():
                res = _post_json(url.format("gemini-flash-latest"), {"x-goog-api-key": key}, body)
            else:
                raise
        cand = (res.get("candidates") or [{}])[0]
        return "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []) if not p.get("thought"))

    if provider == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not key:
            raise RuntimeError("أضف ANTHROPIC_API_KEY في ملف .env (أو غيّر AI_PROVIDER إلى openai لاستخدام LM Studio)")
        res = _post_json(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            {
                "model": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
                "max_tokens": 6000,
                "system": system,
                "messages": [{"role": "user", "content": user_prompt}],
            },
        )
        return "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")

    if provider == "openai":
        base = os.getenv("OPENAI_BASE_URL", "http://localhost:1234/v1").rstrip("/")
        key = os.getenv("OPENAI_API_KEY", "lm-studio")
        res = _post_json(
            f"{base}/chat/completions",
            {"Authorization": f"Bearer {key}"},
            {
                "model": os.getenv("OPENAI_MODEL", "local-model"),
                "temperature": 0.3,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user_prompt}],
            },
            timeout=600,
        )
        return res["choices"][0]["message"]["content"]

    raise RuntimeError("قيمة AI_PROVIDER لازم تكون gemini أو anthropic أو openai")


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise RuntimeError("رد الذكاء الاصطناعي ما كان بصيغة صحيحة، جرّب مرة ثانية.")
    return json.loads(text[start:end + 1])


def _safe_id(job_id):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(job_id))


def tailor(job, force=False):
    if not CV_TEXT_FILE.exists():
        raise RuntimeError("ارفع سيرتك الذاتية أولاً")
    cache = TAILORED_DIR / f"{_safe_id(job['id'])}.json"
    if cache.exists() and not force:
        return json.loads(cache.read_text(encoding="utf-8"))

    cv_text = CV_TEXT_FILE.read_text(encoding="utf-8")
    prompt = f"""# الوظيفة المستهدفة
{_job_text(job)}

# السيرة الذاتية الأصلية للمرشح
{cv_text}

أعد صياغة السيرة لتناسب هذه الوظيفة وفق القواعد، وأرجع JSON فقط."""
    cv = _parse_json(_ask_llm(prompt))
    cv["job_title"] = job.get("title", "")
    cv["job_company"] = job.get("company", "")
    cache.write_text(json.dumps(cv, ensure_ascii=False, indent=1), encoding="utf-8")
    return cv


# ================================================================ HTML / PDF
def _labels(lang):
    if lang == "en":
        return {"summary": "Professional Summary", "skills": "Skills", "experience": "Experience",
                "education": "Education", "certifications": "Certifications", "projects": "Projects",
                "languages": "Languages"}
    return {"summary": "الملخص المهني", "skills": "المهارات", "experience": "الخبرات العملية",
            "education": "التعليم", "certifications": "الشهادات والدورات", "projects": "المشاريع",
            "languages": "اللغات"}


def render_html(cv):
    lang = cv.get("language", "ar")
    rtl = lang != "en"
    L = _labels(lang)
    e = lambda s: html.escape(str(s or ""))

    def section(title, body):
        return f'<section><h2>{e(title)}</h2>{body}</section>' if body else ""

    exp = "".join(
        f'<div class="item"><div class="row"><b>{e(x.get("role"))}</b><span>{e(x.get("period"))}</span></div>'
        f'<div class="sub">{e(x.get("company"))}{" · " + e(x.get("location")) if x.get("location") else ""}</div>'
        f'<ul>{"".join(f"<li>{e(b)}</li>" for b in x.get("bullets", []))}</ul></div>'
        for x in cv.get("experience", []))
    edu = "".join(
        f'<div class="item"><div class="row"><b>{e(x.get("degree"))}</b><span>{e(x.get("period"))}</span></div>'
        f'<div class="sub">{e(x.get("school"))}</div>{("<p>" + e(x.get("details")) + "</p>") if x.get("details") else ""}</div>'
        for x in cv.get("education", []))
    proj = "".join(f'<div class="item"><b>{e(p.get("name"))}</b><p>{e(p.get("description"))}</p></div>'
                   for p in cv.get("projects", []))
    chips = lambda arr: '<div class="chips">' + "".join(f"<span>{e(s)}</span>" for s in arr) + "</div>" if arr else ""
    lst = lambda arr: "<ul>" + "".join(f"<li>{e(s)}</li>" for s in arr) + "</ul>" if arr else ""
    extra = "".join(section(s.get("title", ""), lst(s.get("items", []))) for s in cv.get("extra_sections", []))

    return f"""<!DOCTYPE html><html lang="{lang}" dir="{'rtl' if rtl else 'ltr'}"><head><meta charset="utf-8">
<style>
@page {{ size: A4; margin: 14mm 15mm; }}
body {{ font-family: "Segoe UI", Tahoma, Arial, sans-serif; color:#1b2430; font-size:10.5pt; line-height:1.55; margin:0 }}
header {{ border-bottom:3px solid #0f6b5c; padding-bottom:8px; margin-bottom:10px }}
h1 {{ margin:0; font-size:21pt; color:#0f6b5c }}
.headline {{ font-size:12pt; font-weight:600; margin-top:2px }}
.contact {{ color:#555; font-size:9.5pt; margin-top:4px }}
.contact span:not(:last-child)::after {{ content:"  |  "; color:#bbb }}
h2 {{ font-size:12pt; color:#0f6b5c; border-bottom:1px solid #d6e4e0; padding-bottom:2px; margin:12px 0 6px }}
.item {{ margin-bottom:8px; page-break-inside:avoid }}
.row {{ display:flex; justify-content:space-between; gap:10px }}
.row span {{ color:#666; font-size:9.5pt; white-space:nowrap }}
.sub {{ color:#555; font-size:9.5pt }}
ul {{ margin:3px 0 0; padding-inline-start:18px }} li {{ margin-bottom:2px }}
p {{ margin:2px 0 }}
.chips {{ display:flex; flex-wrap:wrap; gap:5px }}
.chips span {{ background:#e3f2ef; color:#0b5348; border-radius:4px; padding:1px 8px; font-size:9.5pt }}
</style></head><body>
<header><h1>{e(cv.get("name"))}</h1><div class="headline">{e(cv.get("headline"))}</div>
<div class="contact">{"".join(f"<span>{e(c)}</span>" for c in cv.get("contact", []))}</div></header>
{section(L["summary"], f"<p>{e(cv.get('summary'))}</p>" if cv.get("summary") else "")}
{section(L["skills"], chips(cv.get("skills", [])))}
{section(L["experience"], exp)}
{section(L["education"], edu)}
{section(L["certifications"], lst(cv.get("certifications", [])))}
{section(L["projects"], proj)}
{section(L["languages"], chips(cv.get("languages", [])))}
{extra}
</body></html>"""


def _file_base(cv, job_id):
    name = re.sub(r'[\\/:*?"<>|]+', "", cv.get("name") or "CV").strip() or "CV"
    title = re.sub(r'[\\/:*?"<>|]+', "", cv.get("job_title") or "").strip()[:40]
    return f"{name} - {title}" if title else name


def to_pdf(cv, job_id):
    from playwright.sync_api import sync_playwright
    out = OUT_DIR / f"{_safe_id(job_id)}.pdf"
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        page.set_content(render_html(cv), wait_until="load")
        page.pdf(path=str(out), format="A4", print_background=True, prefer_css_page_size=True)
        b.close()
    return out, _file_base(cv, job_id) + ".pdf"


# ================================================================ Word
def to_docx(cv, job_id):
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor, Cm

    rtl = cv.get("language", "ar") != "en"
    L = _labels(cv.get("language", "ar"))
    GREEN = RGBColor(0x0F, 0x6B, 0x5C)

    d = docx.Document()
    for s in d.sections:
        s.top_margin = s.bottom_margin = Cm(1.5)
        s.left_margin = s.right_margin = Cm(1.7)
    st = d.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:cs"), "Arial")

    def set_rtl(par):
        if not rtl:
            return
        pPr = par._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        bidi.set(qn("w:val"), "1")
        # ترتيب العناصر مهم في OOXML: bidi يأتي قبل spacing/jc
        anchor = None
        for tag in ("w:spacing", "w:ind", "w:jc", "w:rPr"):
            anchor = pPr.find(qn(tag))
            if anchor is not None:
                break
        if anchor is not None:
            anchor.addprevious(bidi)
        else:
            pPr.append(bidi)

    def run(par, text, bold=False, size=None, color=None):
        r = par.add_run(str(text or ""))
        r.bold = bold
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color
        if rtl:
            rPr = r._r.get_or_add_rPr()
            rtl_el = OxmlElement("w:rtl")
            rtl_el.set(qn("w:val"), "1")
            rPr.append(rtl_el)
            if bold:
                bcs = OxmlElement("w:bCs")
                rPr.append(bcs)
            if size:
                szcs = OxmlElement("w:szCs")
                szcs.set(qn("w:val"), str(int(size * 2)))
                rPr.append(szcs)
        return r

    def para(text="", bold=False, size=None, color=None, space_after=2):
        p = d.add_paragraph()
        set_rtl(p)
        p.paragraph_format.space_after = Pt(space_after)
        if text:
            run(p, text, bold, size, color)
        return p

    def heading(text):
        p = para(text, bold=True, size=12.5, color=GREEN, space_after=3)
        p.paragraph_format.space_before = Pt(9)
        pPr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for k, v in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "B9D7D0")):
            bottom.set(qn(f"w:{k}"), v)
        bdr.append(bottom)
        first = pPr.find(qn("w:bidi"))
        if first is not None:
            first.addprevious(bdr)
        else:
            pPr.append(bdr)

    def bullet(text):
        p = d.add_paragraph(style="List Bullet")
        set_rtl(p)
        p.paragraph_format.space_after = Pt(1)
        run(p, text)

    para(cv.get("name"), bold=True, size=20, color=GREEN, space_after=0)
    if cv.get("headline"):
        para(cv["headline"], bold=True, size=12, space_after=0)
    if cv.get("contact"):
        para("  |  ".join(cv["contact"]), size=9.5, color=RGBColor(0x55, 0x55, 0x55), space_after=6)

    if cv.get("summary"):
        heading(L["summary"]); para(cv["summary"])
    if cv.get("skills"):
        heading(L["skills"]); para("  •  ".join(cv["skills"]))
    if cv.get("experience"):
        heading(L["experience"])
        for x in cv["experience"]:
            p = para(space_after=0)
            run(p, x.get("role"), bold=True)
            if x.get("period"):
                run(p, f"   ({x['period']})", size=9.5, color=RGBColor(0x66, 0x66, 0x66))
            sub = " · ".join(v for v in (x.get("company"), x.get("location")) if v)
            if sub:
                para(sub, size=9.5, color=RGBColor(0x55, 0x55, 0x55), space_after=1)
            for b in x.get("bullets", []):
                bullet(b)
    if cv.get("education"):
        heading(L["education"])
        for x in cv["education"]:
            p = para(space_after=0)
            run(p, x.get("degree"), bold=True)
            if x.get("period"):
                run(p, f"   ({x['period']})", size=9.5, color=RGBColor(0x66, 0x66, 0x66))
            if x.get("school"):
                para(x["school"], size=9.5, color=RGBColor(0x55, 0x55, 0x55), space_after=1)
            if x.get("details"):
                para(x["details"])
    if cv.get("certifications"):
        heading(L["certifications"])
        for c in cv["certifications"]:
            bullet(c)
    if cv.get("projects"):
        heading(L["projects"])
        for pr in cv["projects"]:
            p = para(space_after=0); run(p, pr.get("name"), bold=True)
            if pr.get("description"):
                para(pr["description"])
    if cv.get("languages"):
        heading(L["languages"]); para("  •  ".join(cv["languages"]))
    for s in cv.get("extra_sections", []):
        if s.get("items"):
            heading(s.get("title", ""))
            for it in s["items"]:
                bullet(it)

    out = OUT_DIR / f"{_safe_id(job_id)}.docx"
    d.save(str(out))
    return out, _file_base(cv, job_id) + ".docx"
