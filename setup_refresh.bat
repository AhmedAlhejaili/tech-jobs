@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo ما لقيت البيئة الافتراضية. شغّل install.bat أولاً.
  pause
  exit /b 1
)
echo تفعيل زر "تحديث الآن": الجهاز يشيك على الطلبات كل 5 دقائق بدون ما تفتح نافذة...
schtasks /Create /TN "JadaratJobsRefresh" /TR "\"%~dp0.venv\Scripts\pythonw.exe\" \"%~dp0refresh_watch.py\"" /SC MINUTE /MO 5 /F
if errorlevel 1 (
  echo تعذر إنشاء الجدولة. جرّب تشغيل الملف كمسؤول.
) else (
  echo تم. اضغط "تحديث الآن" في الموقع، وبيبدأ التحديث على جهازك خلال 5 دقائق.
)
pause
