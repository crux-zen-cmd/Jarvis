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

from .speech import speak
from .brain import get_ai_response, switch_ai_provider, get_available_ais
from .screen import read_screen, read_invoice_on_screen, explain_screen, capture_screen
from .writer import type_text, compose_and_type, send_whatsapp_message
from .mailer import dispatch_invoice_email, send_email_smtp, open_email_web, find_recent_invoice, EMAIL_USER, EMAIL_PASSWORD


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
    "spotify": r"C:\Users\{user}\AppData\Roaming\Spotify\Spotify.exe",
    "vlc": r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    "brave": r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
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


def process_command(command: str) -> bool:
    """
    Parse *command* and execute the matching action.

    Returns ``False`` if the user wants to quit, ``True`` otherwise.
    """
    if command is None:
        return True

    cmd = command.lower().strip()

    # ── Exit / Stop ───────────────────────────────────────────────────────
    if cmd in (
        "stop",
        "exit",
        "quit",
        "goodbye",
        "bye",
        "go to sleep",
        "shut up",
        "stop listening",
    ):
        speak("Goodbye sir! Have a great day.")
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
        cmd.startswith("write text ")
        or cmd.startswith("type text ")
        or cmd.startswith("type ")
        or cmd.startswith("write ")
    ) and not cmd.startswith("open "):
        prefix = ""
        for p in ["write text ", "type text ", "type ", "write "]:
            if cmd.startswith(p):
                prefix = p
                break
        content = cmd.removeprefix(prefix).strip()
        if content:
            # Check if user wants AI to generate content (e.g., "type a resignation letter", "write a thank you note")
            if any(k in content for k in ["email", "message", "letter", "reply", "excuse", "apology", "invitation", "invoice", "poem", "essay"]):
                speak("Composing and typing it for you sir...")
                composed = compose_and_type(content)
                speak("Done! The composed text has been typed into your active window.")
            else:
                speak("Typing now sir.")
                type_text(content)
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

    # ── Open Application ──────────────────────────────────────────────────
    if cmd.startswith("open "):
        target = cmd.removeprefix("open ").strip()

        # Check local apps first
        for name, path in APPS.items():
            if name == target or name in target:
                try:
                    os.startfile(path)
                    speak(f"Opening {name} sir.")
                    return True
                except FileNotFoundError:
                    # If hardcoded path fails, let it fall over to the PyAutoGUI search!
                    pass

        # Then check websites
        for name, url in WEBSITES.items():
            if name == target or name in target:
                speak(f"Opening {name} sir.")
                webbrowser.open(url)
                return True

        # Fallback — use pyautogui to open start menu and search
        speak(f"Trying to open {target} using Start menu sir.")
        try:
            import pyautogui
            import time

            pyautogui.press("win")
            time.sleep(1)  # Wait longer for start menu to open
            pyautogui.write(target, interval=0.05)  # Type like a human
            time.sleep(1.5)  # Wait for Windows search to find the app
            pyautogui.press("enter")
        except Exception:
            speak(f"Sorry sir, I couldn't open {target}.")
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
            import time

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

    # ── Live Desktop Typing (Works anywhere!) ─────────────────────────────
    if cmd.startswith("write ") or cmd.startswith("type "):
        text_to_type = cmd.split(" ", 1)[1].strip()
        speak("Sending message...")
        try:
            import pyautogui

            pyautogui.write(text_to_type, interval=0.03)  # Looks more human like
            pyautogui.press("enter")
        except Exception:
            speak("Sorry sir, I couldn't type the message.")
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
        speak(f"The current time is {now} sir.")
        return True

    # ── Date ──────────────────────────────────────────────────────────────
    if "date" in cmd and ("what" in cmd or "tell" in cmd or "today" in cmd):
        today = datetime.datetime.now().strftime("%A, %B %d, %Y")
        speak(f"Today is {today} sir.")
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
    if cmd.startswith("use ") and ("ai" in cmd or "assistant" in cmd):
        ai_name = (
            cmd.replace("use", "")
            .replace("ai", "")
            .replace("assistant", "")
            .strip()
            .lower()
        )
        if ai_name in ["claude", "chatgpt", "gemini"]:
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
                import time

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

    # ── AI Brain Fallback ─────────────────────────────────────────────────
    speak("Thinking...")
    summary, full_response = get_ai_response(cmd)

    # Print the full response to console/GUI for reading
    print(f"\n[JARVIS DEEP RESPONSE]\n{full_response}\n")

    # Speak the concise summary
    speak(summary)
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
