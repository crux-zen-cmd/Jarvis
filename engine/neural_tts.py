"""
Jarvis Neural Text-to-Speech Engine
Uses Edge-TTS for human-like British/American voices with disk caching,
native Windows MCI audio playback, and seamless offline pyttsx3 fallback.
"""

from __future__ import annotations
import os
import sys
import ctypes
import hashlib
import asyncio
import threading
import time
from typing import Optional, List

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE_DIR = os.path.join(PROJECT_ROOT, "data", "tts_cache")

# Preferred natural neural voices
VOICE_PROFILES = {
    "jarvis": "en-GB-RyanNeural",         # Crisp, sophisticated British AI voice
    "christopher": "en-US-ChristopherNeural", # Deep, resonant American male
    "guy": "en-US-GuyNeural",                 # Natural conversational American male
    "sonia": "en-GB-SoniaNeural",             # Elegant British female
    "aria": "en-US-AriaNeural",               # Expressive American female
    "sarvam": "sarvam:shubh",                 # Sarvam AI bulbul:v3 Indian English neural male
    "shubh": "sarvam:shubh",                  # Sarvam AI bulbul:v3 speaker
}

DEFAULT_VOICE = "en-GB-RyanNeural"


class NeuralTTS:
    """High-fidelity neural speech synthesizer with caching, echo guard, and async playback."""

    def __init__(self, voice: str = DEFAULT_VOICE, cache_dir: Optional[str] = None):
        self.voice = voice
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self._lock = threading.Lock()
        self._sapi_engine = None
        self._edge_available = True
        self._speaking_event = threading.Event()
        self._speaking_until: float = 0.0
        os.makedirs(self.cache_dir, exist_ok=True)

        try:
            self._winmm = ctypes.windll.winmm
        except Exception:
            self._winmm = None

    @property
    def is_speaking(self) -> bool:
        """True while audio is playing plus a short 0.25s acoustic echo decay tail."""
        return self._speaking_event.is_set() or (time.monotonic() < self._speaking_until)

    def speak_async(self, text: str) -> None:
        """Speak non-blocking on a background thread so local OS actions return instantly."""
        if not text or not text.strip():
            return
        threading.Thread(
            target=self.speak,
            args=(text,),
            daemon=True,
            name="Jarvis-TTS-Async",
        ).start()

    def warm_cache(self, phrases: Optional[List[str]] = None) -> None:
        """Pre-synthesize ultra-common short confirmations in background so playback has zero network delay."""
        targets = phrases or [
            "Yes sir?",
            "Done sir.",
            "Opening File Explorer, sir.",
            "Typed, sir.",
            "Study session ended, sir.",
        ]

        def _worker():
            if not self._edge_available:
                return
            for p in targets:
                cpath = self._get_cache_path(p)
                if os.path.exists(cpath) and os.path.getsize(cpath) > 0:
                    continue
                loop = asyncio.new_event_loop()
                try:
                    tmp = cpath + f".warm_{os.getpid()}.mp3"
                    ok = loop.run_until_complete(self._generate_audio_async(p, tmp))
                    if ok and os.path.exists(tmp):
                        try:
                            os.replace(tmp, cpath)
                        except Exception:
                            pass
                except Exception:
                    pass
                finally:
                    loop.close()

        threading.Thread(target=_worker, daemon=True, name="Jarvis-TTS-Warm").start()

    def _get_cache_path(self, text: str) -> str:
        h = hashlib.md5(f"{self.voice}:{text}".encode("utf-8")).hexdigest()
        return os.path.join(self.cache_dir, f"{h}.mp3")

    def _fallback_sapi_speak(self, text: str):
        """Offline fallback using pyttsx3 (SAPI5)."""
        try:
            if self._sapi_engine is None:
                import pyttsx3
                import pythoncom
                pythoncom.CoInitialize()
                self._sapi_engine = pyttsx3.init("sapi5")
                voices = self._sapi_engine.getProperty("voices")
                if voices:
                    self._sapi_engine.setProperty("voice", voices[0].id)
                self._sapi_engine.setProperty("rate", 175)

            self._sapi_engine.say(text)
            self._sapi_engine.runAndWait()
        except Exception as e:
            print(f"[Jarvis-TTS] SAPI fallback failed: {e}")

    def _play_mp3_native(self, mp3_path: str) -> bool:
        """Plays MP3 audio synchronously via Windows winmm MCI without extra processes."""
        if not self._winmm or not os.path.exists(mp3_path):
            return False

        alias = f"jarvis_tts_{os.getpid()}_{int(time.time() * 1000)}"
        abs_path = os.path.abspath(mp3_path).replace("\\", "/")

        try:
            # 1. Open
            ret = self._winmm.mciSendStringW(f'open "{abs_path}" type mpegvideo alias {alias}', None, 0, 0)
            if ret != 0:
                return False

            # 2. Play (blocking until sound completes)
            self._winmm.mciSendStringW(f'play {alias} wait', None, 0, 0)

            # 3. Close
            self._winmm.mciSendStringW(f'close {alias}', None, 0, 0)
            return True
        except Exception as e:
            try:
                self._winmm.mciSendStringW(f'close {alias}', None, 0, 0)
            except Exception:
                pass
            return False

    async def _generate_audio_async(self, text: str, output_path: str) -> bool:
        """Invokes edge-tts to generate high quality neural audio file."""
        try:
            import edge_tts
            comm = edge_tts.Communicate(text=text, voice=self.voice)
            await comm.save(output_path)
            return os.path.exists(output_path) and os.path.getsize(output_path) > 0
        except Exception as e:
            return False

    def speak(self, text: str) -> None:
        """
        Synthesizes and speaks text using human-like neural voice.
        Thread-safe, handles caching, falls back to SAPI5 if offline.
        """
        if not text or not text.strip():
            return

        clean_text = text.strip()
        print(f"[Jarvis] {clean_text}")

        if not self._lock.acquire(timeout=15):
            print("[Jarvis-TTS] TTS busy, skipping speech")
            return

        self._speaking_event.set()
        try:
            cache_file = self._get_cache_path(clean_text)

            # 1. Sarvam Neural Voice profile (bulbul:v3) when selected
            if self.voice.startswith("sarvam:"):
                speaker = self.voice.split(":", 1)[1].strip() or "shubh"
                wav_cache = self._get_cache_path(clean_text).replace(".mp3", ".wav")
                if not (os.path.exists(wav_cache) and os.path.getsize(wav_cache) > 0):
                    try:
                        from .sarvam import sarvam_client
                        wav_bytes = sarvam_client.synthesize_speech_wav(clean_text, speaker=speaker)
                        if wav_bytes:
                            with open(wav_cache, "wb") as wf:
                                wf.write(wav_bytes)
                    except Exception:
                        pass
                if os.path.exists(wav_cache) and os.path.getsize(wav_cache) > 0:
                    try:
                        import winsound
                        winsound.PlaySound(wav_cache, winsound.SND_FILENAME)
                        return
                    except Exception:
                        pass

            # 2. If cached Edge-TTS audio exists, play immediately
            if os.path.exists(cache_file) and os.path.getsize(cache_file) > 0:
                if self._play_mp3_native(cache_file):
                    return

            # 2. If not cached, generate via Edge-TTS
            success = False
            if self._edge_available:
                try:
                    # Run asyncio generation safely
                    temp_file = cache_file + f".tmp_{os.getpid()}.mp3"
                    loop = asyncio.new_event_loop()
                    try:
                        ok = loop.run_until_complete(self._generate_audio_async(clean_text, temp_file))
                        if ok and os.path.exists(temp_file):
                            try:
                                os.replace(temp_file, cache_file)
                            except Exception:
                                cache_file = temp_file
                            success = self._play_mp3_native(cache_file)
                    finally:
                        loop.close()
                except Exception as e:
                    success = False

            # 3. Fallback to pyttsx3 if neural TTS failed or offline
            if not success:
                self._fallback_sapi_speak(clean_text)

        finally:
            self._speaking_until = time.monotonic() + 0.30
            self._speaking_event.clear()
            self._lock.release()

    def set_voice(self, voice_name_or_alias: str):
        """Switch voice profile (e.g. 'jarvis', 'christopher', 'sonia')."""
        lower = voice_name_or_alias.lower().strip()
        if lower in VOICE_PROFILES:
            self.voice = VOICE_PROFILES[lower]
        else:
            self.voice = voice_name_or_alias
        print(f"[Jarvis-TTS] Voice profile updated to: {self.voice}")


# Global master instance
neural_tts = NeuralTTS()

