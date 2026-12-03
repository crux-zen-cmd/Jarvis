"""
Jarvis File Explorer Platform Adapter
Automates Windows File Explorer using official explorer.exe commands and shell integration.
"""

from __future__ import annotations
import os
import subprocess
from typing import Any, Optional

from ..base import BasePlatformAdapter


class FileExplorerAdapter(BasePlatformAdapter):
    """
    Legitimate Windows File Explorer automation adapter.
    Uses 'explorer.exe' flags to open directories, highlight files, and access special folders.
    """

    KNOWN_FOLDERS = {
        "downloads": lambda: os.path.join(os.path.expanduser("~"), "Downloads"),
        "documents": lambda: os.path.join(os.path.expanduser("~"), "Documents"),
        "desktop": lambda: os.path.join(os.path.expanduser("~"), "Desktop"),
        "music": lambda: os.path.join(os.path.expanduser("~"), "Music"),
        "pictures": lambda: os.path.join(os.path.expanduser("~"), "Pictures"),
        "videos": lambda: os.path.join(os.path.expanduser("~"), "Videos"),
    }

    def __init__(self):
        super().__init__(name="file_explorer", platform_type="shell")

    def open(self, path: Optional[str] = None) -> bool:
        """Opens File Explorer at the specified directory, or user home by default."""
        target_path = self._resolve_path(path)
        try:
            subprocess.Popen(["explorer.exe", target_path])
            return True
        except Exception:
            return False

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("explorer.exe")

    def select_file(self, file_path: str) -> bool:
        """Opens File Explorer with the target file selected and highlighted."""
        abs_path = os.path.abspath(file_path)
        if not os.path.exists(abs_path):
            return False
        try:
            subprocess.Popen(["explorer.exe", f"/select,{abs_path}"])
            return True
        except Exception:
            return False

    def open_known_folder(self, name: str) -> bool:
        """Opens one of the known Windows special folders (Downloads, Documents, Desktop, etc.)."""
        key = name.lower().strip()
        if key in self.KNOWN_FOLDERS:
            folder_path = self.KNOWN_FOLDERS[key]()
            return self.open(folder_path)
        return self.open()

    def _resolve_path(self, path: Optional[str]) -> str:
        if not path:
            return os.path.expanduser("~")
        clean = path.lower().strip()
        if clean in self.KNOWN_FOLDERS:
            return self.KNOWN_FOLDERS[clean]()
        return os.path.abspath(path)


class MockFileExplorerAdapter(FileExplorerAdapter):
    """Mock File Explorer adapter for testing."""

    def __init__(self):
        super().__init__()
        self.opened_paths: list[str] = []
        self.selected_files: list[str] = []

    def open(self, path: Optional[str] = None) -> bool:
        self.opened_paths.append(path or "default")
        return True

    def is_ready(self) -> bool:
        return True

    def select_file(self, file_path: str) -> bool:
        self.selected_files.append(file_path)
        return True


_global_explorer_adapter: Optional[FileExplorerAdapter] = None


def get_explorer_adapter() -> FileExplorerAdapter:
    global _global_explorer_adapter
    if _global_explorer_adapter is None:
        _global_explorer_adapter = FileExplorerAdapter()
    return _global_explorer_adapter


def set_explorer_adapter(adapter: FileExplorerAdapter):
    global _global_explorer_adapter
    _global_explorer_adapter = adapter


def reset_explorer_adapter():
    global _global_explorer_adapter
    _global_explorer_adapter = None
