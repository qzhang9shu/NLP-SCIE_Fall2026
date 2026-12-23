@echo off
setlocal
cd /d "%~dp0"

rem Find a Python interpreter for creating the virtual environment.
set "BASEPY="
py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 set "BASEPY=py -3.12"
if defined BASEPY goto :have_python
python -c "import sys" >nul 2>nul
if not errorlevel 1 set "BASEPY=python"
:have_python
if not defined BASEPY (
    echo [ERROR] Python was not found. Install Python 3.12 and enable "Add Python to PATH".
    pause
    exit /b 1
)

set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo [Setup] Creating virtual environment .venv ...
    %BASEPY% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Virtual environment creation failed. Check the Python installation.
        pause
        exit /b 1
    )
)

"%VPY%" -c "import fastapi, uvicorn, pydantic, pytest, httpx2" >nul 2>nul
if errorlevel 1 (
    echo [Setup] Installing dependencies. This needs internet and may take a few minutes ...
    "%VPY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed. Check the network and run this file again.
        pause
        exit /b 1
    )
)

rem Build the frontend when its build output is missing (requires Node.js and npm).
if not exist "web\dist\index.html" (
    where npm >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Frontend is not built and npm was not found. Install Node.js LTS, then run "npm install" and "npm run build" in the web folder.
        pause
        exit /b 1
    )
    echo [Setup] Building the frontend. This needs internet and may take a few minutes ...
    pushd "%~dp0web"
    call npm install
    if errorlevel 1 (
        popd
        echo [ERROR] npm install failed. Check the network and run this file again.
        pause
        exit /b 1
    )
    call npm run build
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend build failed. Run "npm install" and "npm run build" in the web folder to see the details.
        pause
        exit /b 1
    )
    popd
)

rem If the service is already running, just open the browser.
call :check_service
if not errorlevel 1 (
    echo [Info] The service is already running. Opening the browser ...
    start "" "http://127.0.0.1:8000/"
    exit /b 0
)

if exist ".env" goto :start_server
if defined OPENCODE_GO_API_KEY goto :start_server
echo [Hint] No API key detected. After the page opens, enter one in "Model Settings", or create .env as described in README.

:start_server
start "Campus Assistant" /D "%~dp0" cmd /k ".venv\Scripts\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000"

set "TRIES=0"
:waitloop
set /a TRIES+=1
call :check_service
if not errorlevel 1 goto :open_browser
if %TRIES% geq 20 goto :slow
timeout /t 1 /nobreak >nul
goto :waitloop
:slow
echo [Hint] The service is slow to start. Open http://127.0.0.1:8000/ manually.

:open_browser
start "" "http://127.0.0.1:8000/"
exit /b 0

:check_service
"%VPY%" -c "import urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:8000/', timeout=2)" >nul 2>nul
exit /b %errorlevel%
