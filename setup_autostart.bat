@echo off
title Jarvis Auto-Start Configuration
cd /d "%~dp0"
echo ============================================================
echo   JARVIS AUTO-START CONFIGURATION
echo   Configures Jarvis to start automatically on:
echo   1. Windows Boot / User Logon (Registry ^& Startup Folder)
echo   2. Laptop Lid Open / Resume from Sleep (Task Scheduler)
echo ============================================================
echo.

where python >nul 2>&1
if %ERRORLEVEL% equ 0 (
    python -c "from engine.autostart import enable_autostart, get_autostart_info; ok, msg = enable_autostart(); print(msg); print(''); print('Configuration Status:'); [print(f'  - {k}: {v}') for k, v in get_autostart_info().items()]"
) else (
    py -c "from engine.autostart import enable_autostart, get_autostart_info; ok, msg = enable_autostart(); print(msg); print(''); print('Configuration Status:'); [print(f'  - {k}: {v}') for k, v in get_autostart_info().items()]"
)

echo.
echo ============================================================
pause
