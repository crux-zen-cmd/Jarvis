"""
Jarvis Browser Automation — Safety Guardrails
Enforces confirmation for high-risk browser actions:
- purchase (e.g. checkout, pay, buy now)
- submit application (e.g. submit application, register, apply now)
- send message (e.g. contact form, send enquiry)
- publish post (e.g. tweet, post, publish, share publicly)
- delete content (e.g. delete account, remove repository, drop data)
"""

from __future__ import annotations
import re
from typing import Optional


class BrowserSafetyManager:
    """Detects and gates potentially destructive or irreversible browser actions."""

    # Categorized sensitive triggers
    SENSITIVE_CATEGORIES: dict[str, list[str]] = {
        "purchase": [
            "buy now", "purchase", "place order", "checkout", "pay now",
            "complete payment", "confirm purchase", "order now"
        ],
        "submit application": [
            "submit application", "apply now", "register now", "submit registration",
            "complete application", "finish application"
        ],
        "send message": [
            "send message", "contact us", "send enquiry", "submit feedback", "send form"
        ],
        "publish post": [
            "publish", "publish post", "tweet", "post now", "share publicly", "broadcast"
        ],
        "delete content": [
            "delete", "delete account", "delete repository", "remove permanently",
            "drop", "destroy", "erase"
        ],
    }

    @classmethod
    def check_action(
        cls,
        action_type: str,
        target_label: str = "",
        url: str = "",
        input_text: str = "",
    ) -> tuple[bool, Optional[str], Optional[str]]:
        """
        Inspects an impending browser action.
        Returns:
            (requires_confirmation: bool, category: Optional[str], warning_message: Optional[str])
        """
        combined = f"{action_type} {target_label} {input_text}".lower().strip()

        for category, triggers in cls.SENSITIVE_CATEGORIES.items():
            for trigger in triggers:
                if trigger in combined:
                    warning = (
                        f"Action '{action_type}' on '{target_label or url}' is categorized as '{category}'. "
                        f"Confirmation is required before proceeding."
                    )
                    return True, category, warning

        return False, None, None
