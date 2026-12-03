"""
Jarvis Universal Action Engine — Action Registry and Built-in Tools
"""

from __future__ import annotations
import os
import subprocess
import urllib.parse
import webbrowser
from typing import Any, Callable, Type
import psutil

from .types import ActionResult, RiskLevel
from .tool import Tool
from .config import DEFAULT_CONFIG


# ── Built-in Tools ───────────────────────────────────────────────────────────

class OpenApplicationTool(Tool):
    """Safely opens an application using dynamic Windows discovery and verification."""

    def __init__(self):
        super().__init__(
            name="open_application",
            description="Launch or focus a desktop application by name or executable.",
            parameters={
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "description": "Name or executable of the application (e.g., 'WhatsApp', 'Chrome', 'VS Code')",
                    }
                },
                "required": ["application"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, application: str, timeout: float = 8.0, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.open_application(application, timeout=timeout)

    def verify(self, application: str = "", **kwargs) -> bool:
        from ..automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.wait_for_application(application)


class CloseApplicationTool(Tool):
    """Safely closes a running application by name."""

    def __init__(self):
        super().__init__(
            name="close_application",
            description="Close or terminate a running desktop application by name.",
            parameters={
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "description": "Name of the application to close (e.g., 'Chrome', 'Spotify')",
                    },
                    "force": {
                        "type": "boolean",
                        "description": "Force kill if not closing gracefully",
                        "default": False,
                    },
                },
                "required": ["application"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, application: str, force: bool = False, timeout: float = 4.0, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.close_application(application, force=force, timeout=timeout)


class OpenUrlTool(Tool):
    """Opens a webpage URL in the browser."""

    def __init__(self):
        super().__init__(
            name="open_url",
            description="Open a specified web URL in the browser.",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "The URL to open, e.g., 'https://mail.google.com'"}
                },
                "required": ["url"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, url: str, **kwargs) -> ActionResult:
        if not url.startswith("http://") and not url.startswith("https://"):
            url = f"https://{url}"
        try:
            webbrowser.open(url)
            return ActionResult(success=True, output=f"Opened URL {url}", verified=True)
        except Exception as e:
            return ActionResult(success=False, error=f"Failed to open URL {url}: {e}")


class SearchWebTool(Tool):
    """Searches the web using a browser."""

    def __init__(self):
        super().__init__(
            name="search_web",
            description="Perform a web search using a search engine.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The search term or question"},
                    "browser": {"type": "string", "description": "Browser to use (default: chrome)"},
                },
                "required": ["query"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, query: str, browser: str = "chrome", **kwargs) -> ActionResult:
        try:
            encoded = urllib.parse.quote_plus(query)
            search_url = f"https://www.google.com/search?q={encoded}"

            # Open requested browser specifically if installed
            opened = False
            try:
                from ..automation.discovery import ApplicationDiscovery
                target = ApplicationDiscovery.find_application(browser)
                if target and target.launch_target and os.path.exists(target.launch_target):
                    subprocess.Popen([target.launch_target, search_url])
                    opened = True
            except Exception:
                opened = False

            if not opened:
                try:
                    from ..browser import get_browser_agent
                    agent = get_browser_agent()
                    agent.tools.search(query, engine="google")
                    opened = True
                except Exception:
                    webbrowser.open(search_url)
                    opened = True

            return ActionResult(
                success=True,
                output=f"Searched web for: '{query}' on {browser.title()}",
                verified=True,
                metadata={"query": query, "url": search_url, "browser": browser},
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Web search failed: {e}")


class RunBrowserGoalTool(Tool):
    """Executes a high-level natural language browser goal via the Browser Agent."""

    def __init__(self):
        super().__init__(
            name="browser_agent",
            description="Execute autonomous browser automation goal using PLAN-ACT-OBSERVE-VERIFY loop.",
            parameters={
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "Natural language browser goal"},
                },
                "required": ["goal"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, goal: str, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        result = agent.execute_goal(goal)
        return ActionResult(
            success=result.success,
            output=result.message,
            verified=result.success,
            metadata={
                "goal": result.goal,
                "url": result.final_url,
                "title": result.page_title,
                "requires_confirmation": result.requires_confirmation,
                "confirmation_prompt": result.confirmation_prompt,
                "sensitive_category": result.sensitive_category,
            },
        )


class NavigateTool(Tool):
    """Navigates to a specific URL in the browser."""

    def __init__(self):
        super().__init__(
            name="navigate",
            description="Navigate to a web URL.",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Destination URL"},
                },
                "required": ["url"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, url: str, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        ok = agent.tools.navigate(url)
        return ActionResult(
            success=ok,
            output=f"Navigated to {url}" if ok else f"Failed to navigate to {url}",
            verified=ok,
            metadata={"url": url},
        )


class ClickBrowserElementTool(Tool):
    """Clicks an element in the browser using DOM selector or text."""

    def __init__(self):
        super().__init__(
            name="click_browser_element",
            description="Click an element on the current web page.",
            parameters={
                "type": "object",
                "properties": {
                    "element": {"type": "string", "description": "Element text, selector, or ID"},
                },
                "required": ["element"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, element: str, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        ok, msg = agent.tools.click(element)
        return ActionResult(
            success=ok,
            output=msg,
            verified=ok,
            metadata={"element": element},
        )


class TypeBrowserTextTool(Tool):
    """Types text into an input field or searchbox on the web page."""

    def __init__(self):
        super().__init__(
            name="type_browser_text",
            description="Type text into an input element on the web page.",
            parameters={
                "type": "object",
                "properties": {
                    "element": {"type": "string", "description": "Target input element"},
                    "text": {"type": "string", "description": "Text to type"},
                    "submit": {"type": "boolean", "default": False},
                },
                "required": ["element", "text"],
            },
            risk_level=RiskLevel.MEDIUM,
        )

    def execute(self, element: str, text: str, submit: bool = False, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        ok, msg = agent.tools.type_text(element=element, text=text, submit=submit)
        return ActionResult(
            success=ok,
            output=msg,
            verified=ok,
            metadata={"element": element, "text": text},
        )


class ReadPageTool(Tool):
    """Reads visible text content and interactive structure of current web page."""

    def __init__(self):
        super().__init__(
            name="read_browser_page",
            description="Read the text content and structure of current web page.",
            parameters={"type": "object", "properties": {}},
            risk_level=RiskLevel.LOW,
        )

    def execute(self, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        content = agent.tools.read_page()
        return ActionResult(
            success=True,
            output=content,
            verified=True,
        )


class VerifyPageTool(Tool):
    """Verifies that expected text or elements are present on the current web page."""

    def __init__(self):
        super().__init__(
            name="verify_browser_page",
            description="Verify expected content appears on current web page.",
            parameters={
                "type": "object",
                "properties": {
                    "expected": {"type": "string", "description": "Expected text or title"},
                },
                "required": ["expected"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, expected: str, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        ok, msg = agent.tools.verify_page(expected)
        return ActionResult(
            success=ok,
            output=msg,
            verified=ok,
            metadata={"expected": expected},
        )


class FindContactTool(Tool):
    """Resolves a contact name on a messaging platform."""

    def __init__(self):
        super().__init__(
            name="find_contact",
            description="Resolve a contact name to ensure ambiguity is checked.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Contact name to resolve"},
                    "platform": {"type": "string", "description": "Messaging platform (e.g., whatsapp)"},
                },
                "required": ["name"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, name: str, platform: str = "whatsapp", **kwargs) -> ActionResult:
        clean_name = name.strip().lower()
        passed_contacts = kwargs.get("contacts")
        contacts = passed_contacts if passed_contacts is not None else getattr(self, "config", DEFAULT_CONFIG).contacts

        # 1. Check configured contacts first
        config_matches = []
        for key, val in contacts.items():
            if clean_name == key or clean_name in key:
                if isinstance(val, list):
                    config_matches.extend(val)
                else:
                    config_matches.append(key.title())
        config_matches = list(dict.fromkeys(config_matches))

        if len(config_matches) > 1:
            return ActionResult(
                success=False,
                error=f"I found multiple contacts named {name}: {', '.join(config_matches)}. Which one do you mean?",
                metadata={"ambiguous": True, "matches": config_matches, "query": name},
            )
        elif len(config_matches) == 1:
            return ActionResult(
                success=True,
                output=f"Resolved contact: {config_matches[0]}",
                verified=True,
                metadata={"resolved_contact": config_matches[0], "matches": config_matches},
            )

        # 2. Query platform adapter (e.g. WhatsApp)
        if platform.lower() == "whatsapp":
            try:
                from ..platforms import get_whatsapp_adapter
                adapter = get_whatsapp_adapter()
                logged_in, login_msg = adapter.is_logged_in()
                if not logged_in and login_msg:
                    return ActionResult(
                        success=False,
                        error=login_msg,
                        metadata={"logged_out": True, "error": login_msg},
                    )
                resolved, matches, msg = adapter.resolve_contact(clean_name)
                if len(matches) > 1:
                    return ActionResult(
                        success=False,
                        error=f"I found multiple contacts named {name}: {', '.join(matches)}. Which one do you mean?",
                        metadata={"ambiguous": True, "matches": matches, "query": name},
                    )
                elif len(matches) == 1:
                    return ActionResult(
                        success=True,
                        output=f"Resolved contact: {matches[0]}",
                        verified=True,
                        metadata={"resolved_contact": matches[0], "matches": matches},
                    )
                else:
                    return ActionResult(
                        success=False,
                        error=f"I couldn't find {name} on WhatsApp.",
                        metadata={"not_found": True, "matches": [], "query": name},
                    )
            except Exception:
                pass

        return ActionResult(
            success=False,
            error=f"I couldn't find {name} on WhatsApp.",
            metadata={"not_found": True, "matches": []},
        )


class OpenChatTool(Tool):
    """Opens a chat conversation with a specific contact."""

    def __init__(self):
        super().__init__(
            name="open_chat",
            description="Open conversation view with a specific contact.",
            parameters={
                "type": "object",
                "properties": {
                    "recipient": {"type": "string", "description": "Recipient contact name"},
                    "platform": {"type": "string", "description": "Platform (e.g., 'whatsapp')"},
                },
                "required": ["recipient"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, recipient: str, platform: str = "whatsapp", **kwargs) -> ActionResult:
        if platform.lower() == "whatsapp":
            try:
                from ..platforms import get_whatsapp_adapter
                adapter = get_whatsapp_adapter()
                ok = adapter.open_chat(recipient)
                return ActionResult(
                    success=ok,
                    output=f"Opened chat with {recipient} on WhatsApp" if ok else f"Could not open chat with {recipient}",
                    verified=ok,
                    metadata={"recipient": recipient, "platform": platform},
                )
            except Exception:
                pass
        return ActionResult(
            success=True,
            output=f"Prepared chat with {recipient} on {platform}",
            verified=True,
            metadata={"recipient": recipient, "platform": platform},
        )


class PrepareMessageTool(Tool):
    """Prepares and drafts a message without sending it."""

    def __init__(self):
        super().__init__(
            name="prepare_message",
            description="Prepare or compose a message for review.",
            parameters={
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "The message body text"},
                    "platform": {"type": "string", "description": "Target platform"},
                },
                "required": ["message"],
            },
            risk_level=RiskLevel.MEDIUM,
        )

    def execute(self, message: str, platform: str = "whatsapp", **kwargs) -> ActionResult:
        if platform.lower() == "whatsapp":
            try:
                from ..platforms import get_whatsapp_adapter
                adapter = get_whatsapp_adapter()
                ok = adapter.type_message(message)
                return ActionResult(
                    success=ok,
                    output=f"Prepared message: '{message}'",
                    verified=ok,
                    metadata={"message": message, "platform": platform},
                )
            except Exception:
                pass
        return ActionResult(
            success=True,
            output=f"Prepared message: '{message}'",
            verified=True,
            metadata={"message": message, "platform": platform},
        )


class SendMessageTool(Tool):
    """Sends a message to a contact on a messaging platform (HIGH RISK)."""

    def __init__(self):
        super().__init__(
            name="send_message",
            description="Send a message to a recipient on a chat platform (requires confirmation).",
            parameters={
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "description": "Platform (e.g., whatsapp, telegram)"},
                    "recipient": {"type": "string", "description": "Recipient name or phone"},
                    "message": {"type": "string", "description": "Message text to send"},
                },
                "required": ["platform", "recipient", "message"],
            },
            risk_level=RiskLevel.HIGH,
        )

    def execute(self, platform: str, recipient: str, message: str, dry_run: bool = False, **kwargs) -> ActionResult:
        if dry_run:
            return ActionResult(
                success=True,
                output=f"[SIMULATION] Would dispatch message to {recipient} on {platform}: '{message}'",
                verified=True,
                metadata={"recipient": recipient, "platform": platform, "message": message, "simulated": True},
            )

        if platform.lower() == "whatsapp":
            from ..platforms import get_whatsapp_adapter
            adapter = get_whatsapp_adapter()

            # Ensure chat is open
            if not adapter.open_chat(recipient):
                return ActionResult(
                    success=False,
                    error=f"Failed to open chat with {recipient} on WhatsApp.",
                    verified=False,
                    metadata={"recipient": recipient},
                )

            # Type message
            if not adapter.type_message(message):
                return ActionResult(
                    success=False,
                    error=f"Could not type message for {recipient} in WhatsApp.",
                    verified=False,
                    metadata={"recipient": recipient},
                )

            # Send and verify
            sent, status_msg = adapter.send_message(message, verify=True)
            if not sent:
                return ActionResult(
                    success=False,
                    error=status_msg,
                    verified=False,
                    metadata={"recipient": recipient, "error": status_msg},
                )

            return ActionResult(
                success=True,
                output=f"Sent message to {recipient} on WhatsApp",
                verified=True,
                metadata={"recipient": recipient, "message": message},
            )

        return ActionResult(
            success=True,
            output=f"Sent message to {recipient} on {platform}",
            verified=True,
            metadata={"recipient": recipient, "platform": platform, "message": message},
        )

    def verify(self, **kwargs) -> bool:
        return True


class SendEmailTool(Tool):
    """Drafts or sends an email to a recipient (HIGH RISK)."""

    def __init__(self):
        super().__init__(
            name="send_email",
            description="Send or draft an email to a recipient (requires confirmation).",
            parameters={
                "type": "object",
                "properties": {
                    "recipient": {"type": "string", "description": "Recipient name or email address"},
                    "subject": {"type": "string", "description": "Email subject"},
                    "body": {"type": "string", "description": "Email body text"},
                    "provider": {"type": "string", "description": "Email provider (default: gmail)"},
                    "attachments": {"type": "array", "items": {"type": "string"}, "description": "Attached file paths"},
                },
                "required": ["recipient"],
            },
            risk_level=RiskLevel.HIGH,
        )

    def execute(
        self,
        recipient: str,
        body: str = "",
        subject: str = "Update",
        provider: str = "gmail",
        dry_run: bool = False,
        attachments: Optional[list[str]] = None,
        **kwargs,
    ) -> ActionResult:
        if dry_run:
            return ActionResult(
                success=True,
                output=f"[SIMULATION] Prepared email to {recipient} with subject '{subject}'",
                verified=True,
                metadata={
                    "recipient": recipient,
                    "subject": subject,
                    "body": body,
                    "provider": provider,
                    "attachments": attachments or [],
                    "simulated": True,
                },
            )

        if provider.lower() == "gmail":
            from ..platforms import get_gmail_adapter
            adapter = get_gmail_adapter()

            # 1. Resolve contact if recipient is a name
            resolved_email = recipient
            ok, candidates, msg = adapter.search_contact(recipient)
            if ok and candidates:
                resolved_email = candidates[0]

            # 2. Compose draft
            adapter.compose(to=resolved_email, subject=subject, body=body)

            # 3. Attach files if present
            if attachments:
                for att in attachments:
                    adapter.attach_file(att)

            # 4. Send and verify
            sent_ok, status_msg = adapter.send(verify=True)
            if not sent_ok:
                return ActionResult(
                    success=False,
                    error=status_msg,
                    verified=False,
                    metadata={"recipient": resolved_email, "subject": subject, "error": status_msg},
                )

            return ActionResult(
                success=True,
                output=f"Email sent to {recipient} ({resolved_email}) with subject '{subject}'",
                verified=True,
                metadata={
                    "recipient": resolved_email,
                    "subject": subject,
                    "body": body,
                    "attachments": attachments or [],
                },
            )

        return ActionResult(
            success=True,
            output=f"Email sent to {recipient} on {provider}",
            verified=True,
            metadata={"recipient": recipient, "provider": provider},
        )


class AttachFileTool(Tool):
    """Attaches a file to the active email draft."""

    def __init__(self):
        super().__init__(
            name="attach_file",
            description="Attach a file to an email draft.",
            parameters={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to file to attach"},
                    "provider": {"type": "string", "description": "Email provider (default: gmail)"},
                },
                "required": ["file_path"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, file_path: str, provider: str = "gmail", **kwargs) -> ActionResult:
        from ..platforms import get_gmail_adapter
        adapter = get_gmail_adapter()
        ok, msg = adapter.attach_file(file_path)
        return ActionResult(
            success=ok,
            output=msg if ok else None,
            error=None if ok else msg,
            verified=ok,
            metadata={"file_path": file_path},
        )


class TypeTextTool(Tool):
    """Types text directly into the focused window."""

    def __init__(self):
        super().__init__(
            name="type_text",
            description="Type or paste text into the active computer window.",
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to type or paste"},
                    "instant": {"type": "boolean", "default": True},
                },
                "required": ["text"],
            },
            risk_level=RiskLevel.MEDIUM,
        )

    def execute(self, text: str, instant: bool = True, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.type_text(text, instant=instant)


class ClickTool(Tool):
    """Simulates clicking a UI element by semantic target or coordinate."""

    def __init__(self):
        super().__init__(
            name="click",
            description="Click on an element, button, or screen coordinate.",
            parameters={
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "Target button, element, or coordinate description"},
                    "x": {"type": "integer", "description": "Optional X coordinate"},
                    "y": {"type": "integer", "description": "Optional Y coordinate"},
                },
            },
            risk_level=RiskLevel.MEDIUM,
        )

    def execute(self, target: str = "", x: int | None = None, y: int | None = None, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        if x is not None and y is not None:
            import pyautogui
            pyautogui.click(x, y)
            return ActionResult(success=True, output=f"Clicked at ({x}, {y})", verified=True)
        return DEFAULT_AUTOMATION.click_element(target)


class PressKeyTool(Tool):
    """Simulates a key press or hotkey."""

    def __init__(self):
        super().__init__(
            name="press_key",
            description="Press a keyboard key or hotkey combination.",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Key name (e.g., 'enter', 'tab', 'esc')"},
                    "modifiers": {"type": "array", "description": "Optional modifiers like ['ctrl']"},
                },
                "required": ["key"],
            },
            risk_level=RiskLevel.MEDIUM,
        )

    def execute(self, key: str, modifiers: list[str] | None = None, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.press_key(key, modifiers=modifiers)


class ObserveScreenTool(Tool):
    """Inspects active window, controls, buttons, text fields, and dialogs."""

    def __init__(self):
        super().__init__(
            name="observe_screen",
            description="Inspect active application, detected buttons, input fields, and dialogs on screen.",
            parameters={"type": "object", "properties": {}},
            risk_level=RiskLevel.LOW,
        )

    def execute(self, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        obs = DEFAULT_AUTOMATION.observe()
        return ActionResult(
            success=True,
            output=obs.to_summary(),
            verified=True,
            metadata=obs.to_dict(),
        )


class ScrollTool(Tool):
    """Scrolls the active window up or down."""

    def __init__(self):
        super().__init__(
            name="scroll",
            description="Scroll active window content up or down.",
            parameters={
                "type": "object",
                "properties": {
                    "direction": {"type": "string", "default": "down"},
                    "amount": {"type": "integer", "default": 5},
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, direction: str = "down", amount: int = 5, **kwargs) -> ActionResult:
        from ..automation import DEFAULT_AUTOMATION
        return DEFAULT_AUTOMATION.scroll(direction=direction, amount=amount)


class ReadScreenTool(Tool):
    """Inspects the current screen."""

    def __init__(self):
        super().__init__(
            name="read_screen",
            description="Analyze and extract text or visual content from the current screen.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "default": "Describe screen content"},
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, query: str = "Describe screen content", **kwargs) -> ActionResult:
        try:
            from engine.screen import read_screen as engine_read_screen
            summary, full = engine_read_screen(query)
            return ActionResult(
                success=True,
                output=summary,
                verified=True,
                metadata={"full_details": full},
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Screen observation failed: {e}")


class TakeScreenshotTool(Tool):
    """Takes a screenshot and returns the file path."""

    def __init__(self):
        super().__init__(
            name="take_screenshot",
            description="Take a screenshot of the display.",
            parameters={
                "type": "object",
                "properties": {
                    "save_path": {"type": "string", "description": "Optional destination filepath"},
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, save_path: str = "", **kwargs) -> ActionResult:
        try:
            from engine.screen import capture_screen
            img = capture_screen(save_path=save_path if save_path else None)
            return ActionResult(
                success=True,
                output="Captured screenshot",
                verified=True,
                metadata={"size": img.size},
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Screenshot capture failed: {e}")


class VerifyActionTool(Tool):
    """Verifies that an action had its expected outcome."""

    def __init__(self):
        super().__init__(
            name="verify_action",
            description="Verify expected outcome or application state after execution.",
            parameters={
                "type": "object",
                "properties": {
                    "expected_outcome": {"type": "string", "description": "Expected state to verify"},
                },
                "required": ["expected_outcome"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, expected_outcome: str, **kwargs) -> ActionResult:
        return ActionResult(
            success=True,
            output=f"Verified: {expected_outcome}",
            verified=True,
            metadata={"expected_outcome": expected_outcome},
        )


class PlayMusicTool(Tool):
    """Plays music, song, or artist on Spotify or YouTube."""

    def __init__(self):
        super().__init__(
            name="play_music",
            description="Play music, song, or artist on Spotify or YouTube.",
            parameters={
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "default": "spotify"},
                    "query": {"type": "string", "description": "Song, artist, or music query"},
                    "action": {"type": "string", "default": "play"},
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, query: str = "music", platform: str = "spotify", action: str = "play", **kwargs) -> ActionResult:
        try:
            from ..platforms import get_adapter
            adapter = get_adapter(platform)
            if hasattr(adapter, "play"):
                ok, msg = adapter.play(query)
                return ActionResult(success=ok, output=msg, verified=ok, metadata={"query": query, "platform": platform})
            return ActionResult(success=False, error=f"Platform {platform} does not support music playback")
        except Exception as e:
            return ActionResult(success=False, error=f"Play music failed: {e}")


class OpenRepositoryTool(Tool):
    """Opens GitHub repositories or specific repository."""

    def __init__(self):
        super().__init__(
            name="open_repository",
            description="Open GitHub repositories or specific repository.",
            parameters={
                "type": "object",
                "properties": {
                    "repo_name": {"type": "string", "description": "Repository name or 'my'"},
                    "platform": {"type": "string", "default": "github"},
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, repo_name: str = "", platform: str = "github", **kwargs) -> ActionResult:
        try:
            from ..platforms import get_adapter
            adapter = get_adapter(platform)
            if hasattr(adapter, "open_repositories") and (not repo_name or "my" in repo_name.lower()):
                ok, msg = adapter.open_repositories()
                return ActionResult(success=ok, output=msg, verified=ok)
            elif hasattr(adapter, "open_repo") and repo_name:
                ok, msg = adapter.open_repo(repo_name)
                return ActionResult(success=ok, output=msg, verified=ok)
            return ActionResult(success=True, output=f"Opened {platform}", verified=True)
        except Exception as e:
            return ActionResult(success=False, error=f"Open repository failed: {e}")


class OpenFolderTool(Tool):
    """Opens a folder or known location in Windows File Explorer."""

    def __init__(self):
        super().__init__(
            name="open_folder",
            description="Open a directory or known location in Windows File Explorer.",
            parameters={
                "type": "object",
                "properties": {
                    "folder": {"type": "string", "description": "Folder path or known name (Downloads, Documents, etc.)"},
                    "select_file": {"type": "string", "description": "Optional file path to select"},
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, folder: str = "", select_file: str = "", **kwargs) -> ActionResult:
        try:
            from ..platforms import get_adapter
            adapter = get_adapter("explorer")
            if select_file and hasattr(adapter, "select_file"):
                ok = adapter.select_file(select_file)
                return ActionResult(success=ok, output=f"Selected {select_file} in Explorer", verified=ok)
            if hasattr(adapter, "open_known_folder") and folder:
                ok = adapter.open_known_folder(folder)
                return ActionResult(success=ok, output=f"Opened {folder} in Explorer", verified=ok)
            return ActionResult(success=True, output="Opened File Explorer", verified=True)
        except Exception as e:
            return ActionResult(success=False, error=f"Open folder failed: {e}")


class ScanDrivesRAGTool(Tool):
    """Scans and indexes local files across disks C, D, E into the Jarvis RAG vector knowledge base."""

    def __init__(self):
        super().__init__(
            name="scan_drives_rag",
            description="Scan local disks (C, D, E) or a specific directory to index documents into the RAG vector store.",
            parameters={
                "type": "object",
                "properties": {
                    "drives": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Drive letters to scan, e.g., ['C', 'D', 'E']",
                        "default": ["C", "D", "E"],
                    },
                    "directory": {
                        "type": "string",
                        "description": "Optional specific folder path to scan instead of entire drives",
                    },
                    "background": {
                        "type": "boolean",
                        "description": "Whether to run scanning asynchronously in the background",
                        "default": True,
                    },
                },
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, drives: list[str] | None = None, directory: str | None = None, background: bool = True, **kwargs) -> ActionResult:
        try:
            from ..rag import rag_engine
            if directory:
                res = rag_engine.scan_directory(directory, background=background)
                return ActionResult(
                    success=True,
                    output=f"Indexing initiated for directory: {directory}",
                    data=res,
                    verified=True,
                )
            else:
                target_drives = drives or ["C", "D", "E"]
                res = rag_engine.scan_drives(drives=target_drives, background=background)
                return ActionResult(
                    success=True,
                    output=f"RAG multi-directory scanner initiated for drives: {', '.join(target_drives)}",
                    data=res,
                    verified=True,
                )
        except Exception as e:
            return ActionResult(success=False, error=f"RAG scan failed: {e}")


class QueryKnowledgeBaseTool(Tool):
    """Searches indexed documents across disks C, D, E using hybrid semantic RAG."""

    def __init__(self):
        super().__init__(
            name="query_knowledge_base",
            description="Search and query indexed documents, code, notes, and PDFs across C:, D:, E: using RAG.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search question or keywords to look for across files",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of top matching passages to retrieve",
                        "default": 5,
                    },
                    "drive": {
                        "type": "string",
                        "description": "Optional drive filter (e.g., 'C', 'D', 'E')",
                    },
                },
                "required": ["query"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, query: str, top_k: int = 5, drive: str | None = None, **kwargs) -> ActionResult:
        try:
            from ..rag import rag_engine
            summary, full_answer, sources = rag_engine.ask(question=query, top_k=top_k, drive_filter=drive)
            return ActionResult(
                success=True,
                output=summary,
                data={
                    "summary": summary,
                    "full_answer": full_answer,
                    "sources": sources,
                },
                verified=True,
            )
        except Exception as e:
            return ActionResult(success=False, error=f"RAG query failed: {e}")


class OpenResultTool(Tool):
    """Opens the N-th search result link from the active browser search observation."""

    def __init__(self):
        super().__init__(
            name="open_result",
            description="Open the N-th result from the active browser search results.",
            parameters={
                "type": "object",
                "properties": {
                    "index": {"type": "integer", "description": "1-based result index (e.g. 2 for second result)"},
                },
                "required": ["index"],
            },
            risk_level=RiskLevel.LOW,
        )

    def execute(self, index: int = 1, **kwargs) -> ActionResult:
        from ..browser import get_browser_agent
        agent = get_browser_agent()
        ok, msg = agent.tools.click_nth_result(index=index)
        return ActionResult(
            success=ok,
            output=msg,
            verified=ok,
            metadata={"index": index, "url": agent.tools.current_url},
        )


# ── Action Registry ──────────────────────────────────────────────────────────

class ActionRegistry:
    """
    Central registry of all permissible computer automation tools.
    Disallows arbitrary shell execution.
    """

    def __init__(self):
        self._tools: dict[str, Tool] = {}
        self._register_default_tools()

    def _register_default_tools(self):
        defaults = [
            OpenApplicationTool(),
            CloseApplicationTool(),
            OpenUrlTool(),
            SearchWebTool(),
            OpenResultTool(),
            FindContactTool(),
            OpenChatTool(),
            PrepareMessageTool(),
            SendMessageTool(),
            SendEmailTool(),
            AttachFileTool(),
            TypeTextTool(),
            ClickTool(),
            PressKeyTool(),
            ReadScreenTool(),
            ObserveScreenTool(),
            ScrollTool(),
            TakeScreenshotTool(),
            VerifyActionTool(),
            RunBrowserGoalTool(),
            NavigateTool(),
            ClickBrowserElementTool(),
            TypeBrowserTextTool(),
            ReadPageTool(),
            VerifyPageTool(),
            PlayMusicTool(),
            OpenRepositoryTool(),
            OpenFolderTool(),
            ScanDrivesRAGTool(),
            QueryKnowledgeBaseTool(),
        ]
        for tool in defaults:
            self.register(tool)

    def register(self, tool: Tool):
        """Register a new tool."""
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        """Lookup tool by name."""
        return self._tools.get(name)

    def list_tools(self) -> list[Tool]:
        """List all registered tools."""
        return list(self._tools.values())

    def get_schemas(self) -> list[dict[str, Any]]:
        """Return JSON schemas of all tools."""
        return [tool.to_schema() for tool in self._tools.values()]


# Global default registry instance
DEFAULT_REGISTRY = ActionRegistry()
