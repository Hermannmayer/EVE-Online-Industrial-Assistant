@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
uv run python scripts\start_dev.py %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [start_dev] exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
