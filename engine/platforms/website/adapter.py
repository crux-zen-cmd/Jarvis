"""
Jarvis Generic Website Platform Adapter
Automates interactions with arbitrary/unfamiliar websites using BrowserAgent.
"""

from __future__ import annotations
from typing import Any, Optional

from ..base import BasePlatformAdapter


class WebsiteAdapter(BasePlatformAdapter):
    """
    Legitimate generic website automation adapter.
    Uses BrowserAgent's DOM inspection, accessibility tree, and safety verification.
    """

    def __init__(self):
        super().__init__(name="website", platform_type="web")

    def open(self, url: str = "https://google.com") -> bool:
        from ...browser import get_browser_agent
        return get_browser_agent().tools.navigate(url)

    def is_ready(self) -> bool:
        from ...browser import get_browser_agent
        return bool(get_browser_agent().tools.current_url)

    def execute_goal(self, goal: str) -> tuple[bool, str]:
        from ...browser import get_browser_agent
        result = get_browser_agent().execute_goal(goal)
        return result.success, result.message


class MockWebsiteAdapter(WebsiteAdapter):
    """Mock generic website adapter."""

    def open(self, url: str = "https://google.com") -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def execute_goal(self, goal: str) -> tuple[bool, str]:
        return True, f"Executed website goal: '{goal}'"


_global_website_adapter: Optional[WebsiteAdapter] = None


def get_website_adapter() -> WebsiteAdapter:
    global _global_website_adapter
    if _global_website_adapter is None:
        _global_website_adapter = WebsiteAdapter()
    return _global_website_adapter
