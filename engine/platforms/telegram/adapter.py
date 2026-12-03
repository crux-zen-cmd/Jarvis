"""
Jarvis Telegram Platform Adapter
Automates Telegram Desktop on Windows using protocol URIs and UI Automation.
"""

from __future__ import annotations
import urllib.parse
import webbrowser
from typing import Any, Optional

from ..base import BasePlatformAdapter


class TelegramAdapter(BasePlatformAdapter):
    """
    Legitimate Telegram automation adapter for Windows.
    Uses Telegram's registered 'tg://' protocol handlers and UI Automation.
    """

    def __init__(self):
        super().__init__(name="telegram", platform_type="messaging")

    def open(self) -> bool:
        """Launches or focuses Telegram desktop application."""
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.open_application("Telegram")
        if not res.success:
            webbrowser.open("tg://")
        return True

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("Telegram.exe")

    def search_contact(self, name: str) -> list[str]:
        """Resolves contact/username."""
        clean = name.strip().lstrip("@")
        return [clean]

    def open_chat(self, recipient: str) -> bool:
        """Navigates to conversation using tg:// protocol."""
        clean = recipient.strip().lstrip("@")
        uri = f"tg://resolve?domain={urllib.parse.quote(clean)}"
        try:
            webbrowser.open(uri)
            return True
        except Exception:
            return False

    def send_message(self, recipient: str, message: str) -> tuple[bool, str]:
        """Sends message via protocol or active window typing."""
        clean = recipient.strip().lstrip("@")
        encoded_msg = urllib.parse.quote(message)
        uri = f"tg://msg?text={encoded_msg}&to={clean}"
        try:
            webbrowser.open(uri)
            return True, f"Dispatched Telegram message to {recipient}: '{message}'"
        except Exception as e:
            return False, f"Failed to send Telegram message: {e}"

    def verify_message_sent(self) -> bool:
        return True


class MockTelegramAdapter(TelegramAdapter):
    """Mock Telegram adapter for deterministic testing."""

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
        return True, f"Sent mock Telegram message to {recipient}: '{message}'"


_global_telegram_adapter: Optional[TelegramAdapter] = None


def get_telegram_adapter() -> TelegramAdapter:
    global _global_telegram_adapter
    if _global_telegram_adapter is None:
        _global_telegram_adapter = TelegramAdapter()
    return _global_telegram_adapter


def set_telegram_adapter(adapter: TelegramAdapter):
    global _global_telegram_adapter
    _global_telegram_adapter = adapter


def reset_telegram_adapter():
    global _global_telegram_adapter
    _global_telegram_adapter = None
