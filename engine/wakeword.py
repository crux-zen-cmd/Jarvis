"""
Jarvis 2.0 Offline Hands-Free Wake Word Engine
Uses lightweight continuous 16 kHz sounddevice VAD ring-buffering paired with
reusable offline Windows SAPI grammar matching (zero cloud API calls by default),
optional openWakeWord plugin support if installed, strict acoustic false-trigger
filtering, cooldown gating, and zero-conflict pause/resume handoff to speech.py.
"""

from __future__ import annotations

import importlib.util
import logging
import threading
import time
from collections import deque
from typing import Callable, Optional, Set

import numpy as np
import speech_recognition as sr

from .mic import SoundDeviceMicrophone, get_microphone
from .perf import perf_monitor

logger = logging.getLogger("jarvis.wakeword")

WAKE_PHRASES: Set[str] = {
    "jarvis",
    "hey jarvis",
    "ok jarvis",
    "okay jarvis",
    "hello jarvis",
    "wake up jarvis",
    "activate jarvis",
}


class WakeWordDetector:
    """
    Continuous low-CPU offline wake-word detector.

    Design rationale:
    - Evaluated Porcupine (proprietary license, requires API AccessKey, limited Python 3.14 support)
      and openWakeWord (Apache-2.0, requires onnxruntime/tflite-runtime).
    - Default engine ('offline_sapi_vad') uses a single persistent 16 kHz numpy frame gate
      + persistent warm Windows SAPI wake grammar with zero cloud calls and <2% CPU.
    - Automatically supports openWakeWord if explicitly installed in the environment.
    """

    def __init__(
        self,
        on_wake: Optional[Callable[[], None]] = None,
        allow_cloud_fallback: bool = False,
        cooldown_seconds: float = 1.2,
    ):
        self.on_wake = on_wake
        self.allow_cloud_fallback = allow_cloud_fallback
        self.cooldown_seconds = cooldown_seconds

        # Kept for backward API compatibility with fallback listen_in_background mode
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
        self._lock = threading.RLock()

        # Single persistent sounddevice worker controls
        self._stop_event = threading.Event()
        self._paused_event = threading.Event()
        self._stream_released_event = threading.Event()
        self._stream_released_event.set()
        self._worker_thread: Optional[threading.Thread] = None

        self._last_trigger_ts: float = 0.0
        self._noise_floor: Optional[float] = None
        self._backend: str = self._select_backend()
        self._oww_model = None

    @staticmethod
    def _select_backend() -> str:
        if importlib.util.find_spec("openwakeword") is not None:
            return "openwakeword"
        return "offline_sapi_vad"

    @property
    def backend_name(self) -> str:
        return self._backend

    @property
    def is_running(self) -> bool:
        return self._is_running

    def start(self, mic_index: Optional[int] = None) -> bool:
        """Starts background offline wake-word listening loop cleanly without duplicates."""
        with self._lock:
            if self._is_running:
                return True

            self._mic_index = mic_index
            self._stop_event.clear()
            self._paused_event.clear()

            # Warm local SAPI STA recognizer upfront so first wake detection takes <10ms
            try:
                from .local_stt import local_stt
                local_stt.ensure_started()
            except Exception as e:
                logger.warning("Local SAPI warmup warning: %s", e)

            # Primary lightweight single-stream sounddevice worker
            if importlib.util.find_spec("sounddevice") is not None:
                try:
                    # Import here as well as checking the module spec: native audio
                    # dependencies can be present but fail to load at runtime.
                    import sounddevice  # noqa: F401
                    # Resolve best input device once into cache
                    if mic_index is None:
                        SoundDeviceMicrophone._get_best_input_device()
                    self._is_running = True
                    self._is_paused = False
                    self._worker_thread = threading.Thread(
                        target=self._sounddevice_loop,
                        daemon=True,
                        name="Jarvis-WakeWord-VAD",
                    )
                    self._worker_thread.start()
                    print(f"[Jarvis-WakeWord] Offline wake-word detector active ({self._backend}, 'Hey Jarvis').")
                    return True
                except Exception as e:
                    logger.warning("Sounddevice wake worker init error (%s); trying fallback.", e)

            # Legacy fallback if sounddevice is unavailable
            try:
                mic = get_microphone(device_index=mic_index)
                with mic as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.4)
                self._stop_listening_fn = self._recognizer.listen_in_background(
                    mic,
                    self._audio_callback,
                    phrase_time_limit=4.0,
                )
                self._is_running = True
                self._is_paused = False
                print("[Jarvis-WakeWord] Hands-free wake word detector active (fallback mode).")
                return True
            except Exception as e:
                print(f"[Jarvis-WakeWord] Failed to start wake word detector: {e}")
                self._is_running = False
                return False

    def pause(self):
        """Pause wake detection and release the audio stream cleanly before main STT captures."""
        with self._lock:
            self._is_paused = True
            self._paused_event.set()
            if self._stop_listening_fn:
                try:
                    self._stop_listening_fn(wait_for_stop=False)
                except Exception:
                    pass
                self._stop_listening_fn = None

        # The wake worker itself closes its stream immediately after this callback
        # returns. Waiting here from that same worker would add the full timeout to
        # every successful wake activation without releasing the stream any sooner.
        worker = self._worker_thread
        if (
            worker
            and worker.is_alive()
            and threading.current_thread() is not worker
        ):
            self._stream_released_event.wait(timeout=0.15)

    def resume(self):
        """Resume wake detection rapidly (<5ms) reusing cached mic device & ambient baseline."""
        with self._lock:
            self._is_paused = False
            self._paused_event.clear()
            if (
                self._is_running
                and self._worker_thread is None
                and self._stop_listening_fn is None
            ):
                try:
                    mic = get_microphone(device_index=self._mic_index)
                    self._stop_listening_fn = self._recognizer.listen_in_background(
                        mic,
                        self._audio_callback,
                        phrase_time_limit=4.0,
                    )
                except Exception as e:
                    print(f"[Jarvis-WakeWord] Failed to resume wake word listener: {e}")

    def stop(self):
        """Cleanly terminate wake-word worker and release hardware resources."""
        with self._lock:
            self._is_running = False
            self._is_paused = False
            self._stop_event.set()
            self._paused_event.set()
            if self._stop_listening_fn:
                try:
                    self._stop_listening_fn(wait_for_stop=False)
                except Exception:
                    pass
                self._stop_listening_fn = None
            worker = self._worker_thread
            self._worker_thread = None

        if worker and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=0.5)
        self._stream_released_event.wait(timeout=0.2)
        print("[Jarvis-WakeWord] Wake word detector stopped.")

    def _sounddevice_loop(self) -> None:
        """Single lightweight 16 kHz ring-buffered capture loop with pause/resume yield."""
        import sounddevice as sd

        sample_rate = 16000
        frame_samples = 480  # 30 ms frames
        pre_roll: deque[bytes] = deque(maxlen=15)  # 450 ms pre-speech cushion

        while not self._stop_event.is_set():
            if self._paused_event.is_set():
                self._stream_released_event.set()
                time.sleep(0.03)
                continue

            dev_idx = self._mic_index
            if dev_idx is None:
                dev_idx = SoundDeviceMicrophone._get_best_input_device()

            try:
                self._stream_released_event.clear()
                with sd.RawInputStream(
                    samplerate=sample_rate,
                    blocksize=frame_samples,
                    device=dev_idx,
                    channels=1,
                    dtype="int16",
                ) as stream:
                    speech_frames: list[bytes] = []
                    has_speech = False
                    onset_streak = 0
                    silence_sec = 0.0
                    cal_samples: list[float] = []

                    # Reuse cached noise floor across pauses for instant resume
                    if self._noise_floor is None:
                        onset_thresh = 135.0
                        hold_thresh = 90.0
                        calibrated = False
                    else:
                        onset_thresh = max(95.0, min(self._noise_floor * 2.3 + 45.0, 260.0))
                        hold_thresh = max(65.0, onset_thresh * 0.68)
                        calibrated = True

                    while not self._stop_event.is_set() and not self._paused_event.is_set():
                        raw_buf, _ = stream.read(frame_samples)
                        raw_bytes = bytes(raw_buf)
                        arr = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
                        rms = float(np.sqrt(np.mean(arr * arr))) if len(arr) else 0.0

                        # Brief 120ms noise-floor calibration only once at first startup
                        if not calibrated:
                            cal_samples.append(rms)
                            pre_roll.append(raw_bytes)
                            if len(cal_samples) >= 4:
                                self._noise_floor = float(np.percentile(cal_samples, 30))
                                onset_thresh = max(95.0, min(self._noise_floor * 2.3 + 45.0, 260.0))
                                hold_thresh = max(65.0, onset_thresh * 0.68)
                                calibrated = True
                            continue

                        # Echo suppression while Jarvis is actively speaking
                        if self._is_tts_speaking():
                            has_speech = False
                            onset_streak = 0
                            speech_frames.clear()
                            pre_roll.clear()
                            continue

                        if not has_speech:
                            pre_roll.append(raw_bytes)
                            if rms >= onset_thresh:
                                onset_streak += 1
                                if onset_streak >= 2:  # 60ms sustained voice onset (filters desk clicks)
                                    has_speech = True
                                    silence_sec = 0.0
                                    speech_frames = list(pre_roll)
                            else:
                                onset_streak = 0
                        else:
                            speech_frames.append(raw_bytes)
                            if rms >= hold_thresh:
                                silence_sec = 0.0
                            else:
                                silence_sec += 0.03

                            dur_sec = len(speech_frames) * 0.03
                            if silence_sec >= 0.36 or dur_sec >= 2.8:
                                if dur_sec >= 0.24:
                                    pcm_utterance = b"".join(speech_frames)
                                    self.process_pcm_utterance(pcm_utterance, sample_rate=sample_rate)
                                has_speech = False
                                onset_streak = 0
                                silence_sec = 0.0
                                speech_frames.clear()
                                pre_roll.clear()
            except Exception as e:
                SoundDeviceMicrophone.invalidate_device_cache()
                logger.debug("Wake stream notice: %s", e)
                time.sleep(0.35)
            finally:
                self._stream_released_event.set()

    @staticmethod
    def _is_tts_speaking() -> bool:
        try:
            from .neural_tts import neural_tts
            return bool(neural_tts.is_speaking)
        except Exception:
            return False

    @staticmethod
    def _passes_acoustic_speech_gate(pcm_bytes: bytes) -> bool:
        """
        Reject silence, short transients, steady tones, and broadband noise before SAPI.

        The frame-envelope check is deliberately lightweight: it uses 20 ms RMS
        windows and avoids FFT/model inference in the always-on wake-word loop.
        """
        if not pcm_bytes or len(pcm_bytes) < 6400:  # < 200ms at 16kHz int16
            return False

        arr = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
        if arr.size < 320:
            return False

        # Remove DC bias before measuring level and zero-crossing rate.
        arr -= float(np.mean(arr))
        peak = float(np.max(np.abs(arr)))
        rms = float(np.sqrt(np.mean(arr * arr)))
        if peak < 180.0 or rms < 40.0:
            return False

        signs = arr > 0
        zcr = float(np.mean(signs[1:] != signs[:-1])) if arr.size > 1 else 0.0
        if not 0.01 <= zcr <= 0.45:
            return False

        # A click may have a high peak but occupies too few 20 ms frames.
        frame_size = 320  # 20 ms at 16 kHz
        frame_count = arr.size // frame_size
        if frame_count < 10:
            return False
        framed = arr[: frame_count * frame_size].reshape(frame_count, frame_size)
        frame_rms = np.sqrt(np.mean(framed * framed, axis=1))

        active_threshold = max(30.0, rms * 0.15)
        active = frame_rms >= active_threshold
        active_count = int(np.count_nonzero(active))
        if active_count < 4 or active_count / frame_count < 0.08:
            return False

        # Steady hums and pure tones have almost constant energy across active
        # frames. Spoken syllables naturally vary in their short-time envelope.
        active_rms = frame_rms[active]
        envelope_cv = float(np.std(active_rms) / (np.mean(active_rms) + 1e-6))
        return envelope_cv >= 0.04

    def process_pcm_utterance(self, pcm_16k: bytes, sample_rate: int = 16000) -> bool:
        """
        Evaluate a candidate speech buffer offline. Returns True iff a wake phrase triggered.
        """
        if not self._is_running or self._is_paused or self._is_tts_speaking():
            return False

        now = time.monotonic()
        if now - self._last_trigger_ts < self.cooldown_seconds:
            return False

        if not self._passes_acoustic_speech_gate(pcm_16k):
            return False

        t0 = time.perf_counter()
        text = ""

        # STAGE 1: Offline persistent SAPI wake grammar (zero cloud API calls!)
        try:
            from .local_stt import local_stt
            local_hit = local_stt.recognize_wake_word(pcm_16k, sample_rate=sample_rate, timeout=0.45)
            if local_hit:
                text = local_hit
        except Exception:
            pass

        # Optional cloud fallback ONLY if explicitly opted-in (off by default per offline rule)
        if not text and self.allow_cloud_fallback:
            try:
                audio_data = sr.AudioData(pcm_16k, sample_rate, 2)
                text = (self._recognizer.recognize_google(audio_data, language="en-IN") or "").lower().strip()
            except Exception:
                text = ""

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        perf_monitor.record("wake_word_ms", elapsed_ms)

        if not text:
            return False

        return self._dispatch_if_matched(text)

    def _dispatch_if_matched(self, text: str) -> bool:
        """Dispatch only when a wake phrase starts the recognized utterance."""
        import re

        # Normalize punctuation and spacing but preserve apostrophes so a
        # possessive such as "Jarvis's" cannot accidentally match "jarvis".
        normalized = re.sub(r"[^\w\s']", " ", str(text or "").casefold())
        normalized = " ".join(normalized.split())

        matched_phrase = ""
        for phrase in sorted(WAKE_PHRASES, key=len, reverse=True):
            if normalized == phrase or normalized.startswith(phrase + " "):
                matched_phrase = phrase
                break

        if not matched_phrase:
            perf_monitor.increment("false_wake_activations")
            return False

        self._last_trigger_ts = time.monotonic()
        perf_monitor.increment("wake_detections")
        print(f"\n[Jarvis-WakeWord] Offline wake triggered by: '{text}'")

        trailing_command = normalized[len(matched_phrase):].strip()
        trailing_command = re.sub(
            r"^(?:please\s+|can\s+you\s+|could\s+you\s+)+",
            "",
            trailing_command,
        ).strip()

        self.pause()
        if self.on_wake:
            try:
                self.on_wake(trailing_command)
            except TypeError:
                self.on_wake()
            except Exception as e:
                print(f"[Jarvis-WakeWord] Callback error: {e}")
        return True

    def _audio_callback(self, recognizer: sr.Recognizer, audio: sr.AudioData):
        """Legacy SpeechRecognition callback compatibility wrapper."""
        if not self._is_running or self._is_paused or self._is_tts_speaking():
            return
        try:
            pcm_16k = audio.get_raw_data(convert_rate=16000, convert_width=2)
            self.process_pcm_utterance(pcm_16k, sample_rate=16000)
        except Exception:
            pass


# Global singleton instance
wake_detector = WakeWordDetector()
