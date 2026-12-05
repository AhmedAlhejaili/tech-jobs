@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/4] انشاء البيئة الافتراضية...
python -m venv .venv || goto :err
echo [2/4] تثبيت المكتبات...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :err
echo [3/4] تثبيت متصفح Playwright...
".venv\Scripts\python.exe" -m playwright install chromium || goto :err
if not exist ".env" copy ".env.example" ".env" >nul
echo [4/4] جدولة التشغيل اليومي الساعة 9 صباحا...
schtasks /Create /TN "JadaratJobs" /TR "\"%~dp0run.bat\"" /SC DAILY /ST 09:00 /F
schtasks /Create /TN "JadaratJobsRefresh" /TR "\"%~dp0.venv\Scripts\pythonw.exe\" \"%~dp0refresh_watch.py\"" /SC MINUTE /MO 5 /F
echo.
echo تم التثبيت. افتح ملف .env وعبئ بيانات بوت تيليجرام، ثم شغل run.bat للتجربة.
pause
exit /b 0
:err
echo حدث خطأ اثناء التثبيت. تاكد ان بايثون 3.10 او احدث مثبت ومضاف للـ PATH.
pause
exit /b 1
