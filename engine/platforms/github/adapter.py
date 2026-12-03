"""
Jarvis GitHub Platform Adapter
Automates GitHub navigation, repository viewing, search, and interactions.
"""

from __future__ import annotations
import urllib.parse
from typing import Any, Optional

from ..base import BasePlatformAdapter


class GitHubAdapter(BasePlatformAdapter):
    """
    Legitimate GitHub automation adapter.
    Uses BrowserTools and BrowserAgent to open repositories, list repositories, and search GitHub.
    """

    def __init__(self):
        super().__init__(name="github", platform_type="developer")

    def open(self) -> bool:
        """Navigates to GitHub."""
        from ...browser import get_browser_agent
        return get_browser_agent().tools.navigate("https://github.com")

    def is_ready(self) -> bool:
        from ...browser import get_browser_agent
        return "github.com" in get_browser_agent().tools.current_url

    def open_repositories(self) -> tuple[bool, str]:
        """Navigates to user repositories or repositories tab."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        # Execute goal to find user repositories
        result = agent.execute_goal("Open GitHub and open my repository.")
        return result.success, result.message

    def open_repo(self, repo_name: str) -> tuple[bool, str]:
        """Navigates directly to a repository."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        url = f"https://github.com/{repo_name.strip()}"
        ok = agent.tools.navigate(url)
        return ok, f"Opened GitHub repository {repo_name}"

    def search(self, query: str) -> tuple[bool, str]:
        """Searches GitHub for repositories or code."""
        from ...browser import get_browser_agent
        agent = get_browser_agent()
        search_url = f"https://github.com/search?q={urllib.parse.quote_plus(query.strip())}"
        ok = agent.tools.navigate(search_url)
        return ok, f"Searched GitHub for '{query}'"


class MockGitHubAdapter(GitHubAdapter):
    """Mock GitHub adapter for testing."""

    def __init__(self):
        super().__init__()
        self.opened_repos: list[str] = []

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def open_repositories(self) -> tuple[bool, str]:
        self.opened_repos.append("my-repositories")
        return True, "Opened user repositories on GitHub."

    def open_repo(self, repo_name: str) -> tuple[bool, str]:
        self.opened_repos.append(repo_name)
        return True, f"Opened mock GitHub repository {repo_name}."

    def search(self, query: str) -> tuple[bool, str]:
        return True, f"Searched GitHub for '{query}'"


_global_github_adapter: Optional[GitHubAdapter] = None


def get_github_adapter() -> GitHubAdapter:
    global _global_github_adapter
    if _global_github_adapter is None:
        _global_github_adapter = GitHubAdapter()
    return _global_github_adapter


def set_github_adapter(adapter: GitHubAdapter):
    global _global_github_adapter
    _global_github_adapter = adapter


def reset_github_adapter():
    global _global_github_adapter
    _global_github_adapter = None
