@echo off
setlocal
cd /d "%~dp0"
uv run web_app.py %*
if errorlevel 1 pause
