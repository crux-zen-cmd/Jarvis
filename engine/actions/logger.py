"""
Jarvis Universal Action Engine — Structured Logging and Security Scrubbing
"""

from __future__ import annotations
import re
from typing import Any
from .types import ActionPlan, ActionStep, ActionResult


SENSITIVE_KEYS = {
    "password", "passwd", "pwd", "token", "auth_token", "api_key",
    "secret", "otp", "pin", "cvv", "credit_card", "card_number", "private_key"
}

OTP_PATTERN = re.compile(r"\b\d{4,8}\b")


def scrub_sensitive_data(data: Any) -> Any:
    """Recursively scrub sensitive keys and tokens from logged structures."""
    if isinstance(data, dict):
        scrubbed = {}
        for k, v in data.items():
            if any(s in k.lower() for s in SENSITIVE_KEYS):
                scrubbed[k] = "[REDACTED]"
            else:
                scrubbed[k] = scrub_sensitive_data(v)
        return scrubbed
    elif isinstance(data, list):
        return [scrub_sensitive_data(item) for item in data]
    elif isinstance(data, str):
        # Don't log full auth tokens
        if len(data) > 60 and ("bearer" in data.lower() or "eyj" in data.lower()):
            return "[REDACTED TOKEN]"
        return data
    return data


class ActionLogger:
    """
    Emits standardized structured action logs for JARVIS automation.
    Format:
    [INTENT]
    [PLATFORM]
    [ACTION]
    [PARAMETERS]
    [RESULT]
    [VERIFICATION]
    """

    @staticmethod
    def log_plan(plan: ActionPlan):
        print("\n" + "=" * 48)
        print(" [JARVIS ACTION PLAN] ")
        print("=" * 48)
        print(f"[INTENT]       {plan.intent}")
        if plan.platform:
            print(f"[PLATFORM]     {plan.platform}")
        if plan.recipient:
            print(f"[RECIPIENT]    {plan.recipient}")
        if plan.query:
            print(f"[QUERY]        {plan.query}")
        if plan.application:
            print(f"[APPLICATION]  {plan.application}")
        print(f"[CONFIRMATION] {'REQUIRED' if plan.requires_confirmation else 'AUTOMATIC'}")
        print(f"[STEPS]        {len(plan.steps)} total step(s)")
        for idx, step in enumerate(plan.steps, 1):
            params = scrub_sensitive_data(step.parameters)
            print(f"  Step {idx}: {step.tool_name}({params}) [Risk: {step.risk_level.value}]")
        print("=" * 48 + "\n")

    @staticmethod
    def log_step(
        intent: str,
        platform: str | None,
        action: str,
        parameters: dict[str, Any],
        result: ActionResult | None = None,
        verification_msg: str | None = None,
    ):
        scrubbed_params = scrub_sensitive_data(parameters)
        print(f"[INTENT]       {intent}")
        if platform:
            print(f"[PLATFORM]     {platform}")
        print(f"[ACTION]       {action}")
        print(f"[PARAMETERS]   {scrubbed_params}")

        if result:
            status_str = "success" if result.success else f"failed ({result.error})"
            print(f"[RESULT]       {status_str}")
            verify_str = "verified=True" if result.verified else (verification_msg or "pending/unverified")
            print(f"[VERIFICATION] {verify_str}")
        print("-" * 35)
