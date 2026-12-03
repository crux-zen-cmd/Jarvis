"""
Jarvis Browser Automation Package
"""

from .dom import DOMElement, DOMParser, PageObservation
from .safety import BrowserSafetyManager
from .tools import BrowserTools
from .agent import BrowserStep, BrowserAgentResult, BrowserAgent, MockBrowserAgent

_BROWSER_AGENT: BrowserAgent | None = None


def get_browser_agent() -> BrowserAgent:
    """Returns the global BrowserAgent instance, initializing a default if needed."""
    global _BROWSER_AGENT
    if _BROWSER_AGENT is None:
        _BROWSER_AGENT = BrowserAgent()
    return _BROWSER_AGENT


def set_browser_agent(agent: BrowserAgent) -> None:
    """Overrides the global BrowserAgent instance (useful for MockBrowserAgent injection)."""
    global _BROWSER_AGENT
    _BROWSER_AGENT = agent


def reset_browser_agent() -> None:
    """Resets the global BrowserAgent instance."""
    global _BROWSER_AGENT
    _BROWSER_AGENT = None


__all__ = [
    "DOMElement",
    "DOMParser",
    "PageObservation",
    "BrowserSafetyManager",
    "BrowserTools",
    "BrowserStep",
    "BrowserAgentResult",
    "BrowserAgent",
    "MockBrowserAgent",
    "get_browser_agent",
    "set_browser_agent",
    "reset_browser_agent",
]
