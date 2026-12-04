"""
Jarvis Computer Automation — Dynamic Application Discovery
Discovers installed applications on Windows using Registry, Start Menu,
UWP Package manifests, PATH, and system paths.
"""

from __future__ import annotations
import os
import shutil
import winreg
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AppTarget:
    """Represents a discovered launchable application."""
    name: str
    display_name: str
    launch_target: str
    is_protocol: bool = False
    process_names: list[str] = field(default_factory=list)


class ApplicationDiscovery:
    """
    Dynamically discovers applications on the host Windows machine.
    Avoids brittle single-path hardcoding.
    """

    # Common canonical aliases
    ALIASES: dict[str, str] = {
        "vs code": "code",
        "vscode": "code",
        "visual studio code": "code",
        "code": "code",
        "chrome": "chrome",
        "google chrome": "chrome",
        "brave": "brave",
        "brave browser": "brave",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "ms edge": "msedge",
        "whatsapp": "whatsapp",
        "spotify": "spotify",
        "file explorer": "explorer",
        "explorer": "explorer",
        "files": "explorer",
        "calc": "calc",
        "calculator": "calc",
        "notepad": "notepad",
        "paint": "mspaint",
        "terminal": "wt",
        "command prompt": "cmd",
        "cmd": "cmd",
        "task manager": "taskmgr",
        "settings": "ms-settings:",
        "windows settings": "ms-settings:",
        "word": "winword",
        "excel": "excel",
        "powerpoint": "powerpnt",
        "vlc": "vlc",
        "discord": "discord",
        "slack": "slack",
        "telegram": "telegram",
        "gmail": "https://mail.google.com",
        "google mail": "https://mail.google.com",
    }

    # Expected process binary names for running/closing checks
    PROCESS_MAPPING: dict[str, list[str]] = {
        "chrome": ["chrome.exe"],
        "brave": ["brave.exe"],
        "msedge": ["msedge.exe"],
        "code": ["code.exe"],
        "whatsapp": ["whatsapp.exe", "whatsappdesktop.exe", "whatsapp.root.exe"],
        "spotify": ["spotify.exe"],
        "explorer": ["explorer.exe"],
        "calc": ["calculatorapp.exe", "calculator.exe", "calc.exe"],
        "notepad": ["notepad.exe"],
        "mspaint": ["mspaint.exe"],
        "wt": ["windowsterminal.exe", "wt.exe"],
        "cmd": ["cmd.exe"],
        "taskmgr": ["taskmgr.exe"],
        "winword": ["winword.exe"],
        "excel": ["excel.exe"],
        "powerpnt": ["powerpnt.exe"],
        "vlc": ["vlc.exe"],
        "discord": ["discord.exe"],
        "slack": ["slack.exe"],
        "telegram": ["telegram.exe"],
        "gmail": ["chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"],
    }

    @classmethod
    def normalize_app_name(cls, app_name: str) -> str:
        clean = app_name.strip().lower()
        return cls.ALIASES.get(clean, clean)

    @classmethod
    def get_expected_processes(cls, app_key: str) -> list[str]:
        return cls.PROCESS_MAPPING.get(app_key, [f"{app_key}.exe"])

    @classmethod
    def find_application(cls, app_name: str) -> Optional[AppTarget]:
        """
        Discovers application executable, protocol, or shortcut.
        Returns AppTarget or None if the application is not installed.
        """
        key = cls.normalize_app_name(app_name)
        display_name = app_name.strip().title()

        # 1. System protocol or URI check (e.g. ms-settings:, https://)
        if key.startswith("ms-") or key.startswith("http://") or key.startswith("https://") or key.startswith("mailto:"):
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=key,
                is_protocol=True,
                process_names=cls.get_expected_processes("gmail" if "mail.google.com" in key else "chrome"),
            )

        # 2. Windows App Paths Registry Check (HKLM & HKCU)
        target_path = cls._check_app_paths_registry(key)
        if target_path and os.path.exists(target_path):
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=target_path,
                is_protocol=False,
                process_names=cls.get_expected_processes(key),
            )

        # 3. PATH resolution via shutil.which
        which_path = shutil.which(key) or shutil.which(f"{key}.exe")
        if which_path and os.path.exists(which_path):
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=which_path,
                is_protocol=False,
                process_names=cls.get_expected_processes(key),
            )

        # 4. Check Windows Start Menu shortcuts (.lnk files)
        lnk_path = cls._check_start_menu(key, display_name)
        if lnk_path and os.path.exists(lnk_path):
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=lnk_path,
                is_protocol=False,
                process_names=cls.get_expected_processes(key),
            )

        # 5. Check common installation directories
        common_path = cls._check_common_directories(key)
        if common_path and os.path.exists(common_path):
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=common_path,
                is_protocol=False,
                process_names=cls.get_expected_processes(key),
            )

        # 6. Check UWP / Windows Store registered protocols or app packages
        uwp_protocol = cls._check_uwp_protocol(key)
        if uwp_protocol:
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=uwp_protocol,
                is_protocol=True,
                process_names=cls.get_expected_processes(key),
            )

        # 7. Check System executables (e.g. calc.exe, explorer.exe)
        system_path = cls._check_system_executables(key)
        if system_path:
            return AppTarget(
                name=key,
                display_name=display_name,
                launch_target=system_path,
                is_protocol=False,
                process_names=cls.get_expected_processes(key),
            )

        # Not found on this machine!
        return None

    # ── Internal Discovery Helpers ─────────────────────────────────────────────

    @classmethod
    def _check_app_paths_registry(cls, key: str) -> Optional[str]:
        """Check Windows App Paths registry entries."""
        search_keys = [f"{key}.exe", key]
        reg_roots = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"),
        ]

        for root_key, sub_key in reg_roots:
            try:
                with winreg.OpenKey(root_key, sub_key) as key_handle:
                    count = winreg.QueryInfoKey(key_handle)[0]
                    for i in range(count):
                        entry_name = winreg.EnumKey(key_handle, i)
                        entry_lower = entry_name.lower().replace(".exe", "")
                        if entry_lower == key or any(s.lower() == entry_name.lower() for s in search_keys):
                            with winreg.OpenKey(key_handle, entry_name) as app_handle:
                                val, _ = winreg.QueryValueEx(app_handle, "")
                                if val:
                                    # Strip quotes if present
                                    cleaned = val.strip('"')
                                    if os.path.exists(cleaned):
                                        return cleaned
            except Exception:
                continue
        return None

    @classmethod
    def _check_start_menu(cls, key: str, display_name: str) -> Optional[str]:
        """Check Start Menu program shortcut directories."""
        bases = [
            os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        ]
        key_lower = key.lower()
        disp_lower = display_name.lower()

        for base in bases:
            if not os.path.isdir(base):
                continue
            for root, _, files in os.walk(base):
                for f in files:
                    if f.lower().endswith(".lnk"):
                        name_without_ext = f[:-4].lower()
                        if key_lower == name_without_ext or disp_lower in name_without_ext:
                            full_path = os.path.join(root, f)
                            return full_path
        return None

    @classmethod
    def _check_common_directories(cls, key: str) -> Optional[str]:
        """Check standard installation directories across Program Files and AppData."""
        username = os.getlogin()
        candidates = {
            "chrome": [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            ],
            "brave": [
                os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            ],
            "code": [
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"),
                r"C:\Program Files\Microsoft VS Code\Code.exe",
            ],
            "spotify": [
                os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"),
                r"C:\Program Files\Spotify\Spotify.exe",
            ],
            "vlc": [
                r"C:\Program Files\VideoLAN\VLC\vlc.exe",
                r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
            ],
            "msedge": [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ],
            "discord": [
                os.path.expandvars(r"%LOCALAPPDATA%\Discord\Update.exe"),
            ],
            "slack": [
                os.path.expandvars(r"%LOCALAPPDATA%\slack\slack.exe"),
            ],
            "telegram": [
                os.path.expandvars(r"%APPDATA%\Telegram Desktop\Telegram.exe"),
            ],
        }

        paths = candidates.get(key, [])
        for p in paths:
            if os.path.exists(p):
                return p
        return None

    @classmethod
    def _check_uwp_protocol(cls, key: str) -> Optional[str]:
        """Check if registered protocol handler exists in HKCR."""
        # For whatsapp, check protocol whatsapp:
        if key == "whatsapp":
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "whatsapp"):
                    return "whatsapp:"
            except Exception:
                pass

        if key == "spotify":
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "spotify"):
                    return "spotify:"
            except Exception:
                pass

        if key in ("calc", "calculator"):
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "calculator"):
                    return "calculator:"
            except Exception:
                pass

        return None

    @classmethod
    def _check_system_executables(cls, key: str) -> Optional[str]:
        """Check system binaries like calc.exe, explorer.exe, notepad.exe, cmd.exe."""
        system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        win_dir = os.environ.get("SystemRoot", r"C:\Windows")

        for folder in [system32, win_dir]:
            exe_path = os.path.join(folder, f"{key}.exe")
            if os.path.exists(exe_path):
                return exe_path

        # Explorer special case
        if key == "explorer":
            return "explorer.exe"

        return None
