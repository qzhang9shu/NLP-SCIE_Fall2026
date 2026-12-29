@echo off
setlocal
cd /d "%~dp0"
set "version=%~1"
if /i "%version%"=="V3" goto run
if /i "%version%"=="V4" goto run
echo 3. V3 - Library dashboard and independent 3D demo
echo 4. V4 - Three reading rooms, chat, loans and administration
choice /c 34 /n /m "Start version [3/4]: "
if errorlevel 2 (set version=V4) else (set version=V3)
:run
set "PYTHONDONTWRITEBYTECODE=1"
set "TEMP=%CD%\.tmp"
set "TMP=%TEMP%"
if not exist ".tmp" mkdir .tmp
if not exist ".venv\Scripts\python.exe" py -3.11 -m venv .venv || goto fail
set "python=%CD%\.venv\Scripts\python.exe"
"%python%" -B -c "import requests,flask,openai,httpx,jsonschema,rapidfuzz" 2>nul || (
  "%python%" -m pip install --disable-pip-version-check --no-cache-dir -r "%version%\requirements.txt" || goto fail
)
set LIBRARY_PORT=5033
if /i "%version%"=="V4" set LIBRARY_PORT=5044
set OPEN_LIBRARY=1
cd /d "%version%"
"%python%" -B -X utf8 web_app.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Please check Python 3.11, package installation and the local port.
pause
exit /b 1
