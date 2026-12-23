@echo off
setlocal
cd /d "%~dp0"
if defined CIJIAN_PYTHON goto configured
if exist ".venv\Scripts\python.exe" (
    set "CIJIAN_PYTHON=.venv\Scripts\python.exe"
    goto configured
)
python -c "import fastapi,uvicorn,pydantic; assert pydantic.__version__.startswith('2.')" >nul 2>&1
if not errorlevel 1 (
    set "CIJIAN_PYTHON=python"
    goto configured
)
if exist "python.local.txt" set /p CIJIAN_PYTHON=<"python.local.txt"
if defined CIJIAN_PYTHON if exist "%CIJIAN_PYTHON%" goto configured
echo Install requirements.txt in a Python 3.11+ environment. See README.md.
pause
exit /b 1
:configured
"%CIJIAN_PYTHON%" -B run.py --open
if errorlevel 1 pause

