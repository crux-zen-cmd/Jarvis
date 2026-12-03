"""
Jarvis Chrome & Edge Browser Platform Adapters
Integrates Google Chrome and Microsoft Edge with JARVIS Browser Tools and Agent.
"""

from __future__ import annotations
import urllib.parse
from typing import Any, Optional

from ..base import BasePlatformAdapter


class ChromeAdapter(BasePlatformAdapter):
    """
    Legitimate Google Chrome browser adapter for Windows.
    Uses BrowserTools and BrowserAgent to automate Chrome.
    """

    def __init__(self):
        super().__init__(name="chrome", platform_type="browser")

    def open(self) -> bool:
        """Launches or focuses Google Chrome."""
        from ...browser import get_browser_agent
        return get_browser_agent().tools.open_browser("chrome")

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("chrome.exe")

    def search(self, query: str) -> tuple[bool, str]:
        """Performs Google search via Chrome."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        ok = agent.tools.search(query, engine="google")
        return ok, f"Searched Chrome for '{query}'"

    def navigate(self, url: str) -> bool:
        """Navigates to URL in Chrome."""
        from ...browser import get_browser_agent
        return get_browser_agent().tools.navigate(url)


class EdgeAdapter(BasePlatformAdapter):
    """
    Legitimate Microsoft Edge browser adapter for Windows.
    Uses BrowserTools and BrowserAgent to automate Edge.
    """

    def __init__(self):
        super().__init__(name="edge", platform_type="browser")

    def open(self) -> bool:
        """Launches or focuses Microsoft Edge."""
        from ...browser import get_browser_agent
        return get_browser_agent().tools.open_browser("edge")

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("msedge.exe")

    def search(self, query: str) -> tuple[bool, str]:
        """Performs search via Microsoft Edge."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        ok = agent.tools.search(query, engine="bing")
        return ok, f"Searched Edge for '{query}'"

    def navigate(self, url: str) -> bool:
        """Navigates to URL in Edge."""
        from ...browser import get_browser_agent
        return get_browser_agent().tools.navigate(url)


class MockChromeAdapter(ChromeAdapter):
    """Mock Chrome adapter for testing."""

    def __init__(self):
        super().__init__()
        self.searches: list[str] = []
        self.urls: list[str] = []

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def search(self, query: str) -> tuple[bool, str]:
        self.searches.append(query)
        return True, f"Searched Chrome for '{query}'"

    def navigate(self, url: str) -> bool:
        self.urls.append(url)
        return True


class MockEdgeAdapter(EdgeAdapter):
    """Mock Edge adapter for testing."""

    def __init__(self):
        super().__init__()
        self.searches: list[str] = []
        self.urls: list[str] = []

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def search(self, query: str) -> tuple[bool, str]:
        self.searches.append(query)
        return True, f"Searched Edge for '{query}'"

    def navigate(self, url: str) -> bool:
        self.urls.append(url)
        return True


_global_chrome_adapter: Optional[ChromeAdapter] = None
_global_edge_adapter: Optional[EdgeAdapter] = None


def get_chrome_adapter() -> ChromeAdapter:
    global _global_chrome_adapter
    if _global_chrome_adapter is None:
        _global_chrome_adapter = ChromeAdapter()
    return _global_chrome_adapter


def get_edge_adapter() -> EdgeAdapter:
    global _global_edge_adapter
    if _global_edge_adapter is None:
        _global_edge_adapter = EdgeAdapter()
    return _global_edge_adapter
