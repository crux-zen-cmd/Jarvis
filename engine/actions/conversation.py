"""
Jarvis Universal Action Engine — Conversation State & Multi-Turn Manager
Handles incomplete commands, follow-ups, contact ambiguity, confirmation, and cancellation.
"""

from __future__ import annotations
import os
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional
from .types import ActionPlan, ActionStep, RiskLevel, ActionResult
from .planner import ActionPlanner
from .registry import DEFAULT_REGISTRY, ActionRegistry
from .safety import SafetyManager
from .logger import ActionLogger
from .config import DEFAULT_CONFIG, ActionConfig


class DialogState(str, Enum):
    IDLE = "IDLE"
    AWAITING_MESSAGE = "AWAITING_MESSAGE"
    AWAITING_RECIPIENT = "AWAITING_RECIPIENT"
    AWAITING_SUBJECT = "AWAITING_SUBJECT"
    AWAITING_AMBIGUITY = "AWAITING_AMBIGUITY"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"


@dataclass
class ConversationResponse:
    """Response returned to JARVIS main loop / voice output."""
    spoken_text: str
    status_text: str
    plan: Optional[ActionPlan] = None
    state: DialogState = DialogState.IDLE
    is_complete: bool = False
    cancelled: bool = False


class ConversationManager:
    """
    State machine that manages multi-turn dialogue, handles incomplete commands,
    resolves contact ambiguities, requests confirmation for high-risk actions,
    and supports immediate cancellation.
    """

    CANCELLATION_PHRASES = {
        "cancel", "stop", "don't do that", "abort", "don't send",
        "never mind", "cancel that", "exit", "quit", "stop that"
    }

    CONFIRMATION_POSITIVE = {
        "yes", "yeah", "yep", "sure", "send it", "confirm", "proceed",
        "go ahead", "do it", "yes please", "send", "okay", "ok"
    }

    CONFIRMATION_NEGATIVE = {
        "no", "nope", "don't", "don't send", "cancel", "stop", "no don't"
    }

    def __init__(self, config: ActionConfig = DEFAULT_CONFIG, registry: ActionRegistry = DEFAULT_REGISTRY):
        self.config = config
        self.registry = registry
        self.planner = ActionPlanner(config)
        self.safety = SafetyManager(config)

        self.state: DialogState = DialogState.IDLE
        self.pending_plan: Optional[ActionPlan] = None
        self.ambiguous_matches: list[str] = []
        self.last_recipient: Optional[str] = None
        self.default_browser: Optional[str] = None
        self.last_browser: Optional[str] = None
        self.last_search_query: Optional[str] = None

        # Restore the user's explicit browser preference across JARVIS restarts.
        try:
            from ..memory import memory
            preferred = str(memory.facts.get("default_browser", "")).strip().lower()
            if preferred in {"brave", "chrome", "edge", "firefox"}:
                self.default_browser = preferred
                self.last_browser = preferred
        except Exception:
            self.default_browser = None
            self.last_browser = None

    def reset(self):
        """Reset conversation state to IDLE."""
        self.state = DialogState.IDLE
        self.pending_plan = None
        self.ambiguous_matches = []

    def is_cancellation(self, text: str) -> bool:
        clean = text.lower().strip().rstrip(".?!")
        for prefix in ["jarvis, ", "jarvis ", "hey jarvis, ", "hey jarvis ", "please "]:
            if clean.startswith(prefix):
                clean = clean[len(prefix):].strip().rstrip(".?!")
                break
        return clean in self.CANCELLATION_PHRASES or any(clean.startswith(p) for p in ["cancel", "stop", "abort"])

    def process_turn(self, user_text: str) -> ConversationResponse:
        """Process a spoken turn and record end-to-end action-routing latency."""
        from ..perf import perf_monitor

        started = time.perf_counter()
        try:
            return self._process_turn_impl(user_text)
        finally:
            perf_monitor.record("routing_ms", (time.perf_counter() - started) * 1000.0)

    def _process_turn_impl(self, user_text: str) -> ConversationResponse:
        """
        Process a single spoken user turn against current conversation state.
        """
        raw = user_text.strip()
        clean = raw.lower().rstrip(".?!")

        # ── 1. CANCELLATION CHECK ─────────────────────────────────────────
        if self.is_cancellation(clean):
            self.reset()
            return ConversationResponse(
                spoken_text="Action cancelled sir.",
                status_text="Action Cancelled",
                cancelled=True,
                state=DialogState.IDLE,
            )

        # ── 2. STATE-SPECIFIC PROCESSING ──────────────────────────────────
        if self.state == DialogState.AWAITING_CONFIRMATION:
            return self._handle_confirmation_turn(clean)

        elif self.state == DialogState.AWAITING_AMBIGUITY:
            return self._handle_ambiguity_turn(clean, raw)

        elif self.state == DialogState.AWAITING_RECIPIENT:
            return self._handle_recipient_followup(raw)

        elif self.state == DialogState.AWAITING_MESSAGE:
            return self._handle_message_followup(raw)

        elif self.state == DialogState.AWAITING_SUBJECT:
            return self._handle_subject_followup(raw)

        # ── 3. IDLE / NEW COMMAND ─────────────────────────────────────────
        return self._handle_new_command(user_text)

    # ── Private State Handlers ─────────────────────────────────────────────

    def _handle_new_command(self, user_text: str) -> ConversationResponse:
        from ..activity import activity_tracker

        activity_tracker.emit("PLAN", f"Parsing intent for: {user_text}", "running")
        from ..perf import perf_monitor
        with perf_monitor.measure("planning_ms"):
            plan = self.planner.plan(
                user_text,
                context={
                    "last_recipient": self.last_recipient,
                    "last_browser": self.last_browser,
                    "last_search_query": self.last_search_query,
                },
            )
        ActionLogger.log_plan(plan)

        if plan.intent == "open_application" and plan.application:
            low_app = plan.application.lower()
            for b in ("chrome", "edge", "brave", "firefox"):
                if b in low_app:
                    self.last_browser = b
                    break
        elif plan.intent == "web_search":
            self.last_browser = plan.platform or self.last_browser or "chrome"
            self.last_search_query = plan.query

        # Resolve pronoun recipient from recent memory if planner still needs a contact
        if plan.intent == "send_message" and not plan.recipient:
            low = user_text.lower()
            if any(p in low for p in ("him", "her", "his name", "her name")) and self.last_recipient:
                plan.recipient = self.last_recipient

        if plan.intent == "unknown":
            activity_tracker.emit("PLAN", "No direct automation rule matched", "info")
            return ConversationResponse(
                spoken_text="I'm not sure how to automate that yet sir.",
                status_text="Unknown Command",
                plan=plan,
                state=DialogState.IDLE,
            )

        activity_tracker.step_done("PLAN", f"Plan: {plan.intent} ({plan.platform}, {len(plan.steps)} steps)")

        # Check for incomplete command (e.g., "message rahul" without message)
        if plan.intent == "send_message":
            if plan.recipient:
                self.last_recipient = plan.recipient
            # In live mode, immediately launch WhatsApp and pre-search any given contact
            # so the user sees WhatsApp open and search live while Jarvis asks for details.
            if (plan.platform or "").lower() == "whatsapp" and not self.config.dry_run:
                try:
                    from ..platforms import get_whatsapp_adapter
                    adapter = get_whatsapp_adapter()
                    activity_tracker.emit("WHATSAPP", "Opening WhatsApp Desktop...", "running")
                    adapter.open()
                    if plan.recipient:
                        activity_tracker.emit("WHATSAPP", f"Searching contact '{plan.recipient}'...", "running")
                        matches = adapter.search_contact(plan.recipient)
                        if len(matches) == 1:
                            adapter.open_chat(matches[0])
                            activity_tracker.step_done("WHATSAPP", f"Opened chat with {matches[0]}")
                        elif len(matches) > 1:
                            activity_tracker.emit("WHATSAPP", f"Found {len(matches)} matches for '{plan.recipient}'", "info")
                except Exception as exc:
                    activity_tracker.step_error("WHATSAPP", f"WhatsApp pre-search note: {exc}")

            if not plan.recipient:
                self.state = DialogState.AWAITING_RECIPIENT
                self.pending_plan = plan
                return ConversationResponse(
                    spoken_text="Who do you want to message sir?",
                    status_text="Awaiting Recipient...",
                    plan=plan,
                    state=self.state,
                )
            elif not plan.message:
                self.state = DialogState.AWAITING_MESSAGE
                self.pending_plan = plan
                return ConversationResponse(
                    spoken_text=f"What should I tell {plan.recipient}?",
                    status_text=f"Awaiting Message for {plan.recipient}...",
                    plan=plan,
                    state=self.state,
                )

            # Recipient & message are present! Check contact ambiguity
            return self._check_contact_and_proceed(plan)

        elif plan.intent == "send_email":
            if not plan.recipient:
                self.state = DialogState.AWAITING_RECIPIENT
                self.pending_plan = plan
                return ConversationResponse(
                    spoken_text="Who should I send the email to sir?",
                    status_text="Awaiting Recipient...",
                    plan=plan,
                    state=self.state,
                )
            elif not plan.body:
                self.state = DialogState.AWAITING_MESSAGE
                self.pending_plan = plan
                return ConversationResponse(
                    spoken_text=f"What should the email to {plan.recipient} say?",
                    status_text=f"Awaiting Email Body for {plan.recipient}...",
                    plan=plan,
                    state=self.state,
                )

            # Check email contact ambiguity if any
            from ..platforms import get_gmail_adapter
            adapter = get_gmail_adapter()
            custom_contacts = dict(getattr(self.config, "emails", {}))
            if hasattr(self.config, "contacts"):
                custom_contacts.update(self.config.contacts)
            ok, matches, msg = adapter.search_contact(plan.recipient, custom_contacts=custom_contacts)
            if not ok and len(matches) > 1:
                self.ambiguous_matches = matches
                self.state = DialogState.AWAITING_AMBIGUITY
                self.pending_plan = plan
                match_str = ", ".join(matches)
                return ConversationResponse(
                    spoken_text=f"I found multiple contacts for {plan.recipient}: {match_str}. Which one do you mean?",
                    status_text="Resolving Ambiguity...",
                    plan=plan,
                    state=self.state,
                )

            return self._format_email_confirmation(plan)

        elif plan.intent == "browser_automation" and plan.requires_confirmation:
            self.state = DialogState.AWAITING_CONFIRMATION
            self.pending_plan = plan
            category = plan.metadata.get("category", "sensitive action")
            warning = plan.metadata.get("warning") or f"Action involves {category}."
            return ConversationResponse(
                spoken_text=f"This browser action involves {category}. Should I proceed?",
                status_text=f"{warning}\n\nGoal: {plan.query}\n\nShould I proceed?",
                plan=plan,
                state=self.state,
            )

        # For low-risk / immediate plans (e.g. open_application, close_application, web_search, browser_automation, type_text, press_key, observe_screen)
        # Execute immediately
        executed_plan = self._execute_safe_steps(plan)

        # Check all steps for failures rather than only step[0]
        failed_steps = [s for s in executed_plan.steps if s.result and not s.result.success]
        first_step = executed_plan.steps[0] if executed_plan.steps else None
        last_step = executed_plan.steps[-1] if executed_plan.steps else None
        if failed_steps:
            err = failed_steps[0].result.error or f"Sorry sir, couldn't complete {failed_steps[0].description.lower()}."
            summary = err
            status_text = f"Failed: {plan.intent}"
            is_ok = False
        else:
            desc = (last_step.result.output if last_step and last_step.result and last_step.result.output else None) or (
                first_step.description if first_step else "task completed"
            )
            summary = f"Done sir. {desc}."
            status_text = f"Completed: {plan.intent}"
            is_ok = True

        activity_tracker.finish_task(summary, success=is_ok)
        return ConversationResponse(
            spoken_text=summary,
            status_text=status_text,
            plan=executed_plan,
            state=DialogState.IDLE,
            is_complete=is_ok,
        )

    def _format_email_confirmation(self, plan: ActionPlan) -> ConversationResponse:
        """Constructs confirmation response matching JARVIS email format."""
        self.state = DialogState.AWAITING_CONFIRMATION
        self.pending_plan = plan

        confirmation_lines = [f"I've prepared an email to {plan.recipient}."]
        if plan.subject:
            confirmation_lines.append(f"Subject: {plan.subject}")
        if plan.attachments:
            att_names = ", ".join(os.path.basename(a) for a in plan.attachments)
            confirmation_lines.append(f"Attachment: {att_names}")
        if plan.body:
            confirmation_lines.append(f"Body:\n{plan.body}")
        confirmation_lines.append("Should I send it?")

        full_dialog = "\n\n".join(confirmation_lines)

        spoken = f"I've prepared an email to {plan.recipient}. Subject: {plan.subject}. Should I send it?"
        if plan.attachments:
            att_summary = ", ".join(os.path.basename(a) for a in plan.attachments)
            spoken = f"I've prepared an email to {plan.recipient} with {att_summary}. Subject: {plan.subject}. Should I send it?"

        return ConversationResponse(
            spoken_text=spoken,
            status_text=full_dialog,
            plan=plan,
            state=self.state,
        )

    def _reparse_compound_message_followup(self, raw_text: str) -> Optional[ConversationResponse]:
        """Re-parse a complete send-message command spoken during a follow-up."""
        candidate = self.planner.plan(
            raw_text,
            context={
                "last_recipient": self.last_recipient,
                "last_browser": self.last_browser,
                "last_search_query": self.last_search_query,
            },
        )
        if candidate.intent == "send_message" and candidate.recipient and candidate.message:
            self.pending_plan = candidate
            self.last_recipient = candidate.recipient
            return self._check_contact_and_proceed(candidate)

        normalized = " ".join(raw_text.lower().strip().rstrip(".?!").split())
        full_command_prefixes = (
            "send message to ",
            "send a message to ",
            "send whatsapp message to ",
            "send a whatsapp message to ",
        )
        if normalized.startswith(full_command_prefixes):
            return ConversationResponse(
                spoken_text=(
                    "I heard a complete message request, but couldn't separate the contact "
                    "from the message. Please say: send message to the contact saying the message."
                ),
                status_text="Awaiting Message Details...",
                plan=self.pending_plan,
                state=self.state,
            )
        return None

    def _handle_recipient_followup(self, recipient_text: str) -> ConversationResponse:
        """User answered 'Who do you want to message sir?'."""
        reparsed = self._reparse_compound_message_followup(recipient_text)
        if reparsed is not None:
            return reparsed

        if not self.pending_plan:
            self.reset()
            return self._handle_new_command(recipient_text)

        from .planner import _collapse_spelled_letters
        plan = self.pending_plan
        clean_name = _collapse_spelled_letters(recipient_text.strip().rstrip(".?!,"))
        for prefix in ("to ", "contact ", "message ", "tell ", "text ", "whatsapp ", "search ", "it is ", "it's "):
            if clean_name.lower().startswith(prefix):
                clean_name = clean_name[len(prefix):].strip()

        if not clean_name:
            return ConversationResponse(
                spoken_text="Please tell me the contact name you want to message sir.",
                status_text="Awaiting Recipient...",
                plan=plan,
                state=DialogState.AWAITING_RECIPIENT,
            )

        plan.recipient = clean_name.title()
        self.last_recipient = plan.recipient
        for step in plan.steps:
            if "name" in step.parameters and step.parameters["name"] == "unknown":
                step.parameters["name"] = plan.recipient
            if "recipient" in step.parameters and step.parameters["recipient"] == "unknown":
                step.parameters["recipient"] = plan.recipient

        if (plan.platform or "").lower() == "whatsapp" and not self.config.dry_run:
            try:
                from ..platforms import get_whatsapp_adapter
                adapter = get_whatsapp_adapter()
                adapter.open()
                matches = adapter.search_contact(plan.recipient)
                if len(matches) == 1:
                    adapter.open_chat(matches[0])
            except Exception:
                pass

        if plan.message:
            return self._check_contact_and_proceed(plan)

        self.state = DialogState.AWAITING_MESSAGE
        return ConversationResponse(
            spoken_text=f"What should I tell {plan.recipient}?",
            status_text=f"Awaiting Message for {plan.recipient}...",
            plan=plan,
            state=self.state,
        )

    def _handle_message_followup(self, message_text: str) -> ConversationResponse:
        """User answered 'What should I tell Rahul?' or email body prompt."""
        reparsed = self._reparse_compound_message_followup(message_text)
        if reparsed is not None:
            return reparsed

        if not self.pending_plan:
            self.reset()
            return self._handle_new_command(message_text)

        plan = self.pending_plan
        clean_msg = message_text.strip()
        if plan.metadata.get("chat_mode") and clean_msg.lower().rstrip(".?!") in {
            "done", "that's all", "thats all", "nothing", "nothing else", "bye", "exit", "finish", "finished", "no more",
        }:
            self.reset()
            return ConversationResponse(
                spoken_text="Okay sir, finished the WhatsApp chat.",
                status_text="Chat Finished",
                plan=plan,
                state=DialogState.IDLE,
                is_complete=True,
            )

        plan.message = clean_msg
        plan.message = clean_msg
        plan.body = clean_msg

        if plan.intent == "send_email":
            from ..platforms.gmail import generate_email_subject
            if not plan.subject or plan.subject in ["Update", "Important Update", "HR Inquiry"]:
                plan.subject = generate_email_subject(body=clean_msg, command=plan.raw_command)
            for step in plan.steps:
                if step.tool_name == "send_email":
                    step.parameters["body"] = clean_msg
                    step.parameters["subject"] = plan.subject
                    step.description = f"Send email to {plan.recipient} with subject '{plan.subject}'"
            return self._format_email_confirmation(plan)

        # Update plan steps to add prepare_message & send_message
        platform = plan.platform or "whatsapp"
        recipient = plan.recipient or "someone"

        plan.steps.append(
            ActionStep(
                tool_name="prepare_message",
                parameters={"platform": platform, "message": clean_msg},
                description=f"Type message: '{clean_msg}'",
                risk_level=RiskLevel.MEDIUM,
            )
        )
        plan.steps.append(
            ActionStep(
                tool_name="send_message",
                parameters={"platform": platform, "recipient": recipient, "message": clean_msg},
                description=f"Dispatch message to {recipient}",
                risk_level=RiskLevel.HIGH,
            )
        )
        plan.steps.append(
            ActionStep(
                tool_name="verify_action",
                parameters={"expected_outcome": "message_delivered"},
                description="Verify message appeared in chat history",
                risk_level=RiskLevel.LOW,
            )
        )

        return self._check_contact_and_proceed(plan)

    def _handle_subject_followup(self, subject_text: str) -> ConversationResponse:
        """User answered subject prompt for email."""
        if not self.pending_plan:
            self.reset()
            return self._handle_new_command(subject_text)

        self.pending_plan.subject = subject_text.strip()
        self.state = DialogState.AWAITING_CONFIRMATION
        return ConversationResponse(
            spoken_text=f"Email prepared for {self.pending_plan.recipient}. Should I send it?",
            status_text="Awaiting Confirmation...",
            plan=self.pending_plan,
            state=self.state,
        )

    def _check_contact_and_proceed(self, plan: ActionPlan) -> ConversationResponse:
        """Check if contact name is ambiguous before asking confirmation."""
        recipient = plan.recipient or ""
        find_tool = self.registry.get("find_contact")
        if find_tool:
            result = find_tool.execute(name=recipient, platform=plan.platform or "whatsapp", contacts=self.config.contacts)
            if result.metadata.get("logged_out"):
                self.reset()
                return ConversationResponse(
                    spoken_text=result.error or "WhatsApp requires login. Please log in and tell me when you're ready.",
                    status_text="WhatsApp Logged Out",
                    plan=plan,
                    state=DialogState.IDLE,
                )
            elif result.metadata.get("not_found"):
                self.reset()
                return ConversationResponse(
                    spoken_text=f"I couldn't find {recipient} on WhatsApp.",
                    status_text="Contact Not Found",
                    plan=plan,
                    state=DialogState.IDLE,
                )
            elif result.metadata.get("ambiguous", False):
                matches = result.metadata.get("matches", [])
                self.ambiguous_matches = matches
                self.state = DialogState.AWAITING_AMBIGUITY
                self.pending_plan = plan
                match_str = ", ".join(matches)
                return ConversationResponse(
                    spoken_text=f"I found multiple contacts named {recipient}: {match_str}. Which one do you mean?",
                    status_text="Resolving Ambiguity...",
                    plan=plan,
                    state=self.state,
                )
            elif result.metadata.get("resolved_contact"):
                plan.recipient = result.metadata.get("resolved_contact")

        # No ambiguity — proceed to confirmation
        self.state = DialogState.AWAITING_CONFIRMATION
        self.pending_plan = plan
        return ConversationResponse(
            spoken_text=f"I found {plan.recipient}. I'll send: '{plan.message}'. Should I send it?",
            status_text="Awaiting Confirmation...",
            plan=plan,
            state=self.state,
        )

    def _handle_ambiguity_turn(self, clean: str, raw: str) -> ConversationResponse:
        """User specified which ambiguous contact they meant."""
        if not self.pending_plan or not self.ambiguous_matches:
            self.reset()
            return self._handle_new_command(raw)

        # Match user's input with one of the candidates
        selected = None
        for cand in self.ambiguous_matches:
            cand_parts = cand.lower().split()
            if clean in cand.lower() or any(p in clean for p in cand_parts):
                selected = cand
                break

        if not selected:
            # If not matched directly, ask again
            match_str = ", ".join(self.ambiguous_matches)
            return ConversationResponse(
                spoken_text=f"Please specify which one: {match_str}?",
                status_text="Resolving Ambiguity...",
                plan=self.pending_plan,
                state=self.state,
            )

        # Resolved!
        self.pending_plan.recipient = selected
        self.ambiguous_matches = []

        if self.pending_plan.intent == "send_email":
            return self._format_email_confirmation(self.pending_plan)

        self.state = DialogState.AWAITING_CONFIRMATION
        return ConversationResponse(
            spoken_text=f"I found {selected}. I'll send: '{self.pending_plan.message}'. Should I send it?",
            status_text="Awaiting Confirmation...",
            plan=self.pending_plan,
            state=self.state,
        )

    def _handle_confirmation_turn(self, clean: str) -> ConversationResponse:
        """User confirmed (Yes/No) the high risk action."""
        if not self.pending_plan:
            self.reset()
            return ConversationResponse(
                spoken_text="No action pending sir.",
                status_text="Idle",
                state=DialogState.IDLE,
            )

        plan = self.pending_plan
        # High-risk actions require a standalone affirmative, not a long sentence
        # that merely contains words such as "okay" or "send it".
        normalized_confirmation = re.sub(r"[^a-z0-9']+", " ", clean.lower())
        normalized_confirmation = " ".join(normalized_confirmation.split())

        if normalized_confirmation in self.CONFIRMATION_POSITIVE:
            recipient = plan.recipient or "someone"
            platform = plan.platform or "whatsapp"
            dry_run = getattr(self.config, "dry_run", False)

            if plan.intent == "browser_automation":
                browser_tool = self.registry.get("browser_agent")
                goal = plan.query or plan.raw_command
                result = browser_tool.execute(goal=goal) if browser_tool else ActionResult(success=False, error="Browser tool not found")
                self.reset()
                return ConversationResponse(
                    spoken_text=result.output or "Browser action completed.",
                    status_text=f"Completed: {plan.intent}",
                    plan=plan,
                    state=DialogState.IDLE,
                    is_complete=result.success,
                )

            if plan.intent == "send_email":
                send_tool = self.registry.get("send_email")
                result = (
                    send_tool.execute(
                        recipient=recipient,
                        subject=plan.subject or "Update",
                        body=plan.body or "",
                        provider=platform,
                        attachments=plan.attachments,
                        dry_run=dry_run,
                    )
                    if send_tool
                    else ActionResult(success=False, error="Send email tool not found")
                )
                self.reset()
                if result.success:
                    return ConversationResponse(
                        spoken_text=f"Done. The email was sent to {recipient}.",
                        status_text=f"Completed: {plan.intent}",
                        plan=plan,
                        state=DialogState.IDLE,
                        is_complete=True,
                    )
                else:
                    err_msg = result.error or f"I couldn't confirm that the email was sent to {recipient}."
                    return ConversationResponse(
                        spoken_text=err_msg,
                        status_text="Send Failed",
                        plan=plan,
                        state=DialogState.IDLE,
                        is_complete=False,
                    )

            msg = plan.message or plan.body or ""
            send_tool = self.registry.get("send_message")
            result = (
                send_tool.execute(platform=platform, recipient=recipient, message=msg, dry_run=dry_run)
                if send_tool
                else ActionResult(success=False, error="Send tool not found")
            )

            is_chat_mode = bool(plan.metadata.get("chat_mode"))
            if result.success and is_chat_mode and platform.lower() == "whatsapp":
                plan.recipient = recipient
                plan.message = None
                self.pending_plan = plan
                self.ambiguous_matches = []
                self.state = DialogState.AWAITING_MESSAGE
                return ConversationResponse(
                    spoken_text=f"Sent to {recipient}. What else would you like to say, or say done?",
                    status_text=f"Chatting with {recipient}...",
                    plan=plan,
                    state=self.state,
                    is_complete=True,
                )

            self.reset()
            if result.success:
                return ConversationResponse(
                    spoken_text=f"Done. I sent the message to {recipient}.",
                    status_text=f"Completed: {plan.intent}",
                    plan=plan,
                    state=DialogState.IDLE,
                    is_complete=True,
                )
            else:
                err_msg = result.error or "I couldn't confirm that the WhatsApp message was sent."
                return ConversationResponse(
                    spoken_text=err_msg,
                    status_text="Send Failed",
                    plan=plan,
                    state=DialogState.IDLE,
                    is_complete=False,
                )

        elif normalized_confirmation in self.CONFIRMATION_NEGATIVE:
            self.reset()
            return ConversationResponse(
                spoken_text="Cancelled. I won't send it sir.",
                status_text="Action Cancelled",
                plan=plan,
                state=DialogState.IDLE,
                cancelled=True,
            )

        # Neither yes nor no
        return ConversationResponse(
            spoken_text="For safety, reply only 'Yes' to confirm or 'Cancel' to abort.",
            status_text="Awaiting Confirmation...",
            plan=plan,
            state=self.state,
        )

    def _execute_safe_steps(self, plan: ActionPlan) -> ActionPlan:
        """
        Executes steps in the plan according to safety constraints.
        """
        from ..activity import activity_tracker
        from ..perf import perf_monitor

        execution_started = time.perf_counter()
        total = len(plan.steps)
        for idx, step in enumerate(plan.steps, 1):
            tool = self.registry.get(step.tool_name)
            if not tool:
                step.status = "failed"
                step.result = ActionResult(success=False, error=f"Tool {step.tool_name} not found")
                activity_tracker.step_error("TOOL", f"Missing tool: {step.tool_name}")
                continue

            activity_tracker.emit("STEP", f"[{idx}/{total}] {step.description}...", "running")
            try:
                kwargs = dict(step.parameters)
                if tool.risk_level == RiskLevel.HIGH:
                    kwargs["dry_run"] = getattr(self.config, "dry_run", False)

                tool_started = time.perf_counter()
                try:
                    result = tool.execute(**kwargs)
                finally:
                    tool_elapsed_ms = (time.perf_counter() - tool_started) * 1000.0
                    perf_monitor.record("tool_execution_ms", tool_elapsed_ms)
                    if step.tool_name == "open_application":
                        perf_monitor.record("app_launch_ms", tool_elapsed_ms)
                step.result = result
                step.status = "completed" if result.success else "failed"

                if result.success:
                    activity_tracker.step_done("STEP", f"[{idx}/{total}] {step.description}")
                else:
                    activity_tracker.step_error("STEP", f"[{idx}/{total}] {result.error or step.description}")

                ActionLogger.log_step(
                    intent=plan.intent,
                    platform=plan.platform,
                    action=step.tool_name,
                    parameters=step.parameters,
                    result=result,
                )
            except Exception as e:
                step.status = "failed"
                step.result = ActionResult(success=False, error=str(e))
                activity_tracker.step_error("STEP", f"[{idx}/{total}] Exception: {e}")

        perf_monitor.record("action_execution_ms", (time.perf_counter() - execution_started) * 1000.0)
        return plan
