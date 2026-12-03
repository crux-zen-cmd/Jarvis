"""
Jarvis Visual Studio Code Platform Adapter
Automates VS Code on Windows using the official 'code' CLI and workspace launchers.
"""

from __future__ import annotations
import os
import shutil
import subprocess
from typing import Any, Optional

from ..base import BasePlatformAdapter


class VSCodeAdapter(BasePlatformAdapter):
    """
    Legitimate Visual Studio Code automation adapter for Windows.
    Uses the official 'code' command-line interface.
    """

    def __init__(self):
        super().__init__(name="vscode", platform_type="editor")
        self._code_binary = self._find_code_binary()

    def _find_code_binary(self) -> str:
        # Check standard PATH
        binary = shutil.which("code")
        if binary:
            return binary

        # Check standard installation locations on Windows
        username = os.getlogin()
        possible_paths = [
            rf"C:\Users\{username}\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd",
            rf"C:\Users\{username}\AppData\Local\Programs\Microsoft VS Code\Code.exe",
            r"C:\Program Files\Microsoft VS Code\bin\code.cmd",
            r"C:\Program Files\Microsoft VS Code\Code.exe",
        ]
        for p in possible_paths:
            if os.path.exists(p):
                return p
        return "code"

    def open(self, path: Optional[str] = None) -> bool:
        """Launches VS Code or opens a specific file/folder."""
        cmd = [self._code_binary]
        if path:
            cmd.append(os.path.abspath(path))
        try:
            subprocess.Popen(cmd, shell=True)
            return True
        except Exception:
            from ...automation import DEFAULT_AUTOMATION
            res = DEFAULT_AUTOMATION.open_application("Visual Studio Code")
            return res.success

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("Code.exe")

    def open_file(self, file_path: str, line: Optional[int] = None) -> bool:
        """Opens a file at a specific line using 'code -g <file>:<line>'."""
        abs_path = os.path.abspath(file_path)
        target = f"{abs_path}:{line}" if line else abs_path
        cmd = [self._code_binary, "-g", target]
        try:
            subprocess.Popen(cmd, shell=True)
            return True
        except Exception:
            return False

    def open_workspace(self, folder_path: str) -> bool:
        """Opens a workspace directory in a new or reused window."""
        return self.open(folder_path)


class MockVSCodeAdapter(VSCodeAdapter):
    """Mock VS Code adapter for testing."""

    def __init__(self):
        super().__init__()
        self.opened_paths: list[str] = []

    def open(self, path: Optional[str] = None) -> bool:
        if path:
            self.opened_paths.append(path)
        return True

    def is_ready(self) -> bool:
        return True

    def open_file(self, file_path: str, line: Optional[int] = None) -> bool:
        self.opened_paths.append(f"{file_path}:{line}" if line else file_path)
        return True

    def open_workspace(self, folder_path: str) -> bool:
        self.opened_paths.append(folder_path)
        return True


_global_vscode_adapter: Optional[VSCodeAdapter] = None


def get_vscode_adapter() -> VSCodeAdapter:
    global _global_vscode_adapter
    if _global_vscode_adapter is None:
        _global_vscode_adapter = VSCodeAdapter()
    return _global_vscode_adapter


def set_vscode_adapter(adapter: VSCodeAdapter):
    global _global_vscode_adapter
    _global_vscode_adapter = adapter


def reset_vscode_adapter():
    global _global_vscode_adapter
    _global_vscode_adapter = None
