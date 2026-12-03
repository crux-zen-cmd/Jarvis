"""
Jarvis Local Fast-Path Router & Cached OS Index

Pre-indexes installed Windows applications (Registry App Paths, Start Menu .lnk,
Desktop .lnk, System32, UWP protocols) and user directories/drives at startup so
any local command ("open chrome", "open directory", "open d drive", "open prompt",
"write prompt ...", system controls) runs deterministically in <10 ms with zero
external API calls and zero blocking Start-Menu UI delays.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import winreg
from typing import Dict, List, Optional, Tuple


# Built-in instant app map
BUILTIN_APPS: Dict[str, str] = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "google chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "word": r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
    "excel": r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE",
    "powerpoint": r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
    "prompt": "cmd.exe",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "settings": "ms-settings:",
    "windows settings": "ms-settings:",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "code": "code",
    "whatsapp": "whatsapp:",
    "spotify": "spotify:",
    "vlc": r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    "brave": os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
    "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "ms edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "microsoft edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "firefox": r"C:\Program Files\Mozilla Firefox\firefox.exe",
}

BUILTIN_WEBSITES: Dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://www.github.com",
    "gmail": "https://mail.google.com",
    "facebook": "https://www.facebook.com",
    "twitter": "https://www.twitter.com",
    "linkedin": "https://www.linkedin.com",
    "reddit": "https://www.reddit.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "netflix": "https://www.netflix.com",
    "chat gpt": "https://chat.openai.com",
    "chatgpt": "https://chat.openai.com",
    "stackoverflow": "https://stackoverflow.com",
}

# Precompiled process-name hints for fast close_application
CLOSE_PROCESS_MAP: Dict[str, List[str]] = {
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "brave": ["brave.exe"],
    "edge": ["msedge.exe"],
    "microsoft edge": ["msedge.exe"],
    "firefox": ["firefox.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["CalculatorApp.exe", "calc.exe"],
    "calc": ["CalculatorApp.exe", "calc.exe"],
    "paint": ["mspaint.exe"],
    "vs code": ["Code.exe"],
    "vscode": ["Code.exe"],
    "visual studio code": ["Code.exe"],
    "spotify": ["Spotify.exe"],
    "whatsapp": ["WhatsApp.exe", "WhatsApp.Root.exe"],
    "vlc": ["vlc.exe"],
    "cmd": ["cmd.exe"],
    "command prompt": ["cmd.exe"],
    "terminal": ["WindowsTerminal.exe"],
    "explorer": ["explorer.exe"],
}

# Known user directories resolved lazily
USER_FOLDERS: Dict[str, str] = {
    "downloads": os.path.expanduser("~/Downloads"),
    "download": os.path.expanduser("~/Downloads"),
    "documents": os.path.expanduser("~/Documents"),
    "document": os.path.expanduser("~/Documents"),
    "music": os.path.expanduser("~/Music"),
    "pictures": os.path.expanduser("~/Pictures"),
    "photos": os.path.expanduser("~/Pictures"),
    "videos": os.path.expanduser("~/Videos"),
    "project": r"E:\Projects\jarvis",
    "projects": r"E:\Projects",
    "jarvis": r"E:\Projects\jarvis",
    "jarvis project": r"E:\Projects\jarvis",
}


class LocalAppIndex:
    """In-memory O(1) index of installed Windows apps, shortcuts, and folders."""

    def __init__(self):
        self._apps: Dict[str, str] = {}
        self._lock = threading.RLock()
        self._indexed = False
        self._indexing = False
        # Seed immediately with fast verified paths (no filesystem walk!)
        self._seed_fast()

    def _seed_fast(self) -> None:
        with self._lock:
            for name, target in BUILTIN_APPS.items():
                if ":" in target and not target.startswith(("C:\\", "D:\\", "E:\\")):
                    # URI protocol like ms-settings: or whatsapp:
                    self._apps[name] = target
                elif "\\" not in target:
                    resolved = shutil.which(target) or target
                    self._apps[name] = resolved
                elif os.path.exists(target):
                    self._apps[name] = target

    def warm_async(self) -> None:
        """Scan Start Menu, Desktop shortcuts, and App Paths in a daemon thread."""
        with self._lock:
            if self._indexed or self._indexing:
                return
            self._indexing = True

        def _worker():
            try:
                discovered: Dict[str, str] = {}

                # 1. Windows App Paths Registry
                reg_roots = [
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
                    (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"),
                ]
                for rk, sk in reg_roots:
                    try:
                        with winreg.OpenKey(rk, sk) as kh:
                            cnt = winreg.QueryInfoKey(kh)[0]
                            for i in range(cnt):
                                ename = winreg.EnumKey(kh, i)
                                key_clean = ename.lower().replace(".exe", "").strip()
                                try:
                                    with winreg.OpenKey(kh, ename) as ah:
                                        val, _ = winreg.QueryValueEx(ah, "")
                                        if val:
                                            cleaned = val.strip().strip('"')
                                            if os.path.exists(cleaned) and key_clean not in discovered:
                                                discovered[key_clean] = cleaned
                                except Exception:
                                    continue
                    except Exception:
                        continue

                # 2. Start Menu + Desktop .lnk shortcuts
                shortcut_dirs = [
                    os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
                    os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
                    os.path.expanduser("~/Desktop"),
                    os.path.expanduser("~/OneDrive/Desktop"),
                ]
                for base in shortcut_dirs:
                    if not os.path.isdir(base):
                        continue
                    for root, _, files in os.walk(base):
                        for f in files:
                            fl = f.lower()
                            if fl.endswith((".lnk", ".url")):
                                clean_name = fl.rsplit(".", 1)[0].strip()
                                if clean_name and clean_name not in discovered:
                                    discovered[clean_name] = os.path.join(root, f)

                with self._lock:
                    for k, v in discovered.items():
                        if k not in self._apps:
                            self._apps[k] = v
                    self._indexed = True

                # Register top shortcuts into Stage-1 local SAPI grammar
                try:
                    from .local_stt import local_stt
                    dyn = [f"open {k}" for k in list(discovered.keys())[:45] if len(k.split()) <= 3]
                    local_stt.register_dynamic_phrases(dyn)
                except Exception:
                    pass
            except Exception as e:
                print(f"[Jarvis-LocalIndex] Background index warning: {e}")
            finally:
                self._indexing = False

        threading.Thread(target=_worker, daemon=True, name="Jarvis-AppIndexer").start()

    def resolve_app(self, query: str) -> Optional[Tuple[str, str]]:
        """
        Return (friendly_name, launch_target) in <1ms using in-memory index.
        """
        q = query.lower().strip().rstrip(".?!")
        for prefix in ("the ", "app ", "application "):
            if q.startswith(prefix):
                q = q[len(prefix):].strip()

        with self._lock:
            # 1. Exact lookup
            if q in self._apps:
                return q, self._apps[q]

            # 2. Substring match against indexed apps (longest key match wins)
            matches = [k for k in self._apps if q in k or k in q]
            if matches:
                # Prefer shortest distance / closest prefix match
                matches.sort(key=lambda k: (0 if k.startswith(q) else 1, abs(len(k) - len(q))))
                best = matches[0]
                return best, self._apps[best]

        # 3. Direct executable on PATH
        exe = shutil.which(q) or shutil.which(f"{q}.exe")
        if exe:
            return q, exe

        # 4. Query SQLite full-laptop installed_apps catalog (covers Store apps, Registry Uninstall, Program Files)
        try:
            from .rag import rag_engine
            db_apps = rag_engine.search_apps(q, top_k=3)
            for app in db_apps:
                lt = (app.get("launch_target") or "").strip()
                if lt:
                    return app.get("name", q), lt
        except Exception:
            pass

        return None

    def resolve_folder_from_catalog(self, folder_query: str) -> Optional[str]:
        """Find any matching folder path anywhere on C, D, or E in <5 ms via local SQLite catalog."""
        try:
            from .rag import rag_engine
            clean = folder_query.lower().strip()
            for noise in ("the ", "my ", "folder", "directory", "dir", "open ", "go to "):
                clean = clean.replace(noise, " ")
            clean = " ".join(clean.split()).strip()
            if not clean:
                return None
            hits = rag_engine.search_catalog(clean, entry_type="dir", top_k=5)
            for h in hits:
                p = h.get("path", "")
                if p and os.path.isdir(p):
                    return p
        except Exception:
            pass
        return None

    def launch_target(self, target: str) -> bool:
        """Launch a resolved executable, shortcut, or URI cleanly and non-blocking."""
        try:
            if target.startswith(("http://", "https://")):
                import webbrowser
                webbrowser.open(target)
                return True
            if target in ("code",):
                subprocess.Popen(["cmd", "/c", "start", "", "code"], shell=False)
                return True
            os.startfile(target)
            return True
        except Exception:
            try:
                subprocess.Popen(target, shell=True)
                return True
            except Exception:
                return False


def get_desktop_folder() -> str:
    """Resolve active Desktop folder path (handles OneDrive Desktop redirection)."""
    one_drive_desk = os.path.expanduser("~/OneDrive/Desktop")
    std_desk = os.path.expanduser("~/Desktop")
    if os.path.isdir(one_drive_desk):
        return one_drive_desk
    return std_desk


def open_directory_fast(path_or_drive: Optional[str] = None) -> Tuple[bool, str]:
    """Open File Explorer / specific drive / user folder immediately without blocking."""
    try:
        if not path_or_drive:
            try:
                subprocess.Popen(["explorer.exe", "shell:MyComputerFolder"])
            except Exception:
                subprocess.Popen("explorer.exe")
            return True, "Opening File Explorer, sir."

        # Drive letter C, D, E...
        if len(path_or_drive) == 1 and path_or_drive.isalpha():
            drive_path = f"{path_or_drive.upper()}:\\"
            if os.path.exists(drive_path):
                subprocess.Popen(["explorer.exe", drive_path])
                return True, f"Opening {path_or_drive.upper()} drive, sir."
            return False, f"Drive {path_or_drive.upper()} is not available, sir."

        target = os.path.abspath(path_or_drive)
        if os.path.exists(target):
            os.startfile(target)
            return True, f"Opening {os.path.basename(target) or target}, sir."
        return False, f"Folder {path_or_drive} was not found, sir."
    except Exception as e:
        return False, f"Could not open directory: {e}"


def close_app_fast(app_name: str) -> Tuple[bool, str]:
    """Terminate a local desktop app immediately by process name."""
    import psutil

    clean = app_name.lower().strip().rstrip(".?!")
    expected = [p.lower() for p in CLOSE_PROCESS_MAP.get(clean, [f"{clean}.exe", clean])]
    killed = 0
    for proc in psutil.process_iter(["name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if pname in expected or clean == pname.replace(".exe", ""):
                proc.terminate()
                killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if killed > 0:
        return True, f"Closed {app_name}, sir."
    return False, f"{app_name} is not currently running, sir."


# Triggers for commands that require external cloud APIs (LLM, weather, search)
_EXTERNAL_API_PREFIXES = (
    "ask claude", "ask gemini", "ask chatgpt", "tell claude", "tell gemini", "tell chatgpt",
    "ask my documents ", "ask my files ", "what do my files say about ", "rag ",
    "explain ", "why ", "how ", "who ", "what is ", "what are ", "define ",
    "write an email", "write a letter", "write a poem", "write an essay",
    "compose ", "generate prompt ", "create prompt ",
)


def is_external_api_intent(cmd: str) -> bool:
    """Return True only when command genuinely needs an external Cloud API call."""
    clean = cmd.lower().strip()
    if any(clean.startswith(p) for p in _EXTERNAL_API_PREFIXES):
        # Local exceptions inside "what is ...": time, date, memory, battery
        if clean.startswith(("what is the time", "what is the date", "what is in your memory")):
            return False
        return True
    if any(k in clean for k in ("weather", "wikipedia", "what's happening in the world")):
        return True
    return False


# Global singleton index
local_app_index = LocalAppIndex()
