# -*- coding: utf-8 -*-
"""
تصنيف الوظائف: هل هي من تخصصات الحاسب فعلاً؟ وفي أي مجال؟

بحث جدارات يطابق الكلمة في اسم الجهة والوصف أيضاً، فكلمة "شبكات" مثلاً
تجيب شبكات الري والكهرباء، و"تقنية المعلومات" تجيب بائعين في شركات تقنية.
هذا الملف يصنف كل وظيفة بناءً على مسماها والمسمى حسب التصنيف السعودي الموحد.
"""
import re

CATEGORIES = [
    "برمجة وتطوير",
    "أمن سيبراني",
    "بيانات وذكاء اصطناعي",
    "تقنية معلومات ودعم فني",
    "شبكات",
    "اتصالات",
]
IRRELEVANT = "غير ذي صلة"
DEFAULT_ENABLED = [c for c in CATEGORIES if c != "اتصالات"]


def _rx(*parts):
    return re.compile("|".join(parts), re.IGNORECASE)


# كلمات تعني أن الوظيفة ليست تقنية حتى لو ظهرت فيها كلمة "شبكات" أو "مطور"...
EXCLUDE = _rx(
    r"(?:^|[\s|])(?:ال)?ري(?:[\s|]|$)", r"شبكات\s*(?:ال)?ري", r"كهرب", r"مياه", r"حريق", r"صرف صحي",
    r"مسارات", r"مركبات", r"سائق", r"مخزن", r"مستودع", r"بائع", r"مبيعات", r"مندوب",
    r"خدم[ةه]\s*(?:ال)?عملاء", r"مطور\s*(?:ال)?[أا]عمال", r"تطوير\s*(?:ال)?[أا]عمال", r"سي\s*ان\s*سي", r"\bcnc\b",
    r"ميكانيك", r"مدني", r"مساعد\s*[إا]داري", r"مشتريات", r"سلام[ةه]", r"سريري", r"\bطب(?:ي|ية|يه)\b", r"مستلزمات",
    r"توليد\s*(?:ال)?طاق[ةه]", r"زراع", r"مفتش", r"مضخ", r"درفل", r"مدخل\S*\s*(?:ال)?بيانات",
    r"كهروميكانيك", r"الكتروميكانيك", r"تكييف", r"تبريد", r"لحام(?!.*ألياف)",
)

CYBER = _rx(r"سيبران", r"[أا]من\s*(?:ال)?معلومات", r"[أا]من\s*(?:ال)?شبكات", r"cyber", r"\bsoc\b", r"penetration")
PROGRAMMING = _rx(
    r"مبرمج", r"برمج", r"مطور", r"تطوير\s*(?:ال)?تطبيقات", r"تطوير\s*(?:ال)?برامج", r"تطوير\s*(?:ال)?مواقع",
    r"تطبيقات\s*(?:ال)?(?:محمول|جوال|ويب)", r"(?:مسؤول|مشرف|خبير|أخصائي|اخصائي)\s*تطبيقات",
    r"واجهات", r"developer", r"software", r"full\s*-?stack", r"back\s*-?end", r"front\s*-?end",
    r"devops", r"\bqa\b", r"اختبار\s*(?:ال)?برمجيات",
)
DATA = _rx(r"بيانات", r"ذكاء\s*اصطناعي", r"تعلم\s*(?:ال)?[آا]ل[ةه]", r"\bdata\b", r"\bai\b", r"machine\s*learning",
           r"\bbi\b", r"تحليل\s*(?:ال)?أعمال\s*(?:ال)?رقمي")
IT = _rx(
    r"تقني[ةه]\s*(?:ال)?معلومات", r"نظم\s*(?:ال)?معلومات", r"نظم\s*تقني[ةه]", r"(?<!م)حاسب", r"حاسوب", r"كمبيوتر",
    r"دعم\s*(?:ال)?فني", r"دعم\s*(?:ال)?تقني", r"سطح\s*(?:ال)?مكتب", r"\bit\b", r"\berp\b", r"اي\s*ار\s*بي",
    r"سحاب", r"cloud", r"خوادم", r"server", r"تحول\s*رقمي", r"[أا]نظم[ةه]\s*(?:ال)?معلومات",
)
NETWORK = _rx(r"شبك[ةه]", r"شبكات", r"network")
TELECOM = _rx(r"اتصالات", r"[اإ]تصال", r"سنترال", r"هاتف", r"[أا]لياف", r"ستالايت", r"لاسلكي", r"راديو")


def classify(job, extra_exclude=None):
    """يرجع اسم المجال، أو IRRELEVANT."""
    title = str(job.get("title") or "")
    official = str(job.get("official_title") or "")
    text = f"{title} | {official}"

    if EXCLUDE.search(text):
        # استثناء: لو المسمى الرسمي نفسه تقني صريح (مثل "مبرمج قاعدة بيانات") لا نستبعد
        if not (official and (PROGRAMMING.search(official) or CYBER.search(official)) and not EXCLUDE.search(official)):
            return IRRELEVANT
    if extra_exclude and any(w and w in text for w in extra_exclude):
        return IRRELEVANT

    if CYBER.search(text):
        return "أمن سيبراني"
    if PROGRAMMING.search(text):
        return "برمجة وتطوير"
    if DATA.search(text):
        return "بيانات وذكاء اصطناعي"
    if TELECOM.search(text) and not IT.search(text):
        return "اتصالات"
    if IT.search(text):
        return "تقنية معلومات ودعم فني"
    if NETWORK.search(text):
        return "شبكات"
    return IRRELEVANT


def is_wanted(job, cfg):
    cat = classify(job, cfg.get("exclude_title_words"))
    return cat in cfg.get("categories_enabled", DEFAULT_ENABLED), cat


def title_clearly_irrelevant(title):
    """فحص سريع على المسمى فقط (قبل فتح التفاصيل) لتوفير الوقت."""
    t = str(title or "")
    return bool(EXCLUDE.search(t)) and not PROGRAMMING.search(t) and not CYBER.search(t)
