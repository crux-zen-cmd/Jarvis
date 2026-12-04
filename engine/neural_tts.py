"""
Jarvis 2.0 Unified Neural Text-to-Speech Engine
Features:
- Unified FIFO TTS queue + single dedicated playback worker thread (zero overlap)
- Immediate offline acknowledgement path (cached MP3 or instant local SAPI5)
- Neural voice synthesis (Edge-TTS / Sarvam bulbul:v3) for longer responses
- Non-blocking interruptible MCI / async SAPI5 playback (<20ms barge-in / stop())
- Pre-generated common response disk cache + wake-word echo guard
"""

from __future__ import annotations

import asyncio
import ctypes
import hashlib
import logging
import os
import queue
import threading
import time
from typing import Callable, List, Optional, Tuple

from .perf import perf_monitor

logger = logging.getLogger("jarvis.tts")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE_DIR = os.path.join(PROJECT_ROOT, "data", "tts_cache")

# Preferred natural neural voices
VOICE_PROFILES = {
    "jarvis": "en-GB-RyanNeural",           # Crisp, sophisticated British AI voice
    "christopher": "en-US-ChristopherNeural",  # Deep, resonant American male
    "guy": "en-US-GuyNeural",               # Natural conversational American male
    "sonia": "en-GB-SoniaNeural",           # Elegant British female
    "aria": "en-US-AriaNeural",             # Expressive American female
    "sarvam": "sarvam:shubh",               # Sarvam AI bulbul:v3 Indian English neural male
    "shubh": "sarvam:shubh",                # Sarvam AI bulbul:v3 speaker
}

DEFAULT_VOICE = "en-GB-RyanNeural"


class NeuralTTS:
    """Thread-safe queued speech synthesizer with interruption, echo guard, and offline fast ack."""

    def __init__(self, voice: str = DEFAULT_VOICE, cache_dir: Optional[str] = None):
        self.voice = voice
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self._state_lock = threading.RLock()
        self._sapi_engine = None
        self._sapi_voice = None
        self._edge_available = True

        self._speaking_event = threading.Event()
        self._speaking_until: float = 0.0
        self._interrupt_event = threading.Event()
        self._epoch: int = 0

        self._queue: queue.Queue = queue.Queue()
        self._shutdown_flag = False
        self._worker: Optional[threading.Thread] = None
        self._active_alias: Optional[str] = None

        os.makedirs(self.cache_dir, exist_ok=True)
        try:
            self._winmm = ctypes.windll.winmm
        except Exception:
            self._winmm = None

        self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._state_lock:
            if self._shutdown_flag:
                return
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._playback_worker,
                    daemon=True,
                    name="Jarvis-TTS-Worker",
                )
                self._worker.start()

    @property
    def is_speaking(self) -> bool:
        """True while audio is playing plus a short 0.25s acoustic echo decay tail."""
        return self._speaking_event.is_set() or (time.monotonic() < self._speaking_until)

    @property
    def queue_size(self) -> int:
        return self._queue.qsize()

    def _enqueue(self, text: str, prefer_offline: bool = False, wait: bool = False) -> None:
        if not text or not text.strip():
            return
        clean_text = text.strip()
        print(f"[Jarvis] {clean_text}")

        self._ensure_worker()
        done_evt = threading.Event() if wait else None
        with self._state_lock:
            epoch = self._epoch

        self._queue.put((epoch, clean_text, prefer_offline, done_evt, time.perf_counter()))
        if done_evt is not None:
            done_evt.wait(timeout=45.0)

    def speak_async(self, text: str, prefer_offline: bool = True) -> None:
        """Queue non-blocking speech on the unified TTS worker without spawning threads."""
        self._enqueue(text, prefer_offline=prefer_offline, wait=False)

    def speak(self, text: str, prefer_offline: bool = False) -> None:
        """Queue speech and wait cleanly until spoken (returns immediately if interrupted)."""
        self._enqueue(text, prefer_offline=prefer_offline, wait=True)

    def interrupt(self) -> None:
        """Immediately halt active speech, purge queued utterances, and release done waiters."""
        with self._state_lock:
            had_work = self._speaking_event.is_set() or not self._queue.empty()
            self._epoch += 1
            self._interrupt_event.set()
            alias = self._active_alias

            # Drain queue cleanly and unblock any synchronous speak() callers
            while True:
                try:
                    _, _, _, done_evt, _ = self._queue.get_nowait()
                    if done_evt is not None:
                        done_evt.set()
                    self._queue.task_done()
                except queue.Empty:
                    break

        if alias and self._winmm:
            try:
                self._winmm.mciSendStringW(f"stop {alias}", None, 0, 0)
                self._winmm.mciSendStringW(f"close {alias}", None, 0, 0)
            except Exception:
                pass

        try:
            import winsound
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass

        if self._sapi_voice is not None:
            try:
                self._sapi_voice.Skip("Sentence", 999)
            except Exception:
                pass

        self._speaking_until = 0.0
        self._speaking_event.clear()
        if had_work:
            perf_monitor.increment("tts_interruptions")

    def stop(self) -> None:
        """Alias for interrupt()."""
        self.interrupt()

    def shutdown(self, timeout: float = 1.5) -> None:
        """Cleanly stop active audio and shut down the dedicated playback worker."""
        self.interrupt()
        self._shutdown_flag = True
        self._queue.put(None)
        worker = self._worker
        if worker and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=timeout)
        self._worker = None

    def warm_cache(self, phrases: Optional[List[str]] = None) -> None:
        """Pre-synthesize ultra-common short confirmations in background so playback has zero network delay."""
        targets = phrases or [
            "Yes sir?",
            "Done sir.",
            "Standing by sir.",
            "Opening File Explorer, sir.",
            "Opening Chrome, sir.",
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

    def _fallback_sapi_speak(
        self,
        text: str,
        item_epoch: int,
        on_started: Optional[Callable[[], None]] = None,
    ) -> bool:
        """Instant offline Windows SAPI5 synthesis supporting sub-20ms interruption."""
        try:
            if self._sapi_voice is None:
                import win32com.client
                self._sapi_voice = win32com.client.Dispatch("SAPI.SpVoice")
                self._sapi_voice.Rate = 1
            # SVSFlagsAsync = 1 | SVSFPurgeBeforeSpeak = 2
            self._sapi_voice.Speak(text, 3)
            if on_started:
                on_started()
            while True:
                if self._shutdown_flag or item_epoch != self._epoch or self._interrupt_event.is_set():
                    try:
                        self._sapi_voice.Skip("Sentence", 999)
                    except Exception:
                        pass
                    return False
                if self._sapi_voice.WaitUntilDone(20):
                    return True
        except Exception:
            # Final pyttsx3 fallback
            try:
                if self._sapi_engine is None:
                    import pyttsx3
                    self._sapi_engine = pyttsx3.init("sapi5")
                    self._sapi_engine.setProperty("rate", 175)
                self._sapi_engine.say(text)
                if on_started:
                    on_started()
                self._sapi_engine.runAndWait()
                return True
            except Exception as e:
                logger.warning("SAPI5 fallback failed: %s", e)
                return False

    def _play_audio_interruptible(
        self,
        audio_path: str,
        media_type: str,
        item_epoch: int,
        on_started: Optional[Callable[[], None]] = None,
    ) -> bool:
        """Play MP3 or WAV via Windows winmm MCI asynchronously with 15ms interrupt polling."""
        if not self._winmm or not os.path.exists(audio_path):
            return False

        alias = f"jarvis_tts_{os.getpid()}_{int(time.perf_counter() * 1000000) % 100000}"
        abs_path = os.path.abspath(audio_path).replace("\\", "/")

        try:
            ret = self._winmm.mciSendStringW(
                f'open "{abs_path}" type {media_type} alias {alias}', None, 0, 0
            )
            if ret != 0:
                return False

            with self._state_lock:
                self._active_alias = alias

            ret_play = self._winmm.mciSendStringW(f"play {alias}", None, 0, 0)
            if ret_play != 0:
                return False
            if on_started:
                on_started()

            status_buf = ctypes.create_unicode_buffer(64)
            while not self._shutdown_flag and item_epoch == self._epoch and not self._interrupt_event.is_set():
                r = self._winmm.mciSendStringW(f"status {alias} mode", status_buf, 64, 0)
                if r != 0 or status_buf.value.strip().lower() in ("stopped", "not ready", ""):
                    break
                time.sleep(0.015)

            if item_epoch != self._epoch or self._interrupt_event.is_set():
                self._winmm.mciSendStringW(f"stop {alias}", None, 0, 0)
            return True
        except Exception:
            return False
        finally:
            try:
                self._winmm.mciSendStringW(f"close {alias}", None, 0, 0)
            except Exception:
                pass
            with self._state_lock:
                if self._active_alias == alias:
                    self._active_alias = None

    async def _generate_audio_async(self, text: str, output_path: str) -> bool:
        """Invokes edge-tts to generate high quality neural audio file."""
        try:
            import edge_tts
            comm = edge_tts.Communicate(text=text, voice=self.voice)
            await comm.save(output_path)
            return os.path.exists(output_path) and os.path.getsize(output_path) > 0
        except Exception:
            return False

    def _playback_worker(self) -> None:
        """Dedicated single worker processing queued utterances cleanly in STA COM apartment."""
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            while not self._shutdown_flag:
                try:
                    item = self._queue.get()
                except Exception:
                    continue

                if item is None:
                    self._queue.task_done()
                    break

                epoch, clean_text, prefer_offline, done_evt, enqueued_ts = item
                perf_monitor.record(
                    "tts_queue_wait_ms", (time.perf_counter() - enqueued_ts) * 1000.0
                )
                try:
                    # Skip stale utterances cancelled before their turn
                    if epoch != self._epoch or self._shutdown_flag:
                        continue

                    self._interrupt_event.clear()
                    self._speaking_event.set()
                    first_audio_recorded = False

                    def _mark_first_audio():
                        nonlocal first_audio_recorded
                        if not first_audio_recorded:
                            first_audio_recorded = True
                            perf_monitor.record(
                                "tts_first_audio_ms",
                                (time.perf_counter() - enqueued_ts) * 1000.0,
                            )

                    cache_file = self._get_cache_path(clean_text)

                    # 1. Sarvam Neural Voice profile (bulbul:v3) when selected
                    if self.voice.startswith("sarvam:"):
                        speaker = self.voice.split(":", 1)[1].strip() or "shubh"
                        wav_cache = cache_file.replace(".mp3", ".wav")
                        if not (os.path.exists(wav_cache) and os.path.getsize(wav_cache) > 0):
                            try:
                                from .sarvam import sarvam_client
                                wav_bytes = sarvam_client.synthesize_speech_wav(clean_text, speaker=speaker)
                                if wav_bytes:
                                    with open(wav_cache, "wb") as wf:
                                        wf.write(wav_bytes)
                            except Exception:
                                pass
                        if epoch == self._epoch and os.path.exists(wav_cache) and os.path.getsize(wav_cache) > 0:
                            if self._play_audio_interruptible(
                                wav_cache, "waveaudio", epoch, on_started=_mark_first_audio
                            ):
                                continue

                    # 2. Cached Edge-TTS MP3 exists -> instant zero-network neural playback
                    if os.path.exists(cache_file) and os.path.getsize(cache_file) > 0:
                        if self._play_audio_interruptible(
                            cache_file, "mpegvideo", epoch, on_started=_mark_first_audio
                        ):
                            continue

                    # 3. Immediate offline acknowledgement for snappy short responses (zero cloud wait!)
                    if prefer_offline and len(clean_text) <= 85:
                        self._fallback_sapi_speak(
                            clean_text, epoch, on_started=_mark_first_audio
                        )
                        # Cache neural version in background for next repeat use
                        continue

                    # 4. Longer or uncached neural synthesis via Edge-TTS
                    played = False
                    if self._edge_available and epoch == self._epoch:
                        try:
                            temp_file = cache_file + f".tmp_{os.getpid()}.mp3"
                            generation_started = time.perf_counter()
                            try:
                                ok = loop.run_until_complete(
                                    asyncio.wait_for(
                                        self._generate_audio_async(clean_text, temp_file),
                                        timeout=6.0,
                                    )
                                )
                            finally:
                                perf_monitor.record(
                                    "tts_generation_ms",
                                    (time.perf_counter() - generation_started) * 1000.0,
                                )
                            if ok and os.path.exists(temp_file) and epoch == self._epoch:
                                try:
                                    os.replace(temp_file, cache_file)
                                except Exception:
                                    cache_file = temp_file
                                played = self._play_audio_interruptible(
                                    cache_file, "mpegvideo", epoch, on_started=_mark_first_audio
                                )
                        except Exception:
                            played = False

                    # 5. Seamless offline SAPI5 fallback if offline or interrupted
                    if not played and epoch == self._epoch and not self._interrupt_event.is_set():
                        self._fallback_sapi_speak(
                            clean_text, epoch, on_started=_mark_first_audio
                        )
                finally:
                    if not self._interrupt_event.is_set():
                        self._speaking_until = time.monotonic() + 0.25
                    else:
                        self._speaking_until = 0.0
                    self._speaking_event.clear()
                    if done_evt is not None:
                        done_evt.set()
                    self._queue.task_done()
        finally:
            try:
                loop.close()
            except Exception:
                pass
            try:
                import pythoncom
                pythoncom.CoUninitialize()
            except Exception:
                pass

    def set_voice(self, voice_name_or_alias: str):
        """Switch voice profile (e.g. 'jarvis', 'christopher', 'sonia', 'sarvam')."""
        lower = voice_name_or_alias.lower().strip()
        if lower in VOICE_PROFILES:
            self.voice = VOICE_PROFILES[lower]
        else:
            self.voice = voice_name_or_alias
        print(f"[Jarvis-TTS] Voice profile updated to: {self.voice}")


# Global master instance
neural_tts = NeuralTTS()
