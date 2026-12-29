@echo off
setlocal
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
set "TEMP=%CD%\.tmp"
set "TMP=%TEMP%"
if not exist ".tmp" mkdir .tmp
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || goto fail
)
".venv\Scripts\python.exe" -c "import flask,requests,openai,httpx,jsonschema,rapidfuzz" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install --no-cache-dir -r requirements.txt || goto fail
)
set LIBRARY_PORT=5033
set OPEN_LIBRARY=1
".venv\Scripts\python.exe" -X utf8 web_app.py
if errorlevel 1 goto fail
exit /b
:fail
pause
