"""
Jarvis Auto-Writer & Dictation Engine
Handles automatic typing, pasting, AI-assisted message composition,
and messaging people across active applications or messaging clients.
"""

import time
import pyautogui
import pyperclip

from .brain import get_ai_response
from .speech import speak


def type_text(text: str, instant: bool = True) -> bool:
    """
    Types or pastes text directly into whichever application or field has active focus.
    Using clipboard paste ensures full unicode, emojis, newlines, and punctuation support.
    """
    if not text:
        return False

    try:
        if instant:
            # Save existing clipboard content
            old_clip = pyperclip.paste()
            pyperclip.copy(text)
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.05)
            # Restore previous clipboard after a brief delay
            # (or leave it so the user can re-paste)
        else:
            pyautogui.write(text, interval=0.03)
        return True
    except Exception as e:
        print(f"[Jarvis-Writer Error] {e}")
        return False


def compose_and_type(prompt: str) -> str:
    """
    Uses Gemini AI to compose a polished text, email response, or message,
    and types it directly into the focused window.
    """
    ai_prompt = (
        "Write ONLY the exact message requested below. Do NOT include quotes, "
        "preamble, conversational filler, or explanations—output only the text to be typed.\n\n"
        f"Request: {prompt}"
    )
    summary, full_response = get_ai_response(ai_prompt)
    content_to_type = full_response.strip()

    # Clean any accidental outer quotes
    if content_to_type.startswith('"') and content_to_type.endswith('"'):
        content_to_type = content_to_type[1:-1]

    type_text(content_to_type, instant=True)
    return content_to_type


def send_whatsapp_message(contact_name: str, message: str, auto_send: bool = True) -> bool:
    """
    Opens WhatsApp desktop or web, searches for the contact, and types/sends the message.
    """
    try:
        # Open start menu and search WhatsApp
        pyautogui.press("win")
        time.sleep(0.5)
        pyautogui.write("whatsapp")
        time.sleep(0.5)
        pyautogui.press("enter")

        # Wait for WhatsApp to open
        time.sleep(3.5)

        # Search for contact
        pyautogui.hotkey("ctrl", "f")
        time.sleep(0.4)
        pyperclip.copy(contact_name)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(1.2)
        pyautogui.press("enter")
        time.sleep(1.0)

        # Paste message into chat box
        pyperclip.copy(message)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.3)

        if auto_send:
            pyautogui.press("enter")
        return True
    except Exception as e:
        print(f"[WhatsApp Writer Error] {e}")
        return False
