@echo off
title JARVIS
cd /d "%~dp0"
where python >nul 2>&1
if %ERRORLEVEL% equ 0 (
    python main.py %*
) else (
    py main.py %*
)
pause
