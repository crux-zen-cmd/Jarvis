"""
Jarvis Windows Auto-Start Manager
Configures Jarvis to automatically launch whenever the laptop boots up, user logs in,
or the laptop lid is opened (resuming from sleep/standby).

Multi-Layer Architecture:
1. Windows Registry Run Key (HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run) -> standard logon trigger.
2. Windows Startup Folder (.bat and .vbs launchers) -> user profile startup trigger.
3. Windows Task Scheduler Event Trigger (Kernel-Power Event 107 / Power-Troubleshooter Event 1) -> triggers when laptop lid opens / wakes from sleep.
"""

from __future__ import annotations
import os
import sys
import subprocess
import winreg
from typing import Tuple, Dict, Any


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STARTUP_DIR = os.path.join(
    os.environ.get("APPDATA", ""),
    r"Microsoft\Windows\Start Menu\Programs\Startup",
)
VBS_LAUNCHER_PATH = os.path.join(STARTUP_DIR, "JarvisAutoStart.vbs")
BAT_LAUNCHER_PATH = os.path.join(STARTUP_DIR, "JarvisAutoStart.bat")
PROJECT_BAT_LAUNCHER = os.path.join(PROJECT_ROOT, "run_autostart.bat")
PROJECT_VBS_LAUNCHER = os.path.join(PROJECT_ROOT, "run_autostart.vbs")

REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_RUN_NAME = "Jarvis"

TASK_NAME_WAKE = "JarvisAutoStart_Wake"
TASK_NAME_LOGON = "JarvisAutoStart"


def _is_registry_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, REG_RUN_NAME)
            return bool(val)
    except OSError:
        return False


def _set_registry_entry(command: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, REG_RUN_NAME, 0, winreg.REG_SZ, command)
            return True
    except OSError:
        return False


def _delete_registry_entry() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, REG_RUN_NAME)
            return True
    except OSError:
        return False


def _is_task_enabled(task_name: str) -> bool:
    try:
        res = subprocess.run(
            f'schtasks /query /tn "{task_name}"',
            shell=True,
            capture_output=True,
            timeout=4,
        )
        return res.returncode == 0
    except Exception:
        return False


def is_autostart_enabled() -> bool:
    """Check if auto-start is active in Registry, Startup folder, or Task Scheduler."""
    return (
        _is_registry_enabled()
        or os.path.exists(VBS_LAUNCHER_PATH)
        or _is_task_enabled(TASK_NAME_WAKE)
    )


def ensure_project_launchers():
    """Ensure run_autostart.bat and run_autostart.vbs exist in the project directory."""
    os.makedirs(os.path.join(PROJECT_ROOT, "data"), exist_ok=True)

    bat_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        f'cd /d "{PROJECT_ROOT}"\r\n'
        'if not exist "data" mkdir "data"\r\n'
        'echo ======================================================== >> "data\\autostart.log"\r\n'
        'echo [%date% %time%] Jarvis Auto-Start Triggered >> "data\\autostart.log"\r\n'
        "where python >nul 2>&1\r\n"
        "if %ERRORLEVEL% equ 0 (\r\n"
        '    python main.py --autostart >> "data\\autostart.log" 2>&1\r\n'
        ") else (\r\n"
        "    where py >nul 2>&1\r\n"
        "    if %ERRORLEVEL% equ 0 (\r\n"
        '        py main.py --autostart >> "data\\autostart.log" 2>&1\r\n'
        "    ) else (\r\n"
        '        echo [%date% %time%] ERROR: No Python interpreter found on PATH. >> "data\\autostart.log"\r\n'
        "    )\r\n"
        ")\r\n"
    )
    with open(PROJECT_BAT_LAUNCHER, "w", encoding="utf-8") as f:
        f.write(bat_content)

    vbs_content = (
        'Set WshShell = CreateObject("WScript.Shell")\r\n'
        f'WshShell.CurrentDirectory = "{PROJECT_ROOT}"\r\n'
        f'WshShell.Run """{PROJECT_BAT_LAUNCHER}""", 0, False\r\n'
    )
    with open(PROJECT_VBS_LAUNCHER, "w", encoding="utf-8") as f:
        f.write(vbs_content)


def _register_wake_task() -> bool:
    """
    Registers the wake scheduled task using an XML template so that battery power
    restrictions are disabled, allowing Jarvis to launch when opening the laptop lid on battery.
    Uses wscript.exe to run silently in the background without opening any visible CMD window.
    """
    try:
        xml_content = (
            '<?xml version="1.0" encoding="UTF-16"?>\n'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
            '  <RegistrationInfo>\n'
            '    <Description>Launches Jarvis assistant when laptop opens or resumes from sleep</Description>\n'
            '  </RegistrationInfo>\n'
            '  <Triggers>\n'
            '    <EventTrigger>\n'
            '      <Enabled>true</Enabled>\n'
            '      <Subscription>&lt;QueryList&gt;&lt;Query&gt;&lt;Select Path=\'System\'&gt;*[System[(EventID=107 or EventID=1)]]&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;</Subscription>\n'
            '    </EventTrigger>\n'
            '  </Triggers>\n'
            '  <Principals>\n'
            '    <Principal id="Author">\n'
            '      <LogonType>InteractiveToken</LogonType>\n'
            '    </Principal>\n'
            '  </Principals>\n'
            '  <Settings>\n'
            '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\n'
            '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\n'
            '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\n'
            '    <AllowHardTerminate>true</AllowHardTerminate>\n'
            '    <StartWhenAvailable>true</StartWhenAvailable>\n'
            '    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\n'
            '    <IdleSettings>\n'
            '      <StopOnIdleEnd>false</StopOnIdleEnd>\n'
            '      <RestartOnIdle>false</RestartOnIdle>\n'
            '    </IdleSettings>\n'
            '    <AllowStartOnDemand>true</AllowStartOnDemand>\n'
            '    <Enabled>true</Enabled>\n'
            '    <Hidden>false</Hidden>\n'
            '    <RunOnlyIfIdle>false</RunOnlyIfIdle>\n'
            '    <WakeToRun>false</WakeToRun>\n'
            '    <ExecutionTimeLimit>PT72H</ExecutionTimeLimit>\n'
            '    <Priority>7</Priority>\n'
            '  </Settings>\n'
            '  <Actions Context="Author">\n'
            '    <Exec>\n'
            '      <Command>wscript.exe</Command>\n'
            f'      <Arguments>"{PROJECT_VBS_LAUNCHER}"</Arguments>\n'
            f'      <WorkingDirectory>{PROJECT_ROOT}</WorkingDirectory>\n'
            '    </Exec>\n'
            '  </Actions>\n'
            '</Task>'
        )
        temp_file = os.path.join(PROJECT_ROOT, "data", "wake_task.xml")
        with open(temp_file, "w", encoding="utf-16") as f:
            f.write(xml_content)

        res = subprocess.run(
            f'schtasks /create /tn "{TASK_NAME_WAKE}" /xml "{temp_file}" /f',
            shell=True,
            capture_output=True,
            timeout=5,
        )
        try:
            os.remove(temp_file)
        except OSError:
            pass
        return res.returncode == 0
    except Exception:
        return False


def enable_autostart() -> Tuple[bool, str]:
    """
    Registers Jarvis across all Windows startup channels:
    1. Windows Registry HKCU\\...\\Run (logon startup via silent wscript).
    2. Windows Startup folder (.vbs launcher, completely silent).
    3. Windows Task Scheduler (resumes from sleep when laptop lid opens, even on battery, via silent wscript).
    """
    try:
        ensure_project_launchers()
        os.makedirs(STARTUP_DIR, exist_ok=True)

        # 1. Clean up any legacy .bat in Startup folder to prevent CMD window popup
        if os.path.exists(BAT_LAUNCHER_PATH):
            try:
                os.remove(BAT_LAUNCHER_PATH)
            except OSError:
                pass

        # 2. Windows Startup Folder - .vbs launcher (completely silent, no CMD window)
        vbs_startup_content = (
            'Set WshShell = CreateObject("WScript.Shell")\r\n'
            f'WshShell.CurrentDirectory = "{PROJECT_ROOT}"\r\n'
            f'WshShell.Run """{PROJECT_BAT_LAUNCHER}""", 0, False\r\n'
        )
        with open(VBS_LAUNCHER_PATH, "w", encoding="utf-8") as f:
            f.write(vbs_startup_content)

        # 3. Windows Registry Run entry (silent)
        reg_cmd = f'wscript.exe "{PROJECT_VBS_LAUNCHER}"'
        _set_registry_entry(reg_cmd)

        # 4. Windows Task Scheduler - Wake from sleep / laptop lid open trigger (silent, battery enabled)
        _register_wake_task()

        # 5. Best-effort Task Scheduler logon task (if elevated, silent)
        try:
            logon_cmd = (
                f'schtasks /create /tn "{TASK_NAME_LOGON}" '
                f'/tr "wscript.exe \\\"{PROJECT_VBS_LAUNCHER}\\\"" '
                f'/sc onlogon /f'
            )
            subprocess.run(logon_cmd, shell=True, capture_output=True, timeout=5)
        except Exception:
            pass

        return True, "Auto-start enabled. Jarvis will now start automatically whenever your laptop boots or opens from sleep."
    except Exception as e:
        return False, f"Failed to enable auto-start: {e}"



def disable_autostart() -> Tuple[bool, str]:
    """Removes Jarvis from Windows Startup folder, Registry, and Task Scheduler."""
    try:
        if os.path.exists(VBS_LAUNCHER_PATH):
            try:
                os.remove(VBS_LAUNCHER_PATH)
            except OSError:
                pass

        if os.path.exists(BAT_LAUNCHER_PATH):
            try:
                os.remove(BAT_LAUNCHER_PATH)
            except OSError:
                pass

        _delete_registry_entry()

        for tname in (TASK_NAME_WAKE, TASK_NAME_LOGON):
            try:
                subprocess.run(f'schtasks /delete /tn "{tname}" /f', shell=True, capture_output=True, timeout=5)
            except Exception:
                pass

        return True, "Auto-start disabled. Jarvis will no longer start automatically."
    except Exception as e:
        return False, f"Failed to disable auto-start: {e}"


def get_autostart_info() -> Dict[str, Any]:
    """Return status details of the auto-start configuration."""
    return {
        "enabled": is_autostart_enabled(),
        "registry_run": _is_registry_enabled(),
        "startup_folder_bat": os.path.exists(BAT_LAUNCHER_PATH),
        "startup_folder_vbs": os.path.exists(VBS_LAUNCHER_PATH),
        "wake_task_scheduler": _is_task_enabled(TASK_NAME_WAKE),
        "startup_dir": STARTUP_DIR,
        "vbs_path": VBS_LAUNCHER_PATH,
        "bat_path": BAT_LAUNCHER_PATH,
        "project_root": PROJECT_ROOT,
        "python_exe": sys.executable,
    }

