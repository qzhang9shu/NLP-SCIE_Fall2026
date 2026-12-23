@echo off
chcp 936 >nul
cd /d "%~dp0"
echo.
echo ==========================================
echo   LearnWords 正在启动...
echo.
echo   浏览器会自动打开 http://127.0.0.1:5000
echo   用完关掉这个黑窗口即可
echo ==========================================
echo.
set "PY=D:\Anaconda3\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" main.py
echo.
echo 服务已停止。按任意键关闭此窗口。
pause >nul