"""
Jarvis Desktop Applications Platform Adapter
Automates Windows desktop applications using ComputerAutomation and ApplicationLauncher.
"""

from __future__ import annotations
from typing import Any, Optional

from ..base import BasePlatformAdapter


class DesktopAdapter(BasePlatformAdapter):
    """
    Legitimate Windows desktop application automation adapter.
    Uses ComputerAutomation layer (UI Automation, Win32, AppDiscovery).
    """

    def __init__(self, app_name: str = "desktop"):
        super().__init__(name=app_name, platform_type="desktop")
        self.app_name = app_name

    def open(self, app_name: Optional[str] = None) -> bool:
        target = app_name or self.app_name
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.open_application(target)
        return res.success

    def is_ready(self, app_name: Optional[str] = None) -> bool:
        target = app_name or self.app_name
        from ...automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.wait_for_application(target, timeout=2.0)

    def close(self, app_name: Optional[str] = None) -> bool:
        target = app_name or self.app_name
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.close_application(target)
        return res.success


class MockDesktopAdapter(DesktopAdapter):
    """Mock desktop application adapter."""

    def open(self, app_name: Optional[str] = None) -> bool:
        return True

    def is_ready(self, app_name: Optional[str] = None) -> bool:
        return True

    def close(self, app_name: Optional[str] = None) -> bool:
        return True


_global_desktop_adapter: Optional[DesktopAdapter] = None


def get_desktop_adapter() -> DesktopAdapter:
    global _global_desktop_adapter
    if _global_desktop_adapter is None:
        _global_desktop_adapter = DesktopAdapter()
    return _global_desktop_adapter
