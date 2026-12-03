"""
Jarvis Slack Platform Adapter
Automates Slack Desktop on Windows using protocol URIs and UI Automation.
"""

from __future__ import annotations
import urllib.parse
import webbrowser
from typing import Any, Optional

from ..base import BasePlatformAdapter


class SlackAdapter(BasePlatformAdapter):
    """
    Legitimate Slack automation adapter for Windows.
    Uses Slack desktop process automation and 'slack://' protocol handlers.
    """

    def __init__(self):
        super().__init__(name="slack", platform_type="messaging")

    def open(self) -> bool:
        """Launches or focuses Slack desktop application."""
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.open_application("Slack")
        if not res.success:
            webbrowser.open("slack://")
        return True

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("slack.exe")

    def search_contact(self, name: str) -> list[str]:
        return [name.strip()]

    def open_chat(self, recipient: str) -> bool:
        """Focuses Slack and uses Jump To (Ctrl+K) quick switcher."""
        self.open()
        try:
            import pyautogui
            import time
            time.sleep(0.5)
            pyautogui.hotkey("ctrl", "k")
            time.sleep(0.3)
            pyautogui.write(recipient, interval=0.03)
            time.sleep(0.3)
            pyautogui.press("enter")
            return True
        except Exception:
            return False

    def send_message(self, recipient: str, message: str) -> tuple[bool, str]:
        """Sends message in current Slack conversation."""
        self.open_chat(recipient)
        try:
            import pyautogui
            import pyperclip
            import time
            time.sleep(0.5)
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.2)
            pyautogui.press("enter")
            return True, f"Sent Slack message to {recipient}: '{message}'"
        except Exception as e:
            return False, f"Failed to send Slack message: {e}"


class MockSlackAdapter(SlackAdapter):
    """Mock Slack adapter for unit testing."""

    def __init__(self):
        super().__init__()
        self.sent_messages: list[dict[str, str]] = []

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def open_chat(self, recipient: str) -> bool:
        return True

    def send_message(self, recipient: str, message: str) -> tuple[bool, str]:
        self.sent_messages.append({"recipient": recipient, "message": message})
        return True, f"Sent mock Slack message to {recipient}: '{message}'"


_global_slack_adapter: Optional[SlackAdapter] = None


def get_slack_adapter() -> SlackAdapter:
    global _global_slack_adapter
    if _global_slack_adapter is None:
        _global_slack_adapter = SlackAdapter()
    return _global_slack_adapter


def set_slack_adapter(adapter: SlackAdapter):
    global _global_slack_adapter
    _global_slack_adapter = adapter


def reset_slack_adapter():
    global _global_slack_adapter
    _global_slack_adapter = None
