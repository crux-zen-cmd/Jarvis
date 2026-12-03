"""
Jarvis Universal Action Engine — Core Types and Data Models
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class RiskLevel(str, Enum):
    """
    Action Risk Categorization:
    - LOW: Read-only, web searches, launching applications, navigation.
    - MEDIUM: Typing into active windows, creating drafts, clicking, UI navigation.
    - HIGH: Sending messages/emails, deleting files, external submissions, financial actions.
    """
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass
class ActionResult:
    """Outcome of a single tool execution."""
    success: bool
    output: Any = None
    error: Optional[str] = None
    verified: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "output": str(self.output) if self.output is not None else None,
            "error": self.error,
            "verified": self.verified,
            "metadata": self.metadata,
        }


@dataclass
class ActionStep:
    """A single step in a multi-step ActionPlan."""
    tool_name: str
    parameters: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    risk_level: RiskLevel = RiskLevel.LOW
    status: str = "pending"  # "pending", "running", "completed", "failed", "cancelled", "skipped"
    result: Optional[ActionResult] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "parameters": self.parameters,
            "description": self.description,
            "risk_level": self.risk_level.value if isinstance(self.risk_level, RiskLevel) else self.risk_level,
            "status": self.status,
            "result": self.result.to_dict() if self.result else None,
        }


@dataclass
class ActionPlan:
    """
    Structured action plan generated from natural language command.
    Matches the Phase 1 schema required by JARVIS.
    """
    intent: str
    platform: Optional[str] = None
    recipient: Optional[str] = None
    message: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None
    query: Optional[str] = None
    application: Optional[str] = None
    url: Optional[str] = None
    requires_confirmation: bool = False
    raw_command: str = ""
    attachments: list[str] = field(default_factory=list)
    steps: list[ActionStep] = field(default_factory=list)
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to clean JSON-serializable dictionary."""
        data: dict[str, Any] = {
            "intent": self.intent,
        }
        if self.platform is not None:
            data["platform"] = self.platform
        if self.recipient is not None:
            data["recipient"] = self.recipient
        if self.message is not None:
            data["message"] = self.message
        if self.subject is not None:
            data["subject"] = self.subject
        if self.body is not None:
            data["body"] = self.body
        if self.query is not None:
            data["query"] = self.query
        if self.application is not None:
            data["application"] = self.application
        if self.url is not None:
            data["url"] = self.url
        if self.attachments:
            data["attachments"] = self.attachments
        data["requires_confirmation"] = self.requires_confirmation

        # Include detailed steps
        data["steps"] = [step.to_dict() for step in self.steps]
        return data
