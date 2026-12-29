@echo off
setlocal
cd /d "%~dp0"
set "TEMP=%CD%\.tmp"
set "TMP=%TEMP%"
if not exist ".tmp" mkdir .tmp
if not exist ".venv\Scripts\python.exe" py -3.11 -m venv .venv
".venv\Scripts\python.exe" -c "import requests,flask,openai,httpx,jsonschema,rapidfuzz" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install --no-cache-dir -r requirements.txt || goto fail
)
set PYTHONDONTWRITEBYTECODE=1
set LIBRARY_PORT=5044
set OPEN_LIBRARY=1
".venv\Scripts\python.exe" -X utf8 web_app.py
if errorlevel 1 goto fail
exit /b
:fail
pause
