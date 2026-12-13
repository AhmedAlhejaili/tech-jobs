@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ضبط الجدولة: البحث اليومي الساعة 9 + زر "تحديث الآن" كل 5 دقائق
echo (يشتغل حتى لو الجهاز على البطارية، ويعوّض التشغيل الفائت لما يصحى الجهاز)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_tasks.ps1"
if errorlevel 1 (
  echo.
  echo تعذر الضبط. جرّب: كلك يمين على الملف ثم "تشغيل كمسؤول".
) else (
  echo.
  echo تم.
)
pause
