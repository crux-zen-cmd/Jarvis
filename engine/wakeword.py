"""
Jarvis Hands-Free Wake Word Engine
Provides continuous background microphone monitoring for 'Hey Jarvis' / 'Jarvis'
to automatically activate the Neural Link without touching the mouse or keyboard.
"""

from __future__ import annotations
import time
import threading
from typing import Callable, Optional, Set
import speech_recognition as sr
from .mic import get_microphone

WAKE_PHRASES: Set[str] = {
    "jarvis",
    "hey jarvis",
    "ok jarvis",
    "okay jarvis",
    "hello jarvis",
    "wake up jarvis",
    "wake up",
    "activate jarvis",
}


class WakeWordDetector:
    """Continuous low-latency wake word detector."""

    def __init__(self, on_wake: Optional[Callable[[], None]] = None):
        self.on_wake = on_wake
        self._recognizer = sr.Recognizer()
        self._recognizer.energy_threshold = 160
        self._recognizer.dynamic_energy_threshold = True
        self._recognizer.pause_threshold = 0.4
        self._recognizer.phrase_threshold = 0.15
        self._recognizer.non_speaking_duration = 0.3

        self._stop_listening_fn: Optional[Callable[[], None]] = None
        self._is_running = False
        self._is_paused = False
        self._mic_index: Optional[int] = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._is_running

    def start(self, mic_index: Optional[int] = None) -> bool:
        """Starts background wake-word listening loop."""
        with self._lock:
            if self._is_running:
                return True

            self._mic_index = mic_index
            try:
                mic = get_microphone(device_index=mic_index)
                with mic as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.5)

                self._stop_listening_fn = self._recognizer.listen_in_background(
                    mic,
                    self._audio_callback,
                    phrase_time_limit=5.0,
                )
                self._is_running = True
                self._is_paused = False
                print("[Jarvis-WakeWord] Hands-free wake word detector active ('Hey Jarvis').")
                return True
            except Exception as e:
                print(f"[Jarvis-WakeWord] Failed to start wake word detector: {e}")
                self._is_running = False
                return False

    def pause(self):
        """Temporarily pauses wake detection and stops background listener so the main voice loop has exclusive mic access."""
        with self._lock:
            self._is_paused = True
            if self._stop_listening_fn:
                try:
                    self._stop_listening_fn(wait_for_stop=False)
                except Exception:
                    pass
                self._stop_listening_fn = None

    def resume(self):
        """Resumes wake detection when idle, restarting background listener."""
        with self._lock:
            self._is_paused = False
            if self._is_running and self._stop_listening_fn is None:
                try:
                    mic = get_microphone(device_index=self._mic_index)
                    self._stop_listening_fn = self._recognizer.listen_in_background(
                        mic,
                        self._audio_callback,
                        phrase_time_limit=5.0,
                    )
                except Exception as e:
                    print(f"[Jarvis-WakeWord] Failed to resume wake word listener: {e}")

    def stop(self):
        """Stops wake word detection."""
        with self._lock:
            if self._stop_listening_fn:
                try:
                    self._stop_listening_fn(wait_for_stop=False)
                except Exception:
                    pass
                self._stop_listening_fn = None
            self._is_running = False
            self._is_paused = False
            print("[Jarvis-WakeWord] Wake word detector stopped.")

    def _audio_callback(self, recognizer: sr.Recognizer, audio: sr.AudioData):
        """Called automatically when speech audio is captured."""
        if not self._is_running or self._is_paused:
            return

        # Acoustic Echo Gate: ignore audio bursts caused by Jarvis speaking out of speakers
        try:
            from .neural_tts import neural_tts
            if neural_tts.is_speaking:
                return
        except Exception:
            pass

        try:
            text = ""

            # STAGE 1: Ultra-fast local offline SAPI grammar (~20-50 ms, ZERO API latency!)
            try:
                from .local_stt import local_stt
                pcm_16k = audio.get_raw_data(convert_rate=16000, convert_width=2)
                local_hit = local_stt.recognize_wake_word(pcm_16k, sample_rate=16000)
                if local_hit:
                    text = local_hit
            except Exception:
                pass

            # STAGE 2: Fast parallel Cloud STT fallback (Sarvam + Google race)
            if not text:
                from concurrent.futures import ThreadPoolExecutor, as_completed

                def _try_sarvam() -> str:
                    try:
                        from .sarvam import sarvam_client
                        if not sarvam_client.is_configured:
                            return ""
                        wav = audio.get_wav_data(convert_rate=16000, convert_width=2)
                        res = sarvam_client.transcribe_wav_bytes(wav, language_code="en-IN", timeout=3.5)
                        return (res or "").lower().strip()
                    except Exception:
                        return ""

                def _try_lang(lang: str) -> str:
                    try:
                        return (recognizer.recognize_google(audio, language=lang) or "").lower().strip()
                    except Exception:
                        return ""

                with ThreadPoolExecutor(max_workers=3) as pool:
                    futs = [
                        pool.submit(_try_sarvam),
                        pool.submit(_try_lang, "en-IN"),
                        pool.submit(_try_lang, "en-US"),
                    ]
                    for fut in as_completed(futs):
                        res = fut.result()
                        if res:
                            text = res
                            break

            if not text:
                return

            # Check if any wake phrase is in the recognized text
            matched = False
            matched_phrase = ""
            for phrase in sorted(WAKE_PHRASES, key=len, reverse=True):
                if phrase in text or text.startswith(phrase):
                    matched = True
                    matched_phrase = phrase
                    break

            if matched:
                print(f"\n[Jarvis-WakeWord] Wake word triggered by: '{text}'!")
                # Extract any trailing command spoken in the same breath
                trailing_command = ""
                parts = text.split(matched_phrase, 1)
                if len(parts) > 1 and parts[1].strip():
                    import re
                    trailing_command = re.sub(r"^(?:please\s+|can\s+you\s+|could\s+you\s+|,\s*)+", "", parts[1].strip()).strip()

                self.pause()  # Release mic for active processing
                if self.on_wake:
                    try:
                        self.on_wake(trailing_command)
                    except TypeError:
                        self.on_wake()
                    except Exception as e:
                        print(f"[Jarvis-WakeWord] Callback error: {e}")
        except sr.UnknownValueError:
            pass  # Normal background noise, ignore
        except sr.RequestError as e:
            # Temporary network hiccup, ignore
            pass
        except Exception:
            pass


# Global singleton instance
wake_detector = WakeWordDetector()

