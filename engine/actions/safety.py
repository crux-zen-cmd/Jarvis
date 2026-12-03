"""
Jarvis Universal Action Engine — Safety and Risk Management
"""

from __future__ import annotations
from typing import Any
from .types import RiskLevel, ActionPlan, ActionStep
from .config import DEFAULT_CONFIG, ActionConfig


class SafetyManager:
    """
    Manages risk levels, confirmation gating, and authorization for computer actions.
    Ensures that high-risk actions (sending messages, sending emails, deleting files)
    cannot be executed without explicit confirmation unless marked as trusted.
    """

    def __init__(self, config: ActionConfig = DEFAULT_CONFIG):
        self.config = config

    def assess_risk(self, tool_name: str, parameters: dict[str, Any]) -> RiskLevel:
        """Determine risk level of an action."""
        high_risk_tools = {"send_message", "send_email", "delete_file", "post_social", "purchase"}
        medium_risk_tools = {"type_text", "click", "press_key", "prepare_message", "draft_email"}

        if tool_name in high_risk_tools:
            return RiskLevel.HIGH
        elif tool_name in medium_risk_tools:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def requires_confirmation(self, plan: ActionPlan | ActionStep) -> bool:
        """
        Check if an action plan or step requires user confirmation before proceeding.
        """
        if isinstance(plan, ActionPlan):
            # Check if any step in plan is high risk
            has_high_risk = any(step.risk_level == RiskLevel.HIGH for step in plan.steps)
            if not has_high_risk and plan.intent in {"send_message", "send_email"}:
                has_high_risk = True

            if has_high_risk:
                # Check if trusted in config
                if plan.intent == "send_message" and self.config.trusted_actions.get("whatsapp_send", False):
                    return False
                if plan.intent == "send_email" and self.config.trusted_actions.get("email_send", False):
                    return False
                return True
            return False

        elif isinstance(plan, ActionStep):
            if plan.risk_level == RiskLevel.HIGH:
                action_key = f"{plan.tool_name}"
                if self.config.trusted_actions.get(action_key, False):
                    return False
                return True
            return False

        return False
