"""
Jarvis Speech Engine
Handles voice recognition (mic → text) and text-to-speech (text → speaker).
"""

import speech_recognition as sr
import pyttsx3
import datetime


# ── Text-to-Speech Setup ─────────────────────────────────────────────────────

_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        import pyttsx3
        import pythoncom

        pythoncom.CoInitialize()  # Fix for multi-threading COM
        _engine = pyttsx3.init("sapi5")
        voices = _engine.getProperty("voices")
        _engine.setProperty("voice", voices[0].id)
        _engine.setProperty("rate", 175)
    return _engine


def speak(text: str) -> None:
    """Convert *text* to audible speech."""
    print(f"[Jarvis] {text}")
    try:
        engine = _get_engine()
        engine.say(text)
        engine.runAndWait()
    except Exception as e:
        print(f"[Jarvis-Error] TTS failed: {e}")


# ── Voice Recognition ─────────────────────────────────────────────────────────

_recognizer = sr.Recognizer()
_recognizer.energy_threshold = 4000
_recognizer.dynamic_energy_threshold = True
_recognizer.pause_threshold = 1.0


def listen(timeout: int = 5, phrase_time_limit: int = 10) -> str | None:
    """
    Listen through the default microphone and return recognised text.

    Returns ``None`` when nothing could be understood or on error.
    """
    with sr.Microphone() as source:
        print("[Jarvis] Listening …")
        _recognizer.adjust_for_ambient_noise(source, duration=0.5)
        try:
            audio = _recognizer.listen(
                source, timeout=timeout, phrase_time_limit=phrase_time_limit
            )
        except sr.WaitTimeoutError:
            return None

    try:
        print("[Jarvis] Recognising …")
        query = _recognizer.recognize_google(audio, language="en-in")
        print(f"[You]    {query}")
        return query.lower()
    except sr.UnknownValueError:
        return None
    except sr.RequestError as exc:
        print(f"[Jarvis] Speech API error: {exc}")
        return None


# ── Greeting ──────────────────────────────────────────────────────────────────


def greet() -> None:
    """Speak a time-aware greeting."""
    hour = datetime.datetime.now().hour
    if hour < 12:
        speak("Good morning sir! I am Jarvis. How may I help you?")
    elif hour < 17:
        speak("Good afternoon sir! I am Jarvis. How may I help you?")
    elif hour < 21:
        speak("Good evening sir! I am Jarvis. How may I help you?")
    else:
        speak("Hello sir! It's late, but I'm here. How can I assist you?")
