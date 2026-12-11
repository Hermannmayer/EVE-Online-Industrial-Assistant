@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build-local.ps1" -SelfContained -Test -Run
if errorlevel 1 pause
