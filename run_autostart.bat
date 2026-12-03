@echo off
setlocal
cd /d "E:\Projects\jarvis"
if not exist "data" mkdir "data"
echo ======================================================== >> "data\autostart.log"
echo [%date% %time%] Jarvis Auto-Start Triggered >> "data\autostart.log"
where python >nul 2>&1
if %ERRORLEVEL% equ 0 (
    python main.py --autostart >> "data\autostart.log" 2>&1
) else (
    where py >nul 2>&1
    if %ERRORLEVEL% equ 0 (
        py main.py --autostart >> "data\autostart.log" 2>&1
    ) else (
        echo [%date% %time%] ERROR: No Python interpreter found on PATH. >> "data\autostart.log"
    )
)
