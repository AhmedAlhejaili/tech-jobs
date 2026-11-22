@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo شغل install.bat اولا
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
start "" http://127.0.0.1:5000
".venv\Scripts\python.exe" app.py
