"""Jarvis System Diagnostics — tests all components without microphone/speaker."""

import os
import sys
import datetime
import random

from dotenv import load_dotenv
load_dotenv()


def main():
    print("=" * 55)
    print("   J.A.R.V.I.S  —  SYSTEM DIAGNOSTICS")
    print("=" * 55)

    # ── 1. API Key Status ─────────────────────────────────
    print("\n[1] API KEY STATUS:")
    keys = {
        "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY"),
        "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
        "ANTHROPIC_API_KEY": os.getenv("ANTHROPIC_API_KEY"),
    }
    for name, val in keys.items():
        if val and not val.startswith("your_"):
            print(f"  OK      {name} = {val[:15]}...")
        else:
            print(f"  MISSING {name}")

    # ── 2. Test AI Connections ────────────────────────────
    print("\n[2] TESTING AI CONNECTIONS:")
    try:
        from engine.brain import get_ai_response, get_available_ais

        available = get_available_ais()
        print(f"  Available AIs: {available}")

        # Test Gemini
        if "gemini" in available:
            print("  Testing Gemini...")
            summary, full = get_ai_response("Say hello in one short sentence.", "gemini")
            print(f"  Gemini says: {summary[:150]}")
            print("  GEMINI: PASS")
        else:
            print("  GEMINI: NOT CONFIGURED")

        # Test ChatGPT
        if "chatgpt" in available:
            print("  Testing ChatGPT...")
            summary, full = get_ai_response("Say hello in one short sentence.", "chatgpt")
            print(f"  ChatGPT says: {summary[:150]}")
            print("  CHATGPT: PASS")
        else:
            print("  CHATGPT: NOT CONFIGURED")

        # Test Claude
        if "claude" in available:
            print("  Testing Claude...")
            summary, full = get_ai_response("Say hello in one short sentence.", "claude")
            print(f"  Claude says: {summary[:150]}")
            print("  CLAUDE: PASS")
        else:
            print("  CLAUDE: NOT CONFIGURED")

    except Exception as e:
        print(f"  AI TEST FAILED: {e}")

    # ── 3. Test Basic Commands ────────────────────────────
    print("\n[3] TESTING COMMANDS (no audio):")

    now = datetime.datetime.now().strftime("%I:%M %p")
    print(f"  Time:      {now}")

    today = datetime.datetime.now().strftime("%A, %B %d, %Y")
    print(f"  Date:      {today}")

    try:
        import pyjokes
        joke = pyjokes.get_joke()
        print(f"  Joke:      {joke}")
    except Exception as e:
        print(f"  Joke:      FAILED ({e})")

    coin = random.choice(["Heads", "Tails"])
    print(f"  Coin flip: {coin}")

    dice = random.randint(1, 6)
    print(f"  Dice roll: {dice}")

    # ── 4. System Info ────────────────────────────────────
    print("\n[4] SYSTEM INFO:")
    try:
        import psutil

        cpu = psutil.cpu_percent(interval=1)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage(os.environ.get("SYSTEMDRIVE", "C:") + os.sep)
        print(f"  CPU:     {cpu}%")
        print(f"  RAM:     {ram.percent}% ({round(ram.available / (1024**3), 1)} GB free)")
        print(f"  Disk:    {disk.percent}% used")

        battery = psutil.sensors_battery()
        if battery:
            plug = "Plugged in" if battery.power_plugged else "On battery"
            print(f"  Battery: {battery.percent}% ({plug})")
        else:
            print("  Battery: N/A (desktop)")
    except Exception as e:
        print(f"  System info error: {e}")

    # ── 5. Speech Engine ──────────────────────────────────
    print("\n[5] SPEECH ENGINE:")
    try:
        import pyttsx3
        engine = pyttsx3.init()
        print(f"  TTS Engine: OK (pyttsx3)")
        voices = engine.getProperty("voices")
        print(f"  Voices available: {len(voices)}")
        engine.stop()
    except Exception as e:
        print(f"  TTS Engine: FAILED ({e})")

    try:
        import speech_recognition as sr
        rec = sr.Recognizer()
        print(f"  Speech Recognition: OK (speech_recognition)")
    except Exception as e:
        print(f"  Speech Recognition: FAILED ({e})")

    # ── 6. Advanced Capabilities ─────────────────────────
    print("\n[6] ADVANCED CAPABILITIES:")
    try:
        from engine.screen import capture_screen
        img = capture_screen()
        print(f"  Screen Intelligence: OK (Display frame {img.size})")
    except Exception as e:
        print(f"  Screen Intelligence: FAILED ({e})")

    try:
        import engine.writer
        print("  Auto-Writer & Dictation: OK")
    except Exception as e:
        print(f"  Auto-Writer: FAILED ({e})")

    try:
        from engine.mailer import draft_invoice_email, find_recent_invoice
        sub, _ = draft_invoice_email("Test Client", "Diagnostic Invoice #001")
        recent = find_recent_invoice()
        attach_info = f"Found: {os.path.basename(recent)}" if recent else "None detected"
        print(f"  Email & Invoicing: OK (Recent Invoice: {attach_info})")
    except Exception as e:
        print(f"  Email & Invoicing: FAILED ({e})")

    print("\n" + "=" * 55)
    print("   ALL DIAGNOSTICS COMPLETE")
    print("=" * 55)


if __name__ == "__main__":
    main()
