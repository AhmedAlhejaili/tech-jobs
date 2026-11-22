# -*- coding: utf-8 -*-
"""تصدير الوظائف إلى ملف Excel منسق (من اليمين لليسار)."""
from datetime import datetime, date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COLUMNS = [
    ("جديد", None, 8),
    ("المسمى الوظيفي", "title", 30),
    ("المجال", "category", 18),
    ("الجهة", "company", 30),
    ("المدينة", "cities", 18),
    ("الشواغر", "open_positions", 9),
    ("الراتب", "salary", 15),
    ("بداية النشر", "start_date", 12),
    ("نهاية النشر", "end_date", 12),
    ("الحالة", None, 9),
    ("الرابط", "url", 14),
    ("نوع الدوام", "work_type", 11),
    ("القطاع", "sector", 13),
    ("الجنس", "gender", 9),
    ("المسمى حسب التصنيف", "official_title", 25),
    ("الوصف الوظيفي", "description", 50),
    ("المهام", "duties", 50),
    ("المؤهلات", "qualifications", 35),
    ("الخبرة", "experience", 10),
    ("اللغة", "languages", 20),
    ("المهارات", "skills", 40),
    ("الرقم التعريفي", "ad_number", 20),
    ("كلمات البحث", "keywords", 20),
    ("أول ظهور", "first_seen", 16),
]

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
NEW_FILL = PatternFill("solid", fgColor="E2F0D9")
EXPIRED_FONT = Font(color="999999")


def _status(job):
    try:
        return "منتهي" if datetime.strptime(job.get("end_date", ""), "%Y-%m-%d").date() < date.today() else "ساري"
    except ValueError:
        return ""


def _write_sheet(ws, jobs, new_set):
    ws.sheet_view.rightToLeft = True
    for c, (name, _, width) in enumerate(COLUMNS, 1):
        cell = ws.cell(row=1, column=c, value=name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.freeze_panes = "C2"

    for r, job in enumerate(jobs, 2):
        is_new = job["id"] in new_set
        status = _status(job)
        for c, (name, key, _) in enumerate(COLUMNS, 1):
            if name == "جديد":
                val = "✔" if is_new else ""
            elif name == "الحالة":
                val = status
            else:
                val = job.get(key, "")
                if isinstance(val, list):
                    val = "، ".join(val)
            cell = ws.cell(row=r, column=c, value=val)
            cell.alignment = Alignment(vertical="top", wrap_text=(key in ("description", "duties", "skills", "qualifications")))
            if key == "url" and val:
                cell.value = "فتح الإعلان"
                cell.hyperlink = val
                cell.font = Font(color="0563C1", underline="single")
            if is_new:
                cell.fill = NEW_FILL
            if status == "منتهي" and key != "url":
                cell.font = EXPIRED_FONT
    ws.auto_filter.ref = ws.dimensions


def export_excel(db, new_ids, path):
    path = Path(path)
    new_set = set(new_ids)
    jobs = sorted(db.values(), key=lambda j: (j.get("first_seen", ""), j.get("start_date", "")), reverse=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "كل الوظائف"
    _write_sheet(ws, jobs, new_set)
    ws2 = wb.create_sheet("الجديد في آخر تشغيل")
    _write_sheet(ws2, [db[i] for i in new_ids], new_set)
    ws3 = wb.create_sheet("السارية فقط")
    _write_sheet(ws3, [j for j in jobs if _status(j) != "منتهي"], new_set)

    try:
        wb.save(path)
        return path
    except PermissionError:
        # الملف مفتوح في Excel: نحفظ نسخة باسم آخر
        alt = path.with_name(f"{path.stem}_{datetime.now():%Y%m%d_%H%M}{path.suffix}")
        wb.save(alt)
        return alt
