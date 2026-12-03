"""
Jarvis Universal Action Engine — Base Tool Abstraction
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any
from .types import ActionResult, RiskLevel


class Tool(ABC):
    """
    Abstract base class for all controllable computer actions.
    Every action in JARVIS must derive from this class.
    Arbitrary shell command execution is strictly forbidden.
    """

    def __init__(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any],
        risk_level: RiskLevel = RiskLevel.LOW,
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.risk_level = risk_level

    @property
    def requires_confirmation(self) -> bool:
        """High-risk actions require confirmation by default."""
        return self.risk_level == RiskLevel.HIGH

    @abstractmethod
    def execute(self, **kwargs) -> ActionResult:
        """
        Execute the tool action with given parameters.
        Must return an ActionResult.
        """
        pass

    def verify(self, **kwargs) -> bool:
        """
        Verify that the action succeeded.
        Default implementation returns True, sub-tools override for visual/DOM verification.
        """
        return True

    def to_schema(self) -> dict[str, Any]:
        """Return tool schema for LLM / introspection."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "risk_level": self.risk_level.value,
            "requires_confirmation": self.requires_confirmation,
        }

    def __repr__(self) -> str:
        return f"<Tool {self.name} [{self.risk_level.value}]>"
