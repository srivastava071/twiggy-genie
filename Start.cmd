@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8123 in your browser
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8123
:failed
pause
