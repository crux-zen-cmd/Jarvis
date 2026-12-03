"""
Jarvis Discord Platform Adapter
Automates Discord Desktop on Windows using protocol URIs and UI Automation.
"""

from __future__ import annotations
import urllib.parse
import webbrowser
from typing import Any, Optional

from ..base import BasePlatformAdapter


class DiscordAdapter(BasePlatformAdapter):
    """
    Legitimate Discord automation adapter for Windows.
    Uses Discord desktop process automation and 'discord://' protocol handlers.
    """

    def __init__(self):
        super().__init__(name="discord", platform_type="messaging")

    def open(self) -> bool:
        """Launches or focuses Discord desktop application."""
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.open_application("Discord")
        if not res.success:
            webbrowser.open("discord://")
        return True

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("Discord.exe")

    def search_contact(self, name: str) -> list[str]:
        return [name.strip()]

    def open_chat(self, recipient: str) -> bool:
        """Focuses Discord and uses quick-switcher (Ctrl+K) to find user/channel."""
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
        """Sends message in current Discord channel/DM."""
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
            return True, f"Sent Discord message to {recipient}: '{message}'"
        except Exception as e:
            return False, f"Failed to send Discord message: {e}"


class MockDiscordAdapter(DiscordAdapter):
    """Mock Discord adapter for unit testing."""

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
        return True, f"Sent mock Discord message to {recipient}: '{message}'"


_global_discord_adapter: Optional[DiscordAdapter] = None


def get_discord_adapter() -> DiscordAdapter:
    global _global_discord_adapter
    if _global_discord_adapter is None:
        _global_discord_adapter = DiscordAdapter()
    return _global_discord_adapter


def set_discord_adapter(adapter: DiscordAdapter):
    global _global_discord_adapter
    _global_discord_adapter = adapter


def reset_discord_adapter():
    global _global_discord_adapter
    _global_discord_adapter = None
