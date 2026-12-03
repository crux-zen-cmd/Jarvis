"""
Jarvis YouTube Platform Adapter
Automates YouTube navigation, video search, and playback controls.
"""

from __future__ import annotations
import urllib.parse
from typing import Any, Optional

from ..base import BasePlatformAdapter


class YouTubeAdapter(BasePlatformAdapter):
    """
    Legitimate YouTube automation adapter.
    Uses BrowserTools and BrowserAgent to search, open, and play videos on YouTube.
    """

    def __init__(self):
        super().__init__(name="youtube", platform_type="media")

    def open(self) -> bool:
        """Navigates to YouTube homepage."""
        from ...browser import get_browser_agent
        return get_browser_agent().tools.navigate("https://www.youtube.com")

    def is_ready(self) -> bool:
        from ...browser import get_browser_agent
        return "youtube.com" in get_browser_agent().tools.current_url

    def search(self, query: str) -> tuple[bool, str]:
        """Searches YouTube for tutorials, videos, or songs."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query.strip())}"
        ok = agent.tools.navigate(search_url)
        return ok, f"Searched YouTube for '{query}'"

    def play_video(self, query: str) -> tuple[bool, str]:
        """Executes full search and play cycle on YouTube via BrowserAgent."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        result = agent.execute_goal(f"Go to YouTube and search for {query}")
        return result.success, result.message


class MockYouTubeAdapter(YouTubeAdapter):
    """Mock YouTube adapter for testing."""

    def __init__(self):
        super().__init__()
        self.queries: list[str] = []

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def search(self, query: str) -> tuple[bool, str]:
        self.queries.append(query)
        return True, f"Searched YouTube for '{query}'"

    def play_video(self, query: str) -> tuple[bool, str]:
        self.queries.append(query)
        return True, f"Playing '{query}' on YouTube."


_global_youtube_adapter: Optional[YouTubeAdapter] = None


def get_youtube_adapter() -> YouTubeAdapter:
    global _global_youtube_adapter
    if _global_youtube_adapter is None:
        _global_youtube_adapter = YouTubeAdapter()
    return _global_youtube_adapter


def set_youtube_adapter(adapter: YouTubeAdapter):
    global _global_youtube_adapter
    _global_youtube_adapter = adapter


def reset_youtube_adapter():
    global _global_youtube_adapter
    _global_youtube_adapter = None
