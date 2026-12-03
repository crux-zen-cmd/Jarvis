"""
Jarvis Gmail Platform Package
"""

from .adapter import (
    GmailAdapter,
    MockGmailAdapter,
    generate_email_subject,
    locate_requested_file,
    sanitize_secret_output,
)

_GMAIL_ADAPTER: GmailAdapter | None = None


def get_gmail_adapter() -> GmailAdapter:
    """Returns the active global Gmail adapter, initializing a default if needed."""
    global _GMAIL_ADAPTER
    if _GMAIL_ADAPTER is None:
        _GMAIL_ADAPTER = GmailAdapter()
    return _GMAIL_ADAPTER


def set_gmail_adapter(adapter: GmailAdapter) -> None:
    """Overrides the global Gmail adapter (useful for injecting MockGmailAdapter in tests)."""
    global _GMAIL_ADAPTER
    _GMAIL_ADAPTER = adapter


def reset_gmail_adapter() -> None:
    """Resets the global Gmail adapter to the default uninitialized state."""
    global _GMAIL_ADAPTER
    _GMAIL_ADAPTER = None


__all__ = [
    "GmailAdapter",
    "MockGmailAdapter",
    "get_gmail_adapter",
    "set_gmail_adapter",
    "reset_gmail_adapter",
    "generate_email_subject",
    "locate_requested_file",
    "sanitize_secret_output",
]
