"""
Universal JARVIS Agent
Unified end-to-end autonomous agent coordinating:
VOICE -> STT -> LLM -> INTENT -> ACTION PLAN -> TOOL REGISTRY -> PLATFORM ADAPTER -> COMPUTER/API -> OBSERVATION -> VERIFICATION -> RESULT -> TTS
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .actions.types import ActionPlan, ActionStep, ActionResult, RiskLevel
from .actions.planner import ActionPlanner
from .actions.registry import ActionRegistry, DEFAULT_REGISTRY
from .actions.conversation import ConversationManager, ConversationResponse, DialogState
from .platforms import (
    get_adapter,
    BasePlatformAdapter,
    WhatsAppAdapter,
    GmailAdapter,
    OutlookAdapter,
    TelegramAdapter,
    DiscordAdapter,
    SlackAdapter,
    SpotifyAdapter,
    VSCodeAdapter,
    FileExplorerAdapter,
    ChromeAdapter,
    EdgeAdapter,
    YouTubeAdapter,
    GitHubAdapter,
    WebsiteAdapter,
    DesktopAdapter,
)


@dataclass
class AgentExecutionResult:
    """End-to-end outcome of a universal agent turn."""
    command: str
    intent: str
    platform: str
    plan: Optional[ActionPlan] = None
    step_results: list[ActionResult] = field(default_factory=list)
    spoken_response: str = ""
    status_text: str = ""
    success: bool = True
    verified: bool = True
    requires_confirmation: bool = False
    is_cancelled: bool = False


class UniversalJarvisAgent:
    """
    Universal JARVIS Agent:
    - The LLM decides WHAT needs to happen (Semantic intent & slot extraction).
    - The Tools decide HOW it happens (Tool registration, parameter contracts, execution lifecycle).
    - The Platform Adapters decide HOW to interact with each specific platform (Win32 COM, UIA, URIs, CLI, Browser).
    """

    def __init__(
        self,
        conversation_manager: Optional[ConversationManager] = None,
        registry: Optional[ActionRegistry] = None,
        speak_fn: Optional[Callable[[str], None]] = None,
        listen_fn: Optional[Callable[[], Optional[str]]] = None,
    ):
        self.conversation = conversation_manager or ConversationManager()
        self.registry = registry or DEFAULT_REGISTRY
        self.planner = self.conversation.planner
        self.speak_fn = speak_fn
        self.listen_fn = listen_fn

    # ── Universal Pipeline Execution ──────────────────────────────────────────

    def execute_command(self, raw_command: str) -> AgentExecutionResult:
        """
        Executes a single voice/text command through the Universal JARVIS pipeline:
        VOICE -> STT -> LLM -> INTENT -> ACTION PLAN -> TOOL REGISTRY -> PLATFORM ADAPTER -> COMPUTER/API -> OBSERVATION -> VERIFICATION -> RESULT -> TTS
        """
        cmd_text = raw_command.strip()

        # Step 1: Cancellation Check
        if self.conversation.is_cancellation(cmd_text):
            self.conversation.reset()
            msg = "Action cancelled sir."
            if self.speak_fn:
                self.speak_fn(msg)
            return AgentExecutionResult(
                command=cmd_text,
                intent="cancel",
                platform="system",
                spoken_response=msg,
                status_text="Action Cancelled",
                success=True,
                verified=True,
                is_cancelled=True,
            )

        # Step 2: Conversation Turn & Intent Planning (WHAT needs to happen)
        resp = self.conversation.process_turn(cmd_text)

        # If turn asked a follow-up or requires user confirmation
        if resp.state != DialogState.IDLE or not resp.plan:
            if self.speak_fn:
                self.speak_fn(resp.spoken_text)
            return AgentExecutionResult(
                command=cmd_text,
                intent=resp.plan.intent if resp.plan else "dialogue",
                platform=resp.plan.platform if resp.plan else "system",
                plan=resp.plan,
                spoken_response=resp.spoken_text,
                status_text=resp.status_text,
                success=True,
                requires_confirmation=resp.state == DialogState.AWAITING_CONFIRMATION,
            )

        # Step 3: Action Plan Execution via Tool Registry & Platform Adapters (HOW it happens)
        plan = resp.plan
        step_results: list[ActionResult] = []
        for step in plan.steps:
            tool = self.registry.get(step.tool_name)
            if tool:
                res = tool.execute(**step.parameters)
                step_results.append(res)
            else:
                step_results.append(ActionResult(success=False, error=f"Tool '{step.tool_name}' not found in registry."))

        all_success = all(r.success for r in step_results)
        all_verified = all(r.verified for r in step_results)

        spoken = resp.spoken_text
        if not spoken:
            spoken = f"Done sir. Completed {plan.intent.replace('_', ' ')}."
        if self.speak_fn:
            self.speak_fn(spoken)

        return AgentExecutionResult(
            command=cmd_text,
            intent=plan.intent,
            platform=plan.platform or "system",
            plan=plan,
            step_results=step_results,
            spoken_response=spoken,
            status_text=resp.status_text,
            success=all_success,
            verified=all_verified,
        )

    def get_adapter(self, platform_name: str) -> Optional[BasePlatformAdapter]:
        """Provides direct access to legitimate platform adapters."""
        return get_adapter(platform_name)


_global_universal_agent: Optional[UniversalJarvisAgent] = None


def get_universal_agent() -> UniversalJarvisAgent:
    global _global_universal_agent
    if _global_universal_agent is None:
        _global_universal_agent = UniversalJarvisAgent()
    return _global_universal_agent
