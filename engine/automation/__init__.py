"""
Jarvis Computer Automation Package
Exposes core Windows automation, application discovery, screen observation, and verification.
"""

from .discovery import ApplicationDiscovery, AppTarget
from .observation import ScreenObservation, observe_screen, get_active_window_info
from .core import ComputerAutomation, DEFAULT_AUTOMATION
from .verification import (
    ResilientExecutor,
    AutomationError,
    ApplicationNotFoundError,
    ApplicationNotRespondingError,
    ActionTimeoutError,
    VerificationFailedError,
)

__all__ = [
    "ApplicationDiscovery",
    "AppTarget",
    "ScreenObservation",
    "observe_screen",
    "get_active_window_info",
    "ComputerAutomation",
    "DEFAULT_AUTOMATION",
    "ResilientExecutor",
    "AutomationError",
    "ApplicationNotFoundError",
    "ApplicationNotRespondingError",
    "ActionTimeoutError",
    "VerificationFailedError",
]
