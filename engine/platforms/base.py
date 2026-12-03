"""
Jarvis Platform Adapter Base Interface
Defines the contract for all platform-specific adapters (WhatsApp, Gmail, Spotify, VS Code, etc.).
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Optional


class BasePlatformAdapter(ABC):
    """
    Abstract base class for all JARVIS platform adapters.
    
    Architectural Principle:
    - The LLM decides WHAT needs to happen.
    - The tools decide HOW it happens.
    - The platform adapter decides HOW to interact with that specific platform.
    """

    def __init__(self, name: str, platform_type: str = "generic"):
        self.name = name
        self.platform_type = platform_type
        self.is_connected = False

    @abstractmethod
    def open(self) -> bool:
        """Launch, focus, or navigate to the platform."""
        pass

    @abstractmethod
    def is_ready(self) -> bool:
        """Check if platform is currently running, focused, and ready for input."""
        pass

    def close(self) -> bool:
        """Safely close or disconnect from the platform."""
        self.is_connected = False
        return True

    def get_status(self) -> dict[str, Any]:
        """Return diagnostic status of the adapter."""
        return {
            "name": self.name,
            "platform_type": self.platform_type,
            "is_connected": self.is_connected,
            "is_ready": self.is_ready(),
        }
