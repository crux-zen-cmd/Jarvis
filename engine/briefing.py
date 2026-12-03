"""
Jarvis Proactive Startup Briefing & Visual Awareness Engine
Inspects previous conversation memory, analyzes current screen and running applications,
and delivers an intelligent proactive voice briefing when the laptop opens or Jarvis starts.
"""

from __future__ import annotations
import os
import datetime
import psutil
from typing import Optional, Any

from .memory import memory
from .brain import get_ai_response
from .speech import speak

try:
    from .automation.observation import get_active_window_info, observe_screen
except ImportError:
    get_active_window_info = None
    observe_screen = None


# Friendly names for common Windows user applications
KNOWN_APPS: dict[str, str] = {
    "code.exe": "Visual Studio Code",
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Firefox",
    "brave.exe": "Brave Browser",
    "whatsapp.exe": "WhatsApp",
    "spotify.exe": "Spotify",
    "notepad.exe": "Notepad",
    "winword.exe": "Microsoft Word",
    "excel.exe": "Microsoft Excel",
    "powerpnt.exe": "Microsoft PowerPoint",
    "explorer.exe": "File Explorer",
    "slack.exe": "Slack",
    "discord.exe": "Discord",
    "pycharm64.exe": "PyCharm",
    "sublime_text.exe": "Sublime Text",
    "cmd.exe": "Command Prompt",
    "windowsterminal.exe": "Windows Terminal",
}


def get_screen_summary() -> dict[str, Any]:
    """
    Inspect the user's active screen and identify open user applications.
    Returns active window title, process name, and list of open friendly applications.
    """
    active_title = ""
    active_process = "Unknown"

    if get_active_window_info is not None:
        try:
            info = get_active_window_info()
            active_title = info.get("title", "").strip()
            active_process = info.get("process_name", "Unknown")
        except Exception:
            pass

    # Scan running processes for user applications
    running_apps = []
    try:
        proc_names = set()
        for p in psutil.process_iter(["name"]):
            name = p.info.get("name")
            if name:
                proc_names.add(name.lower())

        for proc_exe, friendly in KNOWN_APPS.items():
            if proc_exe in proc_names and friendly not in running_apps:
                running_apps.append(friendly)
    except Exception:
        pass

    return {
        "active_window": active_title,
        "active_process": active_process,
        "open_apps": running_apps,
    }


def generate_startup_briefing(use_vision: bool = False) -> tuple[str, str]:
    """
    Formulates a proactive, personalized briefing for when the user boots up
    or opens their laptop.
    Returns tuple of (spoken_summary, full_briefing).
    """
    # 1. Time-aware greeting
    hour = datetime.datetime.now().hour
    if hour < 12:
        time_greeting = "Good morning"
    elif hour < 17:
        time_greeting = "Good afternoon"
    elif hour < 21:
        time_greeting = "Good evening"
    else:
        time_greeting = "Hello"

    # User address
    user_name = memory.facts.get("user_name", "sir")

    # 2. Screen observation
    screen_ctx = get_screen_summary()
    active_win = screen_ctx.get("active_window", "")
    open_apps = screen_ctx.get("open_apps", [])

    # 3. Memory & previous session recall
    recent_history = memory.get_history_text(limit=4)
    facts_prompt = memory.get_facts_prompt()
    prev_summary = memory.get_previous_session_summary(max_turns=3)

    # 4. Formulate prompt for AI Brain
    prompt = (
        "You are Jarvis, an advanced AI personal assistant for Windows.\n"
        "The user has just opened their laptop and powered you up.\n"
        f"Time greeting: {time_greeting}.\n"
        f"User name / salutation: {user_name}.\n\n"
        f"Previous Conversation Memory:\n{recent_history or 'None (this is our first conversation)'}\n\n"
        f"Remembered Facts / Notes:\n{facts_prompt or 'None'}\n\n"
        f"Current Screen & Desktop Observation:\n"
        f"- Foreground Window: {active_win or 'Desktop'}\n"
        f"- Running Applications: {', '.join(open_apps) if open_apps else 'Desktop'}\n\n"
        "Generate a warm, natural, and proactive spoken briefing (2 to 3 sentences maximum) for voice output:\n"
        "1. Greet the user naturally based on the time of day and user name.\n"
        "2. Concisely remind them where we left off last time or what was previously discussed.\n"
        "3. Acknowledge what is currently open or visible on their screen.\n"
        "4. Ask them what they would like to do or work on now.\n\n"
        "Format your answer as:\n"
        "Summary: [1-2 concise spoken sentences for voice output]\n"
        "Full: [Detailed welcoming status briefing]"
    )

    summary, full_response = get_ai_response(prompt, save_to_history=False)

    # 5. Local fallback if AI query is offline or encountered error
    if "encountered an error" in summary or not summary.strip():
        recap_part = ""
        recent_turns = memory.get_recent_turns(limit=2)
        if recent_turns:
            last_turn = recent_turns[-1].get("user", "")
            recap_part = f"Last time we left off discussing {last_turn[:40]}. "

        app_part = ""
        if open_apps:
            app_part = f"I see {', '.join(open_apps[:2])} is open on your screen. "
        elif active_win:
            app_part = f"I see '{active_win}' is active on your display. "

        summary = f"{time_greeting} {user_name}! {recap_part}{app_part}What would you like to work on today?"
        full_response = summary

    return summary, full_response


def deliver_startup_briefing() -> str:
    """
    Executes the proactive startup briefing:
    Generates briefing, speaks it aloud, posts to GUI log, and registers in memory.
    """
    summary, full = generate_startup_briefing()
    print(f"\n[JARVIS STARTUP BRIEFING]\n{full}\n")

    # Speak the proactive greeting
    speak(summary)

    # Log to conversation memory as a session boot milestone
    try:
        memory.add_turn(
            user_message="[Laptop Opened / System Boot]",
            assistant_full=full,
            summary=summary,
            provider="briefing",
        )
    except Exception:
        pass

    return summary
