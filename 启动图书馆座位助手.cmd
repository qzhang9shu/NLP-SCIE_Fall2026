@echo off
setlocal
cd /d "%~dp0" || exit /b 1
setlocal EnableDelayedExpansion

if not defined LIBRARY_PORT set "LIBRARY_PORT=8876"
for /f "delims=0123456789" %%A in ("!LIBRARY_PORT!") do goto invalid_port
set "LIBRARY_URL=http://127.0.0.1:!LIBRARY_PORT!/"

call :library_ready
if not errorlevel 1 goto open_library

set "LIBRARY_START_SHELL=powershell.exe"
where pwsh.exe >nul 2>nul
if not errorlevel 1 set "LIBRARY_START_SHELL=pwsh.exe"
where python.exe >nul 2>nul
if not errorlevel 1 (
    "!LIBRARY_START_SHELL!" -NoLogo -NoProfile -Command "Start-Process -FilePath 'python.exe' -ArgumentList 'app.py' -WindowStyle Hidden"
) else (
    where py.exe >nul 2>nul
    if errorlevel 1 goto missing_python
    "!LIBRARY_START_SHELL!" -NoLogo -NoProfile -Command "Start-Process -FilePath 'py.exe' -ArgumentList '-3','app.py' -WindowStyle Hidden"
)

for /l %%A in (1,1,15) do (
    call :library_ready
    if not errorlevel 1 goto open_library
    ping -n 2 127.0.0.1 >nul 2>nul
)
echo The library assistant did not start on port !LIBRARY_PORT!.
echo Run python app.py in this folder to see the startup error.
echo If dependencies are missing, run python -m pip install -r requirements.txt.
pause
exit /b 1

:open_library
start "" "!LIBRARY_URL!"
exit /b %errorlevel%

:library_ready
curl.exe --noproxy 127.0.0.1 --fail --silent --max-time 1 "!LIBRARY_URL!api/bootstrap" | findstr /C:"venues" >nul
exit /b %errorlevel%

:missing_python
echo Python 3 could not be found. Install Python and add it to PATH.
pause
exit /b 1

:invalid_port
echo LIBRARY_PORT must be a numeric TCP port.
pause
exit /b 1
