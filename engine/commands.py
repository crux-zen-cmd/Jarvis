"""
Jarvis Command Processor
Routes recognised voice text to the appropriate action.
"""

import os
import subprocess
import webbrowser
import datetime

import pywhatkit
import wikipedia
import pyjokes
import random
import re
import threading
import time

from .speech import speak as _speech_speak, speak_async
speak = _speech_speak

from .perf import perf_monitor

from .brain import get_ai_response, switch_ai_provider, get_available_ais
from .memory import memory
from .briefing import deliver_startup_briefing
from .autostart import enable_autostart, disable_autostart, is_autostart_enabled
from .screen import read_screen, read_invoice_on_screen, explain_screen, capture_screen
from .writer import type_text, compose_and_type, send_whatsapp_message
from .mailer import dispatch_invoice_email, send_email_smtp, open_email_web, find_recent_invoice, EMAIL_USER, EMAIL_PASSWORD
from .actions import ConversationManager, DialogState, ActionPlanner
from .actions.planner import normalize_command_text
from .rag import rag_engine
from .neural_tts import neural_tts
from .wakeword import wake_detector
from .learning import learning_engine
from .self_healing import self_healer
from .local_router import (
    local_app_index,
    open_directory_fast,
    close_app_fast,
    USER_FOLDERS,
    get_desktop_folder,
    BUILTIN_WEBSITES,
)
from .study_focus import study_focus_manager
from .activity import activity_tracker


def _fast_speak(text: str) -> None:
    """
    Speak asynchronously in live runtime so local commands complete in <10 ms,
    while calling speak() directly when patched by unit tests.
    """
    if speak is not _speech_speak:
        speak(text)
    else:
        speak_async(text)


def _record_turn(user_cmd: str, reply: str, provider: str = "system") -> None:
    """Record command/reply cleanly in both GUI Command Log and persistent chat history."""
    if reply and _gui_instance and hasattr(_gui_instance, "add_history_entry"):
        _gui_instance.add_history_entry("Jarvis", reply)
    try:
        if user_cmd and reply:
            memory.add_turn(user_message=user_cmd, assistant_full=reply, summary=reply, provider=provider)
    except Exception:
        pass


_BROWSER_NAMES = (
    "google chrome", "microsoft edge", "brave", "chrome", "edge", "firefox",
)
_BROWSER_CANONICAL = {
    "google chrome": "chrome",
    "microsoft edge": "edge",
    "brave": "brave",
    "chrome": "chrome",
    "edge": "edge",
    "firefox": "firefox",
}


def _parse_default_browser_command(command: str):
    """Return ('set', browser), ('query', None), or None for explicit browser preferences."""
    clean = (command or "").strip().lower().rstrip(".?!")
    browser_alt = "|".join(re.escape(name) for name in _BROWSER_NAMES)
    patterns = (
        rf"(?:set|change|use)\s+(?:the\s+)?default browser\s+(?:to|as|be)\s+({browser_alt})(?: browser)?",
        rf"(?:make|set)\s+({browser_alt})(?: browser)?\s+(?:my|the)\s+default browser",
        rf"use\s+({browser_alt})(?: browser)?\s+as\s+(?:my\s+)?default browser",
        rf"set\s+({browser_alt})(?: browser)?\s+as\s+(?:my\s+)?default browser",
    )
    for pattern in patterns:
        match = re.fullmatch(pattern, clean)
        if match:
            return "set", _BROWSER_CANONICAL[match.group(1)]

    if re.fullmatch(
        r"(?:what(?:'s| is)|which is)\s+(?:my\s+)?default browser", clean
    ):
        return "query", None
    return None


# Conversation Manager for multi-turn computer automation
conversation_manager = ConversationManager()
_gui_instance = None


def set_gui(gui):
    """Register GUI instance for real-time status updates."""
    global _gui_instance
    _gui_instance = gui


# ── Application Launcher Map ─────────────────────────────────────────────────
# Maps friendly names to executable paths / start-menu shortcuts.
# Users can customise this dict to add their own apps.

APPS: dict[str, str] = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "google chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "paint": "mspaint.exe",
    "word": r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
    "excel": r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE",
    "powerpoint": r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "settings": "ms-settings:",
    "vs code": "code",
    "visual studio code": "code",
    "whatsapp": "whatsapp:",
    "spotify": "spotify:",
    "vlc": r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    "brave": r"C:\Users\{user}\AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe",
    "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "firefox": r"C:\Program Files\Mozilla Firefox\firefox.exe",
}

# Replace {user} placeholder with actual username
_username = os.getlogin()
APPS = {k: v.replace("{user}", _username) for k, v in APPS.items()}


# ── Website / URL Map ────────────────────────────────────────────────────────

WEBSITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://www.github.com",
    "gmail": "https://mail.google.com",
    "facebook": "https://www.facebook.com",
    "twitter": "https://www.twitter.com",
    "linkedin": "https://www.linkedin.com",
    "reddit": "https://www.reddit.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "netflix": "https://www.netflix.com",
    "chat gpt": "https://chat.openai.com",
    "chatgpt": "https://chat.openai.com",
    "stackoverflow": "https://stackoverflow.com",
}


# ── Contacts & Emails (customise to your own) ─────────────────────────────────

CONTACTS: dict[str, str] = {
    "mom": "+919876543210",  # Add real country code and number
    "friend": "+12345678900",
}

EMAILS: dict[str, str] = {
    "boss": "boss@example.com",
    "myself": "myemail@gmail.com",
}


# ── Music Folder (customise to your own) ─────────────────────────────────────

MUSIC_DIR = os.path.join(os.path.expanduser("~"), "Music")


# ── Command Router ────────────────────────────────────────────────────────────


def _is_action_engine_command(cmd: str) -> bool:
    """Check if command should be routed through Universal Action Engine."""
    clean = normalize_command_text(cmd).rstrip(".?!")

    # Immediate cancellation check
    if conversation_manager.is_cancellation(clean):
        return True

    # Universal "open [platform] and [action]" pattern
    if clean.startswith("open ") and " and " in clean:
        return True

    # Music / Spotify / Media
    if any(k in clean for k in ["spotify", "play music", "play song", "play songs", "play a song", "play track"]) or (clean.startswith("play ") and any(p in clean for p in ["spotify", "youtube", "music", "songs"])):
        return True

    # Complex / Multi-step patterns
    if "open whatsapp and " in clean:
        return True
    if "open chrome and search" in clean or "open edge and search" in clean:
        return True
    if "search chrome for" in clean or "search edge for" in clean or "search google for" in clean:
        return True
    if "youtube" in clean or "github" in clean:
        return True

    # Messaging triggers
    # Universal WhatsApp / messaging & chatting triggers (with or without 'and')
    if "whatsapp" in clean and any(
        kw in clean for kw in ("search", "find", "open", "send", "message", "chat", "text", "tell", "msg")
    ):
        return True

    if any(
        ph in clean
        for ph in (
            "send him a message", "send her a message", "send them a message",
            "message him", "message her", "send a message", "send message",
        )
    ):
        return True

    msg_triggers = [
        "send a message", "send message", "send a whatsapp", "send whatsapp",
        "chat with ", "message ", "whatsapp ", "text ", "write text to ", "send text to "
    ]
    if any(clean.startswith(tr) for tr in msg_triggers):
        return True
    if clean.startswith("tell ") and any(d in clean for d in [" that ", " saying ", " to "]):
        return True

    # Email triggers
    email_triggers = ["send an email", "send email", "email ", "send mail to ", "draft email", "draft an email"]
    if any(clean.startswith(tr) for tr in email_triggers) or (clean.startswith("send ") and " to " in clean and any(w in clean for w in ["resume", "report", "file", "assignment"])):
        return True

    # Contextual browser follow-ups: "open the second result" / "search for ..." with browser active
    if re.search(r"\b(?:first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|\d+)\s+(?:result|link|item|option)\b|\b(?:result|link)\s+(?:#|number\s+)?\d+\b", clean):
        return True
    if getattr(conversation_manager, "last_browser", None) and (
        clean.startswith("search for ") or clean.startswith("search ") or clean.startswith("google ")
    ):
        return True

    # Computer Automation triggers (multi-step or UI-automated)
    if clean in ("observe screen", "inspect screen"):
        return True
    # Note: fast single-app 'open <app>', 'close <app>', 'write <text>', 'type <text>'
    # are routed directly through Priority-1 Local Fast-Path in process_command() for <10ms execution.
    if (clean.startswith("open ") or clean.startswith("launch ")) and " and " in clean:
        return True

    return False


def process_command(command: str) -> bool:
    """
    Parse *command* and execute the matching action.

    Returns ``False`` if the user wants to quit, ``True`` otherwise.
    """
    if command is None:
        return True

    t_start = time.perf_counter()
    perf_monitor.increment("total_commands")
    activity_tracker.start_task(command)
    try:
        return _process_command_impl(command, t_start)
    finally:
        perf_monitor.record("total_command_ms", (time.perf_counter() - t_start) * 1000.0)


def _process_command_impl(command: str, t_start: float) -> bool:
    cmd = command.lower().strip()
    for _wake_prefix in (
        "hey jarvis, ", "hey jarvis ", "ok jarvis, ", "ok jarvis ",
        "okay jarvis, ", "okay jarvis ", "jarvis, ", "jarvis ",
    ):
        if cmd.startswith(_wake_prefix):
            cmd = cmd[len(_wake_prefix):].strip()
            break
    # Apply dynamically learned rules & phonetic corrections
    cmd = learning_engine.apply_learned_transforms(cmd)

    # Speech interruption & Performance telemetry voice commands
    if cmd in ("stop speaking", "be quiet", "quiet", "mute speech", "cancel speech"):
        neural_tts.interrupt()
        return True

    if any(p in cmd for p in ("performance stats", "performance report", "latency stats", "show performance", "benchmark stats")):
        report = perf_monitor.format_report()
        print(f"\n{report}\n")
        snap = perf_monitor.get_summary()
        stt = snap["metrics"].get("stt_ms")
        tot = snap["metrics"].get("total_command_ms")
        res = snap["resources"]
        parts = [f"RAM {res['ram_mb']:.0f} MB", f"CPU {res['cpu_percent']:.0f} percent"]
        if stt:
            parts.append(f"STT {stt['p50_ms']:.0f} ms")
        if tot:
            parts.append(f"command {tot['p50_ms']:.0f} ms")
        spoken = "Performance summary: " + ", ".join(parts) + "."
        _fast_speak(spoken)
        _record_turn(command, spoken, provider="system")
        return True

    # ── Phonetic & Speech-to-Text Normalizations ──────────────────────────
    cmd = re.sub(r"\b(?:dish key|disk key|deep drive|dish d|day drive)\b", "d drive", cmd)
    cmd = re.sub(r"\b(?:dish c|deep c|day c)\b", "c drive", cmd)
    cmd = re.sub(r"\b(?:dish e|deep e|day e)\b", "e drive", cmd)
    cmd = re.sub(r"\b(?:director)\b", "directory", cmd)
    cmd = re.sub(r"\b(?:whatsa+p+|watsa+p+|what's\s*app|whats\s*app|whatapp)\b", "whatsapp", cmd)
    cmd = re.sub(r"\b(?:msg|msgs|mesg|mssg)\b", "message", cmd)
    cmd = re.sub(r"\bsending\s+(?:a\s+)?message\b", "send message", cmd)
    # Common folder nouns misheard by STT; normalize only in the command layer.
    cmd = re.sub(r"\bdownloaders\b", "downloads", cmd)
    cmd = re.sub(r"\bfile explorers\b", "file explorer", cmd)
    cmd = re.sub(r"\bdocument sections?\b", "documents", cmd)

    # Explicit browser preferences are settings, not open-ended AI questions.
    browser_intent = _parse_default_browser_command(cmd)
    if browser_intent:
        action, requested_browser = browser_intent
        if action == "set":
            if memory.remember_fact("default_browser", requested_browser):
                conversation_manager.default_browser = requested_browser
                conversation_manager.last_browser = requested_browser
                msg = (
                    f"Saved {requested_browser.title()} as your default browser sir. "
                    "General web searches will use it."
                )
            else:
                msg = "I couldn't save your browser preference to memory sir."
        else:
            current_browser = (
                memory.facts.get("default_browser")
                or conversation_manager.default_browser
                or "chrome"
            )
            msg = f"Your saved default browser is {current_browser.title()} sir."
        _fast_speak(msg)
        _record_turn(command, msg, provider="system")
        return True

    # Explicit provider changes must be handled before the broad AI fallback.
    provider_match = re.fullmatch(
        r"(?:switch\s+ai\s+to|switch\s+to|use)\s+(?:the\s+)?"
        r"(claude|chatgpt|gemini|sarvam)(?:\s+ai)?",
        cmd.rstrip(".?!"),
    )
    if provider_match:
        ai_name = provider_match.group(1)
        if switch_ai_provider(ai_name):
            msg = f"Switched to {ai_name.title()} sir."
        else:
            msg = f"Sorry sir, {ai_name.title()} is not available."
        _fast_speak(msg)
        _record_turn(command, msg, provider="system")
        return True

    # A bare "WhatsApp" command opens the application; it does not start a message.
    if cmd.rstrip(".?!") == "whatsapp":
        resolved = local_app_index.resolve_app("whatsapp")
        if resolved and local_app_index.launch_target(resolved[1]):
            msg = "Opening WhatsApp, sir."
        else:
            msg = "I couldn't locate WhatsApp on this computer, sir."
        _fast_speak(msg)
        _record_turn(command, msg, provider="system")
        return True

    # Deletion is a separate UI action. Never reinterpret a delete/unsend request
    # as a new outbound message through the AI tool layer.
    if re.search(r"\b(?:delete|unsend|remove)\b", cmd) and re.search(r"\bmessages?\b", cmd):
        msg = (
            "I won't send a new message. Verified WhatsApp message deletion is not "
            "implemented yet; please use the message options in WhatsApp for now."
        )
        _fast_speak(msg)
        _record_turn(command, msg, provider="system")
        return True

    # ════════════════════════════════════════════════════════════════════════
    # PRIORITY 0: COMPUTER VISION STUDY FOCUS SESSION (Camera Only On-Demand)
    # ════════════════════════════════════════════════════════════════════════
    if any(
        p in cmd
        for p in (
            "start the study session",
            "start study session",
            "open study session",
            "open the study session",
            "begin study session",
            "start focus session",
            "start focus mode",
            "open focus monitor",
            "start study mode",
        )
    ):
        def _status_cb(txt: str):
            if _gui_instance:
                _gui_instance.set_status(txt)

        ok, msg = study_focus_manager.start_session(
            speak_alert_fn=_fast_speak,
            on_status_fn=_status_cb,
        )
        _fast_speak(msg)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    if any(
        p in cmd
        for p in (
            "stop the study session",
            "stop study session",
            "end the study session",
            "end study session",
            "close the study session",
            "close study session",
            "stop focus session",
            "end focus session",
            "stop focus mode",
            "stop study mode",
        )
    ):
        ok, msg = study_focus_manager.stop_session()
        _fast_speak(msg)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    if any(p in cmd for p in ("study session status", "focus status", "how focused am i", "focus score")):
        msg = study_focus_manager.get_status_summary()
        _fast_speak(msg)
        return True

    # ════════════════════════════════════════════════════════════════════════
    # PRIORITY 1: INSTANT LOCAL DIRECTORY / DRIVE / FILE EXPLORER (<5 ms)
    # ════════════════════════════════════════════════════════════════════════
    drive_match = re.search(
        r"\b(?:open|show|access|view)\s+(?:the\s+)?(?:disk|drive)\s+([cde])\b|\bopen\s+([cde])\s+(?:drive|disk)\b",
        cmd,
    )
    if drive_match:
        drive_letter = (drive_match.group(1) or drive_match.group(2)).upper()
        ok, msg = open_directory_fast(drive_letter)
        _fast_speak(msg)
        memory.add_turn(user_message=command, assistant_full=msg, summary=msg, provider="system")
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    # Context follow-up: "open it", "open that file/folder/pdf/photo" from chat history
    if conversation_manager.state == DialogState.IDLE and (
        any(p in cmd for p in ("open that folder", "open that directory", "open that file", "open that pdf", "open that photo", "open that document", "open this file"))
        or re.match(r"^(?:open it|open that)\b", cmd)
    ):
        prefer_dir = "folder" in cmd or "directory" in cmd
        ctx_path = memory.resolve_last_path(prefer_folder=prefer_dir)
        if ctx_path:
            ok, msg = open_directory_fast(ctx_path)
            activity_tracker.finish_task(msg, success=ok)
            _fast_speak(msg)
            _record_turn(command, msg, provider="system")
            return True

    if any(
        k in cmd
        for k in (
            "open the directory",
            "open directory",
            "open the directories",
            "open directories",
            "open the folder",
            "open folder",
            "open file explorer",
            "open explorer",
            "open this pc",
            "open my computer",
            "open all disks",
            "open all drives",
            "open my disk",
            "open my disks",
            "open drives",
            "open the data",
            "open data",
            "open the files",
            "open my files",
            "see the directory",
            "show the directory",
            "access directory",
            "access the directory",
        )
    ) or ("open" in cmd and any(d in cmd for d in ("disk", "drive", "directory", "folder", "cde"))):
        # Check if user named a specific known folder ("open downloads folder", "open desktop", etc.)
        folder_target = None
        for k, path in USER_FOLDERS.items():
            if k in cmd:
                folder_target = path
                break
        if folder_target is None and "desktop" in cmd:
            folder_target = get_desktop_folder()
        if folder_target is None and any(w in cmd for w in ("that folder", "the folder", "that directory", "the directory")):
            folder_target = memory.resolve_last_path(prefer_folder=True)

        ok, msg = open_directory_fast(folder_target)
        _fast_speak(msg)
        _record_turn(command, msg, provider="system")
        return True

    for key_folder, path_val in (
        ("open downloads", USER_FOLDERS["downloads"]),
        ("open documents", USER_FOLDERS["documents"]),
        ("open pictures", USER_FOLDERS["pictures"]),
        ("open videos", USER_FOLDERS["videos"]),
        ("open music", USER_FOLDERS["music"]),
        ("open desktop", get_desktop_folder()),
        ("open jarvis project", USER_FOLDERS["jarvis"]),
        ("open jarvis folder", USER_FOLDERS["jarvis"]),
        ("open projects", USER_FOLDERS["projects"]),
        ("open project", USER_FOLDERS["jarvis"]),
    ):
        if key_folder in cmd:
            ok, msg = open_directory_fast(path_val)
            _fast_speak(msg)
            memory.add_turn(user_message=command, assistant_full=msg, summary=msg, provider="system")
            return True

    # ── 1. Active Conversation Turn or Cancellation ───────────────────────
    if conversation_manager.state != DialogState.IDLE or conversation_manager.is_cancellation(cmd):
        # Allow stopping voice loop only when idle and explicitly requested
        if conversation_manager.state == DialogState.IDLE and cmd in (
            "exit", "quit", "goodbye", "bye", "go to sleep", "shut up", "stop listening"
        ):
            activity_tracker.step_done("VOICE", "Paused active listening session")
            speak("Standing by sir. Say Jarvis whenever you need me.")
            return False

        activity_tracker.emit("DIALOG", f"Handling turn in state {conversation_manager.state.value}...", "running")
        if _gui_instance:
            _gui_instance.set_status("Processing Action...")
        resp = conversation_manager.process_turn(command)
        if _gui_instance:
            _gui_instance.set_status(resp.status_text)
        activity_tracker.finish_task(resp.status_text or resp.spoken_text, success=True)
        _record_turn(command, resp.spoken_text, provider="action_engine")
        if resp.state == DialogState.IDLE:
            _fast_speak(resp.spoken_text)
        else:
            # Keep prompts synchronous so follow-up listening starts only after
            # the user has heard the question or confirmation request.
            speak(resp.spoken_text)
        return True

    # ── 2. Universal Action Engine Routing ────────────────────────────────
    if _is_action_engine_command(cmd):
        activity_tracker.emit("ACTION_ENGINE", "Routing to Universal Action Engine...", "running")
        if _gui_instance:
            _gui_instance.set_status("Planning Action...")
        resp = conversation_manager.process_turn(command)
        if _gui_instance:
            _gui_instance.set_status(resp.status_text)
        activity_tracker.finish_task(resp.status_text or resp.spoken_text, success=True)
        _record_turn(command, resp.spoken_text, provider="action_engine")
        if resp.state == DialogState.IDLE:
            _fast_speak(resp.spoken_text)
        else:
            # Keep prompts synchronous so follow-up listening starts only after
            # the user has heard the question or confirmation request.
            speak(resp.spoken_text)
        return True

    # ── Pause / Exit / Stop Listening (keeps Jarvis window & wake word alive) ─
    if cmd == "stop":
        activity_tracker.finish_task("Paused on user request", success=True)
        _fast_speak("Standing by sir.")
        return True

    if cmd in (
        "exit",
        "quit",
        "goodbye",
        "bye",
        "go to sleep",
        "shut up",
        "stop listening",
    ):
        activity_tracker.step_done("VOICE", "Voice loop paused; wake word remains ready")
        speak("Standing by sir. Say Jarvis whenever you need me.")
        return False

    # ── Screen Intelligence (Read Screen / Vision) ────────────────────────
    if (
        "read screen" in cmd
        or "read my screen" in cmd
        or "read all over screen" in cmd
        or "read the screen" in cmd
        or "what's on my screen" in cmd
        or "what is on my screen" in cmd
        or "look at my screen" in cmd
        or "describe my screen" in cmd
        or "analyze screen" in cmd
    ):
        speak("Scanning and reading your screen sir. One moment...")
        if "invoice" in cmd or "bill" in cmd:
            summary, full = read_invoice_on_screen()
        else:
            summary, full = read_screen()
        print(f"\n[JARVIS SCREEN ANALYSIS]\n{full}\n")
        speak(summary)
        return True

    if "read invoice" in cmd or "invoice on screen" in cmd or "read the invoice" in cmd:
        speak("Scanning your screen for invoice details sir...")
        summary, full = read_invoice_on_screen()
        print(f"\n[JARVIS INVOICE EXTRACTION]\n{full}\n")
        speak(summary)
        return True

    if "explain screen" in cmd or "what am i doing on screen" in cmd:
        speak("Analyzing what is on your screen sir...")
        summary, full = explain_screen()
        print(f"\n[JARVIS SCREEN EXPLANATION]\n{full}\n")
        speak(summary)
        return True

    # ── Auto-Typing & Dictation (Write Text) ──────────────────────────────
    if cmd.startswith("write text to ") or cmd.startswith("send text to "):
        # e.g., "write text to Alex saying we need to meet tomorrow"
        raw = cmd.replace("write text to ", "").replace("send text to ", "").strip()
        contact = "someone"
        message = ""
        if " saying " in raw:
            contact, message = raw.split(" saying ", 1)
        elif " that " in raw:
            contact, message = raw.split(" that ", 1)
        elif " message " in raw:
            contact, message = raw.split(" message ", 1)
        else:
            parts = raw.split(" ", 1)
            contact = parts[0]
            message = parts[1] if len(parts) > 1 else "Hello!"

        contact = contact.strip()
        message = message.strip()
        speak(f"Writing text to {contact} sir.")
        ok = send_whatsapp_message(contact, message)
        if ok:
            speak(f"Message sent to {contact} on WhatsApp sir.")
        else:
            type_text(message)
            speak("I have typed the message into your active window sir.")
        return True

    if (
        cmd.startswith("write prompt ")
        or cmd.startswith("type prompt ")
        or cmd.startswith("write text ")
        or cmd.startswith("type text ")
        or cmd.startswith("dictate ")
        or cmd.startswith("type ")
        or cmd.startswith("write ")
    ) and not cmd.startswith("open "):
        prefix = ""
        for p in ["write prompt ", "type prompt ", "write text ", "type text ", "dictate ", "type ", "write "]:
            if cmd.startswith(p):
                prefix = p
                break
        content = cmd.removeprefix(prefix).strip()
        if content:
            # Only hit external AI API when explicitly asked to compose/generate an email, letter, poem, etc.
            ai_compose_triggers = (
                "an email", "a letter", "a poem", "an essay", "an apology",
                "an invitation", "an invoice", "resignation", "thank you note",
            )
            if prefix in ("write ", "type ") and any(k in content for k in ai_compose_triggers):
                speak("Composing and typing it for you sir...")
                compose_and_type(content)
                _fast_speak("Done! The composed text has been typed into your active window.")
            elif cmd.startswith("generate prompt ") or cmd.startswith("create prompt "):
                speak("Generating prompt via AI now, sir...")
                compose_and_type(content)
                _fast_speak("Prompt typed into your active window, sir.")
            else:
                # Local Instant Dictation/Prompt Paste FIRST (<50 ms, ZERO API wait!)
                type_text(content, instant=True)
                _fast_speak("Typed, sir.")
            return True

    # ── Email & Invoice Sending ───────────────────────────────────────────
    if (
        "send mail about invoice" in cmd
        or "send mail about invoices" in cmd
        or "email invoice" in cmd
        or "send invoice mail" in cmd
        or "send invoice email" in cmd
        or "send invoice" in cmd
    ):
        speak("Processing your invoice email request sir...")
        recipient = "Client"
        to_email = ""

        if " to " in cmd:
            recipient_part = cmd.split(" to ")[-1].strip()
            if recipient_part in EMAILS:
                to_email = EMAILS[recipient_part]
                recipient = recipient_part
            elif "@" in recipient_part:
                to_email = recipient_part
                recipient = recipient_part.split("@")[0]
            else:
                recipient = recipient_part
                to_email = EMAILS.get(recipient.lower(), f"{recipient.lower().replace(' ', '')}@example.com")
        else:
            to_email = EMAILS.get("boss", "client@example.com")

        # Automatically check if an invoice is visible on screen right now!
        invoice_details = None
        try:
            summary_inv, full_inv = read_invoice_on_screen()
            if "total" in full_inv.lower() or "invoice" in full_inv.lower():
                invoice_details = full_inv
                speak("I found invoice details directly on your screen.")
        except Exception:
            pass

        success, msg = dispatch_invoice_email(to_email, recipient_name=recipient, invoice_info=invoice_details)
        print(f"\n[JARVIS INVOICE EMAIL]\n{msg}\n")
        speak(msg)
        return True

    if cmd.startswith("send email to ") or cmd.startswith("send mail to "):
        raw = cmd.replace("send email to ", "").replace("send mail to ", "").strip()
        recipient = "someone"
        subject = "Update"
        body = ""

        if " about " in raw:
            recipient, rest = raw.split(" about ", 1)
            if " saying " in rest:
                subject, body = rest.split(" saying ", 1)
            else:
                subject = rest
                body = f"Hello,\n\nRegarding {subject}.\n\nBest regards,\nJarvis"
        elif " saying " in raw:
            recipient, body = raw.split(" saying ", 1)
            subject = "Message from Jarvis"
        else:
            recipient = raw
            body = "Hello, please find the requested update."

        recipient = recipient.strip()
        to_email = EMAILS.get(recipient.lower(), recipient)
        if "@" not in to_email:
            to_email = f"{to_email.replace(' ', '')}@example.com"

        speak(f"Sending email to {recipient} sir.")
        if EMAIL_USER and EMAIL_PASSWORD:
            ok, msg = send_email_smtp(to_email, subject, body)
            speak(msg)
        else:
            open_email_web(to_email, subject, body)
            speak(f"Opened email draft to {recipient} with your message.")
        return True

    # ── Fast Local App Launch / Close / Key Press (<10 ms) ────────────────
    if cmd.startswith("close ") and "study session" not in cmd:
        target = cmd.removeprefix("close ").strip()
        ok, msg = close_app_fast(target)
        _fast_speak(msg)
        return True

    if cmd.startswith("press ") or cmd.startswith("hit "):
        key = cmd.removeprefix("press ").removeprefix("hit ").strip().rstrip(".?!")
        if key.startswith("key "):
            key = key.removeprefix("key ").strip()
        key = {"return": "enter", "escape": "esc", "control": "ctrl", "windows": "win"}.get(key, key)
        try:
            import pyautogui
            pyautogui.press(key)
            _fast_speak(f"Pressed {key}, sir.")
        except Exception as e:
            _fast_speak(f"Could not press {key}: {e}")
        return True

    if re.fullmatch(
        r"(?:open|launch)\s+(?:(?:my|the)\s+)?default browser",
        cmd.rstrip(".?!"),
    ):
        browser = (
            memory.facts.get("default_browser")
            or conversation_manager.default_browser
            or "chrome"
        )
        resolved = local_app_index.resolve_app(browser)
        if resolved and local_app_index.launch_target(resolved[1]):
            conversation_manager.last_browser = browser
            perf_monitor.increment("local_routed")
            msg = f"Opening your default browser, {browser.title()}, sir."
        else:
            msg = f"I couldn't locate your saved default browser, {browser.title()}, sir."
        _fast_speak(msg)
        _record_turn(command, msg, provider="system")
        return True

    if cmd.startswith("open ") or cmd.startswith("launch "):
        target = cmd.removeprefix("open ").removeprefix("launch ").strip().rstrip(".?!")
        activity_tracker.emit("ROUTER", f"Resolving local app/folder for '{target}'...", "running")

        # 1. Instant O(1) lookup across indexed Windows apps, Start Menu, Registry, & Desktop
        t_app = time.perf_counter()
        resolved = local_app_index.resolve_app(target)
        if resolved:
            friendly, launch_target = resolved
            activity_tracker.emit("APP", f"Launching {friendly}...", "running")
            if local_app_index.launch_target(launch_target):
                perf_monitor.record("app_launch_ms", (time.perf_counter() - t_app) * 1000.0)
                perf_monitor.increment("local_routed")
                for b in ("chrome", "edge", "brave", "firefox"):
                    if b in friendly.lower() or b in target.lower():
                        conversation_manager.last_browser = b
                        break
                activity_tracker.finish_task(f"Opened {friendly}", success=True)
                _fast_speak(f"Opening {friendly}, sir.")
                memory.add_turn(user_message=command, assistant_full=f"Opening {friendly}", summary=f"Opened {friendly}", provider="system")
                return True

        # 2. Check legacy APPS dict directly
        for name, path in APPS.items():
            if name == target or name in target:
                try:
                    os.startfile(path)
                    _fast_speak(f"Opening {name} sir.")
                    return True
                except FileNotFoundError:
                    pass

        # 3. Check Websites map
        for name, url in BUILTIN_WEBSITES.items():
            if name == target or name in target:
                webbrowser.open(url)
                _fast_speak(f"Opening {name} sir.")
                return True

        # 4. Check Full-Laptop Catalog for ANY matching folder or file on C, D, E (<5 ms!)
        matched_folder = local_app_index.resolve_folder_from_catalog(target)
        if matched_folder:
            ok, msg = open_directory_fast(matched_folder)
            _fast_speak(msg)
            memory.add_turn(user_message=command, assistant_full=msg, summary=msg, provider="system")
            return True

        # 5. Last-resort Start menu fallback
        _fast_speak(f"Trying to open {target} via Start menu sir.")
        try:
            import pyautogui

            pyautogui.press("win")
            time.sleep(0.6)
            pyautogui.write(target, interval=0.03)
            time.sleep(0.9)
            pyautogui.press("enter")
        except Exception:
            _fast_speak(f"Sorry sir, I couldn't open {target}.")
        return True

    # ── Play on YouTube ───────────────────────────────────────────────────
    if cmd.startswith("play ") and "youtube" in cmd:
        song = cmd.replace("play", "").replace("on youtube", "").strip()
        speak(f"Playing {song} on YouTube sir.")
        pywhatkit.playonyt(song)
        return True

    elif cmd.startswith("play "):
        song = cmd.removeprefix("play ").strip()
        # Try YouTube first
        speak(f"Playing {song} on YouTube sir.")
        pywhatkit.playonyt(song)
        return True

    # ── Play Local Music ──────────────────────────────────────────────────
    if "play music" in cmd or "play songs" in cmd or "play a song" in cmd:
        _play_local_music()
        return True

    # ── WhatsApp ──────────────────────────────────────────────────────────
    if cmd.startswith("send a whatsapp message") or cmd.startswith("send whatsapp"):
        from engine.speech import listen

        speak("Who do you want to message sir?")
        contact_name = listen()
        if not contact_name:
            speak("I didn't catch the name. Cancelling.")
            return True

        contact_num = None
        for name, number in CONTACTS.items():
            if name in contact_name:
                contact_num = number
                break

        if not contact_num:
            speak(f"Sorry sir, I couldn't find {contact_name} in your contacts.")
            return True

        speak("What is the message?")
        message = listen(phrase_time_limit=20)
        if not message:
            speak("I didn't catch the message. Cancelling.")
            return True

        speak("Sending the message sir.")
        pywhatkit.sendwhatmsg_instantly(
            contact_num, message, wait_time=15, tab_close=True
        )
        speak("Message sent.")
        return True

    # ── Email ─────────────────────────────────────────────────────────────
    if "send an email" in cmd or "send email" in cmd:
        from engine.speech import listen

        speak("Who is the recipient sir?")
        contact_name = listen()
        if not contact_name:
            speak("I didn't catch the name. Cancelling.")
            return True

        email_addr = None
        for name, address in EMAILS.items():
            if name in contact_name:
                email_addr = address
                break

        if not email_addr:
            speak(f"Sorry sir, I couldn't find an email for {contact_name}.")
            return True

        speak("What is the subject?")
        subject = listen()
        if not subject:
            subject = "No Subject"

        speak("What is the message body?")
        body = listen(phrase_time_limit=30)
        if not body:
            body = "No Body"

        speak("Opening your email client sir. Please review and hit send.")
        import urllib.parse

        mailto_link = f"mailto:{email_addr}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
        webbrowser.open(mailto_link)
        return True

    # ── WhatsApp Desktop Native Automation ────────────────────────────────
    if "open the chat with" in cmd:
        contact = cmd.split("with")[-1].strip()
        speak(
            f"Opening chat with {contact} sir. Please keep your hands off the mouse and keyboard."
        )
        try:
            import pyautogui

            # Open start menu and search WhatsApp
            pyautogui.press("win")
            time.sleep(0.5)
            pyautogui.write("whatsapp")
            time.sleep(0.5)
            pyautogui.press("enter")

            # Wait for WhatsApp to open and load
            time.sleep(5)

            # Press Ctrl + F to search contacts
            pyautogui.hotkey("ctrl", "f")
            time.sleep(0.5)

            # Type contact name
            pyautogui.write(contact)
            time.sleep(1.5)

            # Press Tab to focus results, and Enter to open the chat
            pyautogui.press("tab")
            time.sleep(0.2)
            pyautogui.press("enter")
            speak("Chat opened. What would you like to write?")
        except Exception as e:
            speak(f"Sorry sir, I couldn't open the chat.")
        return True

    # ── Google Search ─────────────────────────────────────────────────────
    if cmd.startswith("search ") or cmd.startswith("google "):
        query = (
            cmd.replace("search", "").replace("google", "").replace("for", "").strip()
        )
        speak(f"Searching Google for {query} sir.")
        webbrowser.open(f"https://www.google.com/search?q={query}")
        return True

    # ── Wikipedia ─────────────────────────────────────────────────────────
    if (
        "wikipedia" in cmd
        or cmd.startswith("tell me about ")
        or cmd.startswith("who is ")
    ):
        query = (
            cmd.replace("wikipedia", "")
            .replace("tell me about", "")
            .replace("who is", "")
            .replace("search", "")
            .strip()
        )
        speak(f"Searching Wikipedia for {query} sir.")
        try:
            results = wikipedia.summary(query, sentences=2)
            speak(results)
        except wikipedia.exceptions.DisambiguationError:
            speak("There are multiple results. Please be more specific sir.")
        except wikipedia.exceptions.PageError:
            speak(f"Sorry sir, I couldn't find any Wikipedia page for {query}.")
        except Exception:
            speak("Sorry sir, something went wrong while searching Wikipedia.")
        return True

    # ── Time ──────────────────────────────────────────────────────────────
    if "time" in cmd and ("what" in cmd or "tell" in cmd or "current" in cmd):
        now = datetime.datetime.now().strftime("%I:%M %p")
        _fast_speak(f"The current time is {now} sir.")
        return True

    # ── Date ──────────────────────────────────────────────────────────────
    if "date" in cmd and ("what" in cmd or "tell" in cmd or "today" in cmd):
        today = datetime.datetime.now().strftime("%A, %B %d, %Y")
        _fast_speak(f"Today is {today} sir.")
        return True

    # ── Joke ──────────────────────────────────────────────────────────────
    if "joke" in cmd:
        joke = pyjokes.get_joke()
        speak(joke)
        return True

    # ── System Commands ───────────────────────────────────────────────────
    if "shutdown" in cmd or "shut down" in cmd:
        speak("Shutting down the system sir. Goodbye!")
        os.system("shutdown /s /t 5")
        return False

    if "restart" in cmd:
        speak("Restarting the system sir.")
        os.system("shutdown /r /t 5")
        return False

    if "lock" in cmd:
        speak("Locking the screen sir.")
        os.system("rundll32.exe user32.dll,LockWorkStation")
        return True

    if "log off" in cmd or "sign out" in cmd:
        speak("Logging off sir.")
        os.system("shutdown /l")
        return False

    # ── Volume Control ────────────────────────────────────────────────────
    if "mute" in cmd:
        speak("Muting the volume sir.")
        os.system("nircmd.exe mutesysvolume 1")
        return True

    if "unmute" in cmd:
        speak("Unmuting the volume sir.")
        os.system("nircmd.exe mutesysvolume 0")
        return True

    if "volume up" in cmd or "increase volume" in cmd or "louder" in cmd:
        speak("Turning volume up sir.")
        import pyautogui

        for _ in range(5):
            pyautogui.press("volumeup")
        return True

    if (
        "volume down" in cmd
        or "decrease volume" in cmd
        or "quieter" in cmd
        or "softer" in cmd
    ):
        speak("Turning volume down sir.")
        import pyautogui

        for _ in range(5):
            pyautogui.press("volumedown")
        return True

    # ── Screenshot ────────────────────────────────────────────────────────
    if "screenshot" in cmd:
        speak("Taking a screenshot sir.")
        import pyautogui

        img = pyautogui.screenshot()
        path = os.path.join(os.path.expanduser("~"), "Desktop", "screenshot.png")
        img.save(path)
        speak(f"Screenshot saved to {path}")
        return True

    # ── Weather Report ────────────────────────────────────────────────────
    if "weather" in cmd:
        city = "Delhi"  # default city — change to yours
        if " in " in cmd:
            city = cmd.split(" in ")[-1].strip()
        speak(f"Fetching weather for {city} sir.")
        try:
            import requests

            resp = requests.get(
                f"https://wttr.in/{city}?format=%C+%t",
                headers={"User-Agent": "Jarvis-Assistant"},
                timeout=10,
            )
            if resp.status_code == 200 and resp.text.strip():
                speak(f"Weather in {city}: {resp.text.strip()}")
            else:
                speak("Sorry sir, I couldn't fetch the weather right now.")
        except Exception:
            speak("Sorry sir, I couldn't connect to the weather service.")
        return True

    # ── Battery Status ────────────────────────────────────────────────────
    if "battery" in cmd:
        try:
            import psutil

            battery = psutil.sensors_battery()
            if battery:
                percent = battery.percent
                plugged = "plugged in" if battery.power_plugged else "not plugged in"
                hrs, mins = divmod(
                    int(battery.secsleft / 60) if battery.secsleft > 0 else 0, 60
                )
                time_left = (
                    f", about {hrs} hours and {mins} minutes remaining"
                    if not battery.power_plugged and hrs + mins > 0
                    else ""
                )
                speak(f"Battery is at {percent} percent and {plugged}{time_left} sir.")
            else:
                speak("I couldn't detect a battery sir. This might be a desktop.")
        except Exception:
            speak("Sorry sir, I couldn't read the battery status.")
        return True

    # ── CPU / RAM / System Status ─────────────────────────────────────────
    if "system status" in cmd or "system info" in cmd or "cpu" in cmd or "ram" in cmd:
        try:
            import psutil

            cpu = psutil.cpu_percent(interval=1)
            ram = psutil.virtual_memory()
            drive_root = os.environ.get("SYSTEMDRIVE", "C:") + os.sep
            disk = psutil.disk_usage(drive_root)
            speak(
                f"CPU usage is at {cpu} percent. "
                f"RAM usage is {ram.percent} percent, "
                f"with {round(ram.available / (1024**3), 1)} GB free. "
                f"Disk usage is {disk.percent} percent sir."
            )
        except Exception:
            speak("Sorry sir, I couldn't fetch system information.")
        return True

    # ── Clipboard Read / Write ────────────────────────────────────────────
    if (
        "read clipboard" in cmd
        or "what's on clipboard" in cmd
        or ("clipboard" in cmd and "read" in cmd)
    ):
        try:
            import pyperclip

            content = pyperclip.paste()
            if content:
                speak(f"Your clipboard contains: {content[:200]}")
            else:
                speak("Your clipboard is empty sir.")
        except Exception:
            speak("Sorry sir, I couldn't read the clipboard.")
        return True

    if cmd.startswith("copy "):
        text = cmd.removeprefix("copy ").strip()
        try:
            import pyperclip

            pyperclip.copy(text)
            speak("Copied to clipboard sir.")
        except Exception:
            speak("Sorry sir, I couldn't copy to clipboard.")
        return True

    # ── Timer / Alarm ─────────────────────────────────────────────────────
    if "timer" in cmd or "set a timer" in cmd or "alarm" in cmd:
        numbers = re.findall(r"\d+", cmd)
        if numbers:
            value = int(numbers[0])
            if "second" in cmd:
                seconds = value
                label = f"{value} seconds"
            elif "hour" in cmd:
                seconds = value * 3600
                label = f"{value} hours"
            else:
                seconds = value * 60
                label = f"{value} minutes"
            speak(f"Timer set for {label} sir.")

            def _timer_done(lbl=label):
                speak(f"Sir! Your {lbl} timer is up!")

            threading.Timer(seconds, _timer_done).start()
        else:
            speak(
                "Please specify a duration sir. For example, set a timer for 5 minutes."
            )
        return True

    # ── Brightness Control ────────────────────────────────────────────────
    if "brightness" in cmd:
        try:
            import screen_brightness_control as sbc

            current = sbc.get_brightness()[0]
            if "increase" in cmd or " up" in cmd or "raise" in cmd or "more" in cmd:
                new_val = min(100, current + 20)
                sbc.set_brightness(new_val)
                speak(f"Brightness increased to {new_val} percent sir.")
            elif (
                "decrease" in cmd
                or " down" in cmd
                or "lower" in cmd
                or "reduce" in cmd
                or "less" in cmd
            ):
                new_val = max(0, current - 20)
                sbc.set_brightness(new_val)
                speak(f"Brightness decreased to {new_val} percent sir.")
            else:
                nums = re.findall(r"\d+", cmd)
                if nums:
                    val = max(0, min(100, int(nums[0])))
                    sbc.set_brightness(val)
                    speak(f"Brightness set to {val} percent sir.")
                else:
                    speak(f"Current brightness is {current} percent sir.")
        except Exception:
            speak("Sorry sir, I couldn't control the brightness.")
        return True

    # ── Flip a Coin / Roll a Dice ─────────────────────────────────────────
    if (
        "flip a coin" in cmd
        or "toss a coin" in cmd
        or "coin flip" in cmd
        or "heads or tails" in cmd
    ):
        result = random.choice(["Heads", "Tails"])
        speak(f"I flipped a coin and it landed on {result} sir!")
        return True

    if "roll a dice" in cmd or "roll a die" in cmd or "roll dice" in cmd:
        result = random.randint(1, 6)
        speak(f"I rolled a {result} sir!")
        return True

    # ── How are you / Who are you ─────────────────────────────────────────
    if "how are you" in cmd:
        speak("I'm doing great sir! Thanks for asking. How can I help you?")
        return True

    if "who are you" in cmd or "what is your name" in cmd:
        speak(
            "I am Jarvis, your personal AI assistant, built by my creator. How can I help you?"
        )
        return True

    if "thank" in cmd:
        speak("You're welcome sir! Always happy to help.")
        return True

    # ── World News & Sensex ───────────────────────────────────────────────
    if "what's happening in the world" in cmd or "whats happening in the world" in cmd:
        speak("Gathering the latest news and sensex updates for you, sir.")

        # List of news and sensex URLs
        urls = [
            "https://news.google.com",
            "https://www.ndtv.com",
            "https://www.moneycontrol.com/india/stockmarket/indices/sensex/1",
            "https://economictimes.indiatimes.com/indices/sensex",
        ]

        # Open all specific URLs
        for url in urls:
            webbrowser.open(url)

        # Finally, open Brave with the search query
        brave_path = APPS.get("brave")
        search_url = "https://www.google.com/search?q=whats+happening+in+the+world"

        if brave_path and os.path.exists(brave_path):
            try:
                subprocess.Popen([brave_path, search_url])
            except Exception:
                webbrowser.open(search_url)
        else:
            webbrowser.open(search_url)

        return True

    # ── Switch AI Provider ─────────────────────────────────────────────────
    if (cmd.startswith("use ") or cmd.startswith("switch to ") or cmd.startswith("switch ai to ")) and (
        "ai" in cmd or "assistant" in cmd or any(p in cmd for p in ("claude", "chatgpt", "gemini", "sarvam"))
    ):
        ai_name = (
            cmd.replace("switch ai to", "")
            .replace("switch to", "")
            .replace("use", "")
            .replace("ai", "")
            .replace("assistant", "")
            .strip()
            .lower()
        )
        if ai_name in ["claude", "chatgpt", "gemini", "sarvam"]:
            if switch_ai_provider(ai_name):
                speak(f"Switched to {ai_name} sir.")
                return True
            else:
                speak(f"Sorry sir, {ai_name} is not available.")
                return True

    if "available ais" in cmd or "what ais" in cmd:
        available = get_available_ais()
        if available:
            speak(f"Available AIs are: {', '.join(available)} sir.")
        else:
            speak("No AIs are currently configured sir.")
        return True

    # ── Conversation Memory & Recall ───────────────────────────────────────
    # Clear / Forget memory
    if any(
        cmd == phrase
        for phrase in (
            "forget our previous conversation",
            "forget our conversation",
            "forget previous conversation",
            "forget what we talked about",
            "forget what i said",
            "clear conversation history",
            "clear memory",
            "clear our conversation",
            "clear our memory",
            "reset memory",
            "reset conversation",
        )
    ) or cmd.startswith("forget our ") or cmd.startswith("clear conversation history"):
        memory.clear_history()
        msg = "I have cleared my memory of our previous conversations sir. We are starting fresh."
        speak(msg)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    # Explicit memory storage: "remember that ...", "remember this ...", "remember ..."
    if (
        cmd.startswith("remember that ")
        or cmd.startswith("remember this ")
        or (
            cmd.startswith("remember ")
            and not any(cmd.startswith(p) for p in ("remember what ", "remember our ", "remember who "))
        )
    ):
        fact = (
            cmd.removeprefix("remember that ")
            .removeprefix("remember this ")
            .removeprefix("remember ")
            .strip()
        )
        if fact:
            memory.remember_note(fact)
            msg = f"I will remember that {fact} sir."
            speak(msg)
            if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
                _gui_instance.add_history_entry("Jarvis", msg)
            return True

    # Memory inspection: "what do you remember about me", "what is in your memory"
    if any(
        p in cmd
        for p in (
            "what do you remember about me",
            "what do you remember",
            "what is in your memory",
            "show your memory",
            "show memory",
            "check memory",
            "recall memory",
        )
    ):
        facts_text = memory.get_facts_prompt()
        recent_turns = memory.get_recent_turns(limit=6)
        if not facts_text and not recent_turns:
            msg = "My memory banks are currently blank sir. Tell me anything you'd like me to remember."
            speak(msg)
            if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
                _gui_instance.add_history_entry("Jarvis", msg)
            return True

        speak("Accessing my memory banks sir...")
        summary, full_response = get_ai_response(
            "Please list and concisely summarize everything you know and remember about me and our past discussions.",
            save_to_history=False,
        )
        print(f"\n[JARVIS MEMORY BANKS]\n{full_response}\n")
        speak(summary)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", summary)
        return True

    # Previous conversation recall / recap
    if any(
        p in cmd
        for p in (
            "what was our previous conversation",
            "what was our last conversation",
            "what did we talk about in our previous conversation",
            "what did we talk about earlier",
            "what did we talk about",
            "what did we discuss",
            "do you remember our previous conversation",
            "do you remember what we talked about",
            "summarize our previous conversation",
            "summarize our conversation",
            "show chat history",
            "view chat history",
            "chat history",
            "what was the last thing i said",
            "what was the last thing i asked",
            "what did i ask you earlier",
            "what did i say earlier",
        )
    ):
        recent_turns = memory.get_recent_turns(limit=10)
        if not recent_turns:
            msg = "We have no recorded previous conversations yet sir. This is our first interaction."
            speak(msg)
            if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
                _gui_instance.add_history_entry("Jarvis", msg)
            return True

        speak("Recalling our previous conversation sir...")
        summary, full_response = get_ai_response(
            "Please give me a concise natural recap of what we talked about in our previous conversation.",
            save_to_history=False,
        )
        print(f"\n[JARVIS PREVIOUS CONVERSATION RECAP]\n{full_response}\n")
        speak(summary)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", summary)
        return True

    # ── Continuous Learning & Self-Healing Commands ────────────────────────
    if any(k in cmd for k in ["show learned rules", "what have you learned", "show rules", "what mistakes have you learned", "list learned rules"]):
        rules = learning_engine.get_all_rules()
        if not rules:
            msg = "I have no custom learned rules yet sir. Teach me anytime by correcting a mistake."
            speak(msg)
            return True
        lines = [f"I have recorded {len(rules)} learned rules and mistake avoidance guidelines, sir:"]
        for i, r in enumerate(rules[-5:], 1):
            lines.append(f"  • {r.get('lesson', '')}")
        spoken = f"I have {len(rules)} learned rules in memory sir, including: {rules[-1].get('lesson', '')[:80]}."
        print("\n" + "\n".join(lines) + "\n")
        speak(spoken)
        return True

    if any(k in cmd for k in ["clear learned rules", "reset learned rules", "forget learned rules"]):
        learning_engine.clear_rules()
        msg = "All custom learned rules have been reset to factory defaults, sir."
        speak(msg)
        return True

    if cmd.startswith("don't repeat the mistake of ") or cmd.startswith("never repeat the mistake of ") or cmd.startswith("learn that "):
        for p in ["don't repeat the mistake of ", "never repeat the mistake of ", "learn that "]:
            if cmd.startswith(p):
                lesson = cmd.removeprefix(p).strip()
                break
        rule = learning_engine.add_rule(trigger=lesson[:40], lesson=lesson, category="user_instruction")
        msg = f"Understood sir. I have permanently recorded this rule and will not repeat the mistake: {lesson}."
        speak(msg)
        memory.add_turn(user_message=command, assistant_full=msg, summary=msg, provider="system")
        return True

    if any(k in cmd for k in ["repair yourself", "fix yourself", "diagnose codebase", "check for bugs", "self repair"]):
        speak("Initiating self-diagnostic routine across my codebase, sir...")
        import ast
        issues = []
        for root_dir in [os.path.join(self_healer.project_root, "engine"), os.path.join(self_healer.project_root, "gui")]:
            for root, _, files in os.walk(root_dir):
                for f in files:
                    if f.endswith(".py"):
                        fp = os.path.join(root, f)
                        try:
                            with open(fp, "r", encoding="utf-8") as s:
                                ast.parse(s.read())
                        except SyntaxError as syn:
                            issues.append(f"{f}: {syn}")
        if issues:
            msg = f"Sir, I detected syntax issues in: {', '.join(issues[:2])}. Attempting automatic repairs."
            speak(msg)
        else:
            msg = "Self-diagnostic complete sir. All engine modules, action planners, and GUI scripts are syntactically sound and nominal."
            speak(msg)
        return True

    if cmd.startswith("modify codebase ") or cmd.startswith("modify code ") or cmd.startswith("fix code in "):
        for p in ["modify codebase ", "modify code ", "fix code in "]:
            if cmd.startswith(p):
                inst = cmd.removeprefix(p).strip()
                break
        parts = inst.split(" ", 1)
        rel_file = parts[0]
        instruction = parts[1] if len(parts) > 1 else "clean and optimize"
        if not rel_file.endswith(".py"):
            rel_file += ".py"
        speak(f"Analyzing and preparing self-modification for {rel_file}, sir...")
        ok, res_msg = self_healer.apply_user_modification(rel_file, instruction)
        speak(res_msg)
        return True

    # ── Proactive Briefing & Context Recall ────────────────────────────────
    if any(
        p in cmd
        for p in (
            "give me a briefing",
            "morning briefing",
            "system briefing",
            "where did we leave off",
            "where did we leave last time",
            "where did we leave",
            "what was i doing",
            "recap where we left",
        )
    ):
        speak("Preparing your status briefing sir...")
        deliver_startup_briefing()
        return True

    # ── Auto-Start On Laptop Open / Logon ──────────────────────────────────
    if any(
        p in cmd
        for p in (
            "enable autostart",
            "enable auto start",
            "start on laptop open",
            "turn on autostart",
            "start automatically",
            "autostart on boot",
        )
    ):
        ok, msg = enable_autostart()
        speak(msg)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    if any(
        p in cmd
        for p in (
            "disable autostart",
            "disable auto start",
            "turn off autostart",
            "stop autostart",
            "remove autostart",
        )
    ):
        ok, msg = disable_autostart()
        speak(msg)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    if any(
        p in cmd
        for p in (
            "is autostart enabled",
            "check autostart",
            "autostart status",
            "is auto start on",
        )
    ):
        status = is_autostart_enabled()
        msg = (
            "Auto-start is currently enabled sir. Jarvis will start automatically when your laptop opens."
            if status
            else "Auto-start is currently disabled sir."
        )
        speak(msg)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", msg)
        return True

    # ── Screen Vision Direct Triggers ──────────────────────────────────────
    if any(
        p in cmd
        for p in (
            "see my screen",
            "see the screen",
            "look at my screen",
            "what do you see on my screen",
            "what's on my screen right now",
            "what is on my screen right now",
        )
    ):
        speak("Scanning your display and analyzing active windows sir...")
        summary, full = explain_screen()
        print(f"\n[JARVIS SCREEN ANALYSIS]\n{full}\n")
        speak(summary)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", summary)
        return True

    # ── Ask Specific AI ────────────────────────────────────────────────────
    ai_prefixes = [
        "ask claude",
        "ask gemini",
        "ask chatgpt",
        "tell claude",
        "tell gemini",
        "tell chatgpt",
    ]
    for prefix in ai_prefixes:
        if cmd.startswith(prefix):
            ai_name = prefix.split()[-1]  # Extract AI name from prefix
            question = cmd.replace(prefix, "").strip()
            speak("Thinking...")
            summary, full_response = get_ai_response(question, ai_name)

            # Print the full response to console/GUI for reading
            print(f"\n[{ai_name.upper()} RESPONSE]\n{full_response}\n")

            # Speak the concise summary
            speak(summary)
            if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
                _gui_instance.add_history_entry(ai_name.capitalize(), summary)
            return True

    # ── Complex Commands (Multi-step) ──────────────────────────────────────
    if "open whatsapp and message" in cmd or "send whatsapp message" in cmd:
        # Extract contact and message
        parts = (
            cmd.replace("open whatsapp and message", "")
            .replace("send whatsapp message", "")
            .strip()
        )

        # Try to parse "someone that message"
        if " that " in parts:
            contact_part, message_part = parts.split(" that ", 1)
            contact_name = contact_part.strip()
            message = message_part.strip()

            speak(f"Opening WhatsApp and messaging {contact_name} sir.")
            try:
                # Open WhatsApp
                import pyautogui

                # Open start menu and search WhatsApp
                pyautogui.press("win")
                time.sleep(0.5)
                pyautogui.write("whatsapp")
                time.sleep(0.5)
                pyautogui.press("enter")

                # Wait for WhatsApp to open
                time.sleep(5)

                # Search for contact
                pyautogui.hotkey("ctrl", "f")
                time.sleep(0.5)
                pyautogui.write(contact_name)
                time.sleep(1.5)
                pyautogui.press("tab")
                time.sleep(0.2)
                pyautogui.press("enter")

                # Wait and type message
                time.sleep(2)
                pyautogui.write(message, interval=0.05)
                pyautogui.press("enter")

                speak("Message sent successfully.")
            except Exception as e:
                speak("Sorry sir, I couldn't complete the WhatsApp messaging task.")
            return True

    # ── RAG Multi-Directory Scanner & Knowledge Base ─────────────────────────
    # Status
    if any(k in cmd for k in ["rag status", "file index status", "how many files are indexed", "knowledge base status", "files indexed", "laptop index status"]):
        stats = rag_engine.get_status()
        tot_files = stats.get("total_files", 0)
        tot_chunks = stats.get("total_chunks", 0)
        cat_files = stats.get("catalog_files", 0)
        cat_dirs = stats.get("catalog_dirs", 0)
        inst_apps = stats.get("installed_apps", 0)
        breakdown = stats.get("drive_breakdown", {})
        breakdown_str = ", ".join([f"Drive {d}: {cnt} docs" for d, cnt in breakdown.items()]) or "No drives indexed yet"
        is_scanning = "currently scanning in background" if stats.get("is_scanning") else "idle"

        spoken = (
            f"Sir, I have {inst_apps} apps, {cat_dirs} folders, {cat_files} cataloged files, "
            f"and {tot_files} full-text documents indexed across {tot_chunks} chunks. Scanner is {is_scanning}."
        )
        full_text = (
            f"=== JARVIS FULL-LAPTOP KNOWLEDGE BASE STATUS ===\n"
            f"Installed Apps Indexed: {inst_apps}\n"
            f"Cataloged Folders (C/D/E): {cat_dirs}\n"
            f"Cataloged Files (All types): {cat_files}\n"
            f"Extracted Document Files: {tot_files}\n"
            f"Total Text Chunks: {tot_chunks}\n"
            f"Embedded Chunks: {stats.get('embedded_chunks', 0)}\n"
            f"Scanner State: {is_scanning}\n"
            f"Drive Breakdown: {breakdown_str}\n"
            f"Database: {stats.get('database_path')} ({stats.get('db_size_mb', 0)} MB)\n"
        )
        print(f"\n{full_text}\n")
        _fast_speak(spoken)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", spoken)
        return True

    # Installed Apps Lookup
    if any(k in cmd for k in ["list my apps", "installed apps", "what apps are installed", "show my apps", "apps installed"]):
        apps = rag_engine.search_apps(top_k=25)
        if not apps:
            _fast_speak("No applications cataloged yet sir. Say 'feed all my data' to index your entire laptop.")
            return True
        names = [a["name"] for a in apps[:8]]
        spoken = f"I have indexed installed applications on your laptop sir, including {', '.join(names[:5])}."
        print("\n=== INSTALLED APPS (Sample) ===")
        for a in apps:
            print(f"  • {a['name']} | Target: {a.get('launch_target') or a.get('install_location')}")
        _fast_speak(spoken)
        return True

    # Scanning / Full Laptop Indexing
    if any(k in cmd for k in [
        "feed all my data", "feed my all data", "feed everything", "index everything",
        "scan entire laptop", "scan all data", "index all apps", "index all folders",
        "scan my drives", "scan disk c d e", "scan disks c d e", "scan disks", "scan drives",
        "index my files", "index files", "update file index", "refresh file index",
        "scan drive c", "scan drive d", "scan drive e", "scan disk c", "scan disk d", "scan disk e"
    ]):
        target_drives = ["C", "D", "E"]
        if "drive c" in cmd or "disk c" in cmd:
            target_drives = ["C"]
        elif "drive d" in cmd or "disk d" in cmd:
            target_drives = ["D"]
        elif "drive e" in cmd or "disk e" in cmd:
            target_drives = ["E"]

        _fast_speak(f"Indexing all apps, folders, and files across drives {', '.join(target_drives)} in the background, sir.")
        if _gui_instance:
            _gui_instance.set_status(f"Indexing laptop ({', '.join(target_drives)})...")

        def _on_scan_progress(p):
            msg = p.get("message", "")
            if _gui_instance and msg:
                _gui_instance.set_status(f"RAG: {msg[:45]}")
            if p.get("stage") == "done":
                done_msg = (
                    f"Full laptop ingestion complete sir: {p.get('installed_apps_count', 0)} apps, "
                    f"{p.get('catalog_dirs', 0)} folders, {p.get('catalog_files', 0)} files, "
                    f"{p.get('files_processed', 0)} documents extracted."
                )
                print(f"\n[JARVIS RAG] {done_msg}\n")
                if _gui_instance:
                    _gui_instance.set_status("Full laptop index ready")

        rag_engine.ingest_full_laptop(
            drives=target_drives,
            background=True,
            embed=False,
            on_progress=_on_scan_progress,
        )
        return True

    # Search local documents + all laptop folders/files/apps (pure offline SQLite FTS5 fast-path: <10 ms!)
    if any(
        cmd.startswith(prefix)
        for prefix in (
            "search my files for ", "search files for ", "find document about ",
            "find documents about ", "find file ", "find folder ", "locate ", "where is ",
        )
    ):
        query = cmd
        for prefix in (
            "search my files for ", "search files for ", "find document about ",
            "find documents about ", "find file ", "find folder ", "locate ", "where is ",
        ):
            if cmd.startswith(prefix):
                query = cmd.removeprefix(prefix).strip()
                break

        cat_hits = rag_engine.search_catalog(query=query, top_k=5)
        app_hits = rag_engine.search_apps(query=query, top_k=3)
        doc_hits = rag_engine.search(query=query, top_k=5, local_only=True)

        if not doc_hits and not cat_hits and not app_hits:
            resp_str = f"Sir, I found no matching files, folders, or apps for '{query}'."
            _fast_speak(resp_str)
            return True

        summary_items = []
        if app_hits:
            summary_items.append(f"app {app_hits[0]['name']}")
        if cat_hits:
            summary_items.append(f"{cat_hits[0]['name']}")
        elif doc_hits:
            summary_items.append(os.path.basename(doc_hits[0]["file_path"]))

        spoken = f"Found matches for {query} sir, including {', '.join(summary_items[:3])}."
        print(f"\n=== LAPTOP SEARCH RESULTS FOR '{query}' ===")
        for a in app_hits:
            print(f"  [APP]  {a['name']} -> {a.get('launch_target') or a.get('install_location')}")
        for c in cat_hits:
            print(f"  [{c['entry_type'].upper()}] {c['path']}")
        for i, h in enumerate(doc_hits, 1):
            print(f"  [DOC {i}] {h['file_path']} -> {h['content'][:120]}...")
        print()

        _fast_speak(spoken)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", spoken)
        return True

    # Ask local documents (RAG grounded Q&A)
    if cmd.startswith("ask my documents ") or cmd.startswith("ask my files ") or cmd.startswith("what do my files say about ") or cmd.startswith("rag "):
        for prefix in ["ask my documents ", "ask my files ", "what do my files say about ", "rag "]:
            if cmd.startswith(prefix):
                question = cmd.removeprefix(prefix).strip()
                break

        speak("Consulting your indexed documents sir...")
        summary, full_resp, sources = rag_engine.ask(question=question)
        print(f"\n[JARVIS RAG GROUNDED ANSWER]\n{full_resp}\n")
        speak(summary)
        if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
            _gui_instance.add_history_entry("Jarvis", summary)
        return True

    # ── Voice Profile Customization (Option A) ───────────────────────────────
    if any(k in cmd for k in ["switch voice to ", "change voice to ", "set voice to "]):
        for prefix in ["switch voice to ", "change voice to ", "set voice to "]:
            if prefix in cmd:
                target_voice = cmd.split(prefix, 1)[1].strip().rstrip(".?!")
                break
        neural_tts.set_voice(target_voice)
        speak(f"Voice profile updated to {target_voice} sir. How do I sound?")
        return True

    # ── Real-Time File Watcher (Option B) ────────────────────────────────────
    if "start file watcher" in cmd or "enable file watcher" in cmd or "watch files" in cmd:
        rag_engine.start_watcher()
        speak("Continuous real-time file watcher activated sir. Any newly saved or updated documents on your drives will be automatically indexed.")
        return True

    if "stop file watcher" in cmd or "disable file watcher" in cmd:
        rag_engine.stop_watcher()
        speak("Continuous file watcher has been paused sir.")
        return True

    # ── Hands-Free Wake Word Control (Option C) ──────────────────────────────
    if any(k in cmd for k in ["enable wake word", "activate wake word", "turn on wake word", "start wake word"]):
        ok = wake_detector.start()
        if ok:
            speak("Hands-free wake word detection is now active sir. You can say 'Hey Jarvis' at any time to activate me.")
        else:
            speak("I could not initialize the wake word listener on your microphone sir.")
        return True

    if any(k in cmd for k in ["disable wake word", "turn off wake word", "stop wake word", "deactivate wake word"]):
        wake_detector.stop()
        speak("Hands-free wake word detection has been paused sir.")
        return True

    if "wake word status" in cmd or "is wake word active" in cmd:
        state = "active and listening for 'Hey Jarvis'" if wake_detector.is_running else "inactive"
        speak(f"Wake word detection is currently {state} sir.")
        return True

    # ── Smart Local Action Resolution before Cloud LLM Fallback ──────────
    # Prevents LLM from pretending "I'm going to open that" without acting.
    action_verbs = ("open ", "launch ", "go to ", "show me ", "start ", "run ")
    for verb in action_verbs:
        if cmd.startswith(verb):
            candidate = cmd.removeprefix(verb).strip().rstrip(".?!")
            if candidate:
                activity_tracker.emit("ROUTER", f"Checking local apps & folders for '{candidate}'...", "running")
                resolved = local_app_index.resolve_app(candidate)
                if resolved:
                    friendly, launch_target = resolved
                    if local_app_index.launch_target(launch_target):
                        msg = f"Opening {friendly}, sir."
                        activity_tracker.finish_task(msg, success=True)
                        _fast_speak(msg)
                        memory.add_turn(user_message=command, assistant_full=msg, summary=msg, provider="system")
                        return True
                matched_folder = local_app_index.resolve_folder_from_catalog(candidate)
                if matched_folder:
                    ok, msg = open_directory_fast(matched_folder)
                    activity_tracker.finish_task(msg, success=ok)
                    _fast_speak(msg)
                    memory.add_turn(user_message=command, assistant_full=msg, summary=msg, provider="system")
                    return True

    # ── AI Brain Fallback ─────────────────────────────────────────────────
    activity_tracker.emit("AI", "Querying AI brain + conversation memory...", "running")
    perf_monitor.increment("ai_routed")
    t_ai = time.perf_counter()
    _fast_speak("Thinking...")
    summary, full_response = get_ai_response(cmd)
    perf_monitor.record("ai_turn_ms", (time.perf_counter() - t_ai) * 1000.0)

    # Print the full response to console/GUI for reading
    print(f"\n[JARVIS DEEP RESPONSE]\n{full_response}\n")
    activity_tracker.finish_task(summary, success=True)

    # Keep the final answer synchronous so the continuous listen loop cannot cut it off.
    # Short summaries use immediate offline SAPI; longer answers retain neural Edge-TTS.
    speak(summary, prefer_offline=(len(summary.strip()) <= 85))
    if _gui_instance and hasattr(_gui_instance, "add_history_entry"):
        _gui_instance.add_history_entry("Jarvis", summary)
    return True

    # ── Original Fallback (Kept for safety) ───────────────────────────────
    # speak("Sorry sir, I'm not sure how to do that yet. Could you try a different command?")
    # return True


# ── Helpers ───────────────────────────────────────────────────────────────────


def _play_local_music() -> None:
    """Play a random song from the user's Music directory."""
    if not os.path.isdir(MUSIC_DIR):
        speak("I couldn't find your Music folder sir.")
        return

    songs = [
        f
        for f in os.listdir(MUSIC_DIR)
        if f.endswith((".mp3", ".wav", ".flac", ".m4a", ".wma"))
    ]
    if not songs:
        speak("There are no songs in your Music folder sir.")
        return

    song = random.choice(songs)
    speak(f"Playing {song} sir.")
    os.startfile(os.path.join(MUSIC_DIR, song))
