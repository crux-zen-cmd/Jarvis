"""
Jarvis Speech Engine
Handles voice recognition (mic → text) and text-to-speech (text → speaker).
"""

import sys
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import speech_recognition as sr
import pyttsx3
import datetime
import struct
import threading
from .mic import get_microphone, list_microphones


# ── Text-to-Speech Setup (Neural TTS + SAPI5 Fallback) ───────────────────────

from .neural_tts import neural_tts


def speak(text: str, prefer_offline: bool = False) -> None:
    """Speak synchronously, optionally preferring immediate offline SAPI for short replies."""
    neural_tts.speak(text, prefer_offline=prefer_offline)


def speak_async(text: str) -> None:
    """Speak *text* on a background thread so local OS commands finish in <10 ms."""
    neural_tts.speak_async(text)


def fast_chime() -> None:
    """Play a crisp ~75 ms dual-tone activation chime without speaker-bleed lag."""
    try:
        import winsound
        winsound.Beep(784, 35)
        winsound.Beep(1046, 40)
    except Exception:
        pass


def set_voice(voice_name: str) -> None:
    """Set the neural voice profile ('jarvis', 'christopher', 'sonia', etc.)."""
    neural_tts.set_voice(voice_name)



# ── Voice Recognition ─────────────────────────────────────────────────────────

_recognizer = sr.Recognizer()
_recognizer.dynamic_energy_threshold = False  # Fixed threshold prevents mid-sentence sensitivity drift
_recognizer.energy_threshold = 90             # Sensitive base threshold to capture initial consonants
_recognizer.pause_threshold = 1.8            # Allow natural 1.8s pause mid-sentence without cutting off!
_recognizer.phrase_threshold = 0.2           # Fast 0.2s start so opening words are never clipped
_recognizer.non_speaking_duration = 0.8      # Retain 0.8s pre-speech buffer so start of sentence is intact

# Cache the working mic device index so we only probe once
_working_mic_index: int | None = None
_mic_probed = False
_ambient_calibrated = False


def reset_audio_devices() -> None:
    """Reset cached microphone and TTS devices so newly reconnected devices are detected after sleep/wake."""
    global _working_mic_index, _mic_probed, _ambient_calibrated
    _working_mic_index = None
    _mic_probed = False
    _ambient_calibrated = False
    try:
        from .mic import SoundDeviceMicrophone
        SoundDeviceMicrophone.invalidate_device_cache()
    except Exception:
        pass
    print("[Jarvis-Mic] Audio devices cache reset.")



def _get_working_mic() -> int | None:
    """
    Returns the preferred microphone device index.
    Defaults to None (Windows Default Recording Device), which automatically
    uses whichever microphone the user currently has active in Windows.
    """
    global _working_mic_index, _mic_probed
    if _mic_probed:
        return _working_mic_index

    _mic_probed = True
    try:
        with get_microphone() as src:
            pass
        print("[Jarvis-Mic] Microphone access verified and ready.")
        _working_mic_index = None
        return None
    except Exception as e:
        print(f"[Jarvis-Mic] Default mic note: {e}")
        _working_mic_index = None
        return None


def _calibrate_ambient_once(mic_idx: int | None) -> None:
    """Calibrate energy threshold once on startup without cutting into speech."""
    global _ambient_calibrated
    if _ambient_calibrated:
        return
    try:
        with get_microphone(device_index=mic_idx) as source:
            print("[Jarvis-Mic] Calibrating ambient noise (0.4s)...")
            _recognizer.adjust_for_ambient_noise(source, duration=0.4)
            _recognizer.energy_threshold = max(60, min(_recognizer.energy_threshold, 160))
            print(f"[Jarvis-Mic] Ambient calibration complete: threshold={_recognizer.energy_threshold:.1f}")
            _ambient_calibrated = True
    except Exception as e:
        print(f"[Jarvis-Mic] Ambient calibration skipped: {e}")
        _recognizer.energy_threshold = 90
        _ambient_calibrated = True


def _audio_has_energy(audio: sr.AudioData, min_peak: int = 8) -> bool:
    """Quick check whether captured audio has any signal beyond dead silence."""
    try:
        raw = audio.get_raw_data()
        if len(raw) < 100:
            return False
        samples = struct.unpack(f"<{len(raw) // 2}h", raw)
        peak = max(abs(s) for s in samples)
        rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
        print(f"[Jarvis-Mic] Audio stats: peak={peak}, rms={rms:.1f}, bytes={len(raw)}")
        return peak >= min_peak
    except Exception:
        return True


def _listen_streaming_vad(
    timeout: int = 8, phrase_time_limit: int = 25
) -> sr.AudioData | None | bool:
    """
    Real-time frame-level DSP pipeline (mirrors CV sliding-window detectors):
    - 16 kHz mono int16 at 30 ms frames (480 samples/frame)
    - 0.9 s circular pre-roll ring buffer (never clips quiet opening syllables)
    - Initial 120 ms ambient baseline estimation
    - Hysteresis onset/hold thresholding with adaptive pause hangover:
        * Crisp short commands (<2.6s spoken): cuts off at 0.72s silence (~1.1s faster!)
        * Longer multi-clause sentences (>=2.6s): scales hangover to 1.35s so full sentences complete
    """
    try:
        from collections import deque
        import time
        import sounddevice as sd
        import numpy as np
        from .perf import perf_monitor

        sample_rate = 16000
        frame_samples = 480  # 30 ms
        pre_roll = deque(maxlen=30)  # 0.9 s pre-speech buffer
        speech_frames: list[bytes] = []

        dev_idx = _get_working_mic()
        # Use best input device helper from SoundDeviceMicrophone if None
        if dev_idx is None:
            try:
                from .mic import SoundDeviceMicrophone
                dev_idx = SoundDeviceMicrophone._get_best_input_device()
            except Exception:
                dev_idx = None

        onset_streak = 0
        has_speech = False
        speech_start_time = 0.0
        silence_sec = 0.0
        start_time = time.perf_counter()
        ambient_rms_samples: list[float] = []
        onset_thresh = 110.0
        hold_thresh = 75.0
        calibrated = False

        with sd.RawInputStream(
            samplerate=sample_rate,
            blocksize=frame_samples,
            device=dev_idx,
            channels=1,
            dtype="int16",
        ) as stream:
            while True:
                raw_buf, _ = stream.read(frame_samples)
                raw_bytes = bytes(raw_buf)
                arr = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(arr * arr))) if len(arr) else 0.0
                peak = float(np.max(np.abs(arr))) if len(arr) else 0.0
                elapsed = time.perf_counter() - start_time

                # Fast 120 ms initial ambient noise profiling
                if not calibrated:
                    ambient_rms_samples.append(rms)
                    pre_roll.append(raw_bytes)
                    if len(ambient_rms_samples) >= 4:
                        noise_floor = float(np.percentile(ambient_rms_samples, 30))
                        # Responsive threshold clamped to [75, 220]
                        onset_thresh = max(75.0, min(noise_floor * 2.1 + 35.0, 220.0))
                        hold_thresh = max(55.0, onset_thresh * 0.70)
                        calibrated = True
                    continue

                if not has_speech:
                    pre_roll.append(raw_bytes)
                    if rms >= onset_thresh or peak >= onset_thresh * 3.0:
                        onset_streak += 1
                        if onset_streak >= 2:  # 60 ms confirmed voice onset
                            has_speech = True
                            speech_start_time = time.perf_counter()
                            perf_monitor.record(
                                "voice_onset_wait_ms",
                                (speech_start_time - start_time) * 1000.0,
                            )
                            speech_frames.extend(pre_roll)
                            silence_sec = 0.0
                    else:
                        onset_streak = 0
                        if elapsed >= timeout:
                            perf_monitor.record("voice_no_speech_timeout_ms", elapsed * 1000.0)
                            # False distinguishes an expected silence timeout from a backend
                            # failure (None), so listen() does not wait through a second timeout.
                            return False
                else:
                    speech_frames.append(raw_bytes)
                    spoken_dur = time.perf_counter() - speech_start_time
                    if rms >= hold_thresh or peak >= onset_thresh * 2.5:
                        silence_sec = 0.0
                    else:
                        silence_sec += 0.03
                        # Adaptive hangover: fast cutoff on short commands, generous on long thoughts
                        max_silence = 1.35 if spoken_dur >= 2.6 else 0.72
                        if silence_sec >= max_silence:
                            break

                    if spoken_dur >= phrase_time_limit:
                        break

        if has_speech and speech_start_time:
            perf_monitor.record(
                "speech_utterance_ms",
                (time.perf_counter() - speech_start_time) * 1000.0,
            )
        if not speech_frames:
            return None
        return sr.AudioData(b"".join(speech_frames), sample_rate, 2)
    except Exception as e:
        print(f"[Jarvis-Mic] Streaming VAD fallback note: {e}")
        return None


def _recognize_hybrid(audio: sr.AudioData) -> str | None:
    """
    Two-stage hybrid speech recognition:
    1) Local Offline Windows SAPI In-Proc Grammar (~3-7 ms warm, ZERO API latency)
    2) Concurrent Cloud STT First-Valid-Winner Race (Sarvam saaras:v4, Google en-IN, Google en-US)
       with provider-specific timeouts and non-blocking cancellation of slower requests.
    """
    import queue
    import time
    from .perf import perf_monitor

    t0 = time.perf_counter()

    # ── Stage 1: Local Offline Command Grammar ──────────────────────────────
    local_started = time.perf_counter()
    local_match = None
    try:
        from .local_stt import local_stt
        pcm_16k = audio.get_raw_data(convert_rate=16000, convert_width=2)
        local_match = local_stt.recognize_local_command(pcm_16k, sample_rate=16000)
    except Exception:
        pass
    finally:
        perf_monitor.record(
            "local_stt_ms", (time.perf_counter() - local_started) * 1000.0
        )

    if local_match:
        ms = (time.perf_counter() - t0) * 1000.0
        perf_monitor.record("stt_ms", ms)
        print(f"[You]    {local_match}  [LOCAL STT: {ms:.1f} ms]")
        return local_match

    # ── Stage 2: Concurrent Cloud STT First-Acceptable-Result Race ──────────
    print("[Jarvis] Recognising ...")
    sarvam_client = None
    try:
        from .sarvam import sarvam_client as _sc
        if _sc.is_configured:
            sarvam_client = _sc
    except Exception:
        sarvam_client = None

    result_q: queue.Queue = queue.Queue()
    cancel_evt = threading.Event()
    active_count = 0
    cloud_started = time.perf_counter()

    def _emit(provider: str, text: str | None) -> None:
        clean = text.lower().strip() if text and text.strip() else None
        if clean and not cancel_evt.is_set():
            result_q.put(("ok", provider, clean))
        else:
            result_q.put(("done", provider, None))

    def _run_sarvam() -> None:
        if cancel_evt.is_set() or not sarvam_client:
            _emit("sarvam", None)
            return
        provider_started = time.perf_counter()
        try:
            wav_bytes = audio.get_wav_data(convert_rate=16000, convert_width=2)
            txt = sarvam_client.transcribe_wav_bytes(wav_bytes, language_code="en-IN", timeout=3.5)
            _emit("sarvam", txt)
        except Exception:
            _emit("sarvam", None)
        finally:
            perf_monitor.record(
                "sarvam_stt_ms", (time.perf_counter() - provider_started) * 1000.0
            )

    def _run_google(lang: str) -> None:
        if cancel_evt.is_set():
            _emit(f"google-{lang}", None)
            return
        provider_started = time.perf_counter()
        try:
            rec = sr.Recognizer()
            rec.operation_timeout = 4.0
            q_txt = rec.recognize_google(audio, language=lang)
            _emit(f"google-{lang}", q_txt)
        except sr.UnknownValueError:
            _emit(f"google-{lang}", None)
        except sr.RequestError as exc:
            print(f"[Jarvis] Speech API network error ({lang}): {exc}")
            _emit(f"google-{lang}", None)
        except Exception:
            _emit(f"google-{lang}", None)
        finally:
            metric = "google_en_in_stt_ms" if lang == "en-IN" else "google_en_us_stt_ms"
            perf_monitor.record(metric, (time.perf_counter() - provider_started) * 1000.0)

    tasks: list[threading.Thread] = []
    if sarvam_client:
        tasks.append(threading.Thread(target=_run_sarvam, daemon=True, name="STT-Sarvam"))
    tasks.append(threading.Thread(target=_run_google, args=("en-IN",), daemon=True, name="STT-Google-IN"))
    tasks.append(threading.Thread(target=_run_google, args=("en-US",), daemon=True, name="STT-Google-US"))

    active_count = len(tasks)
    for t in tasks:
        t.start()

    finished = 0
    overall_deadline = time.perf_counter() + 4.5
    while finished < active_count:
        remaining = overall_deadline - time.perf_counter()
        if remaining <= 0:
            break
        try:
            kind, provider, text = result_q.get(timeout=remaining)
            finished += 1
            if kind == "ok" and text:
                cancel_evt.set()
                perf_monitor.record(
                    "cloud_stt_ms", (time.perf_counter() - cloud_started) * 1000.0
                )
                ms = (time.perf_counter() - t0) * 1000.0
                perf_monitor.record("stt_ms", ms)
                tag = "SARVAM STT" if provider == "sarvam" else f"CLOUD STT ({provider})"
                print(f"[You]    {text}  [{tag}: {ms:.0f} ms]")
                return text
        except queue.Empty:
            break

    cancel_evt.set()
    perf_monitor.record(
        "cloud_stt_ms", (time.perf_counter() - cloud_started) * 1000.0
    )
    ms = (time.perf_counter() - t0) * 1000.0
    perf_monitor.record("stt_ms", ms)
    perf_monitor.increment("stt_failures")
    print("[Jarvis-Mic] Could not recognise speech in any language")
    return None


def listen(timeout: int = 8, phrase_time_limit: int = 25) -> str | None:
    """
    Listen through the default microphone and return recognised text.
    Uses Streaming Ring-Buffer VAD + Stage-1 Local STT + Concurrent Cloud STT Race.
    Returns ``None`` when nothing could be understood or on error.
    """
    import time
    from .perf import perf_monitor

    t_cap = time.perf_counter()
    # Interrupt any residual Jarvis speech cleanly right before capturing user voice
    try:
        from .neural_tts import neural_tts
        if neural_tts.is_speaking:
            neural_tts.interrupt()
    except Exception:
        pass

    # Primary: Frame-level DSP Streaming VAD (fastest + pre-roll ring buffer)
    audio = _listen_streaming_vad(timeout=timeout, phrase_time_limit=phrase_time_limit)

    # A normal no-speech timeout is a completed listening attempt, not a backend
    # failure. Do not restart the same timeout through the secondary microphone API.
    if audio is False:
        perf_monitor.record("voice_capture_ms", (time.perf_counter() - t_cap) * 1000.0)
        return None

    # Secondary: SpeechRecognition AudioSource fallback if streaming failed due to driver quirk
    if audio is None:
        fallback_started = time.perf_counter()
        try:
            mic_idx = _get_working_mic()
            _calibrate_ambient_once(mic_idx)
            if _recognizer.energy_threshold < 60:
                _recognizer.energy_threshold = 80
            try:
                with get_microphone(device_index=mic_idx) as source:
                    audio = _recognizer.listen(
                        source, timeout=timeout, phrase_time_limit=phrase_time_limit
                    )
            except sr.WaitTimeoutError:
                print("[Jarvis-Mic] No speech detected (fallback timeout)")
                perf_monitor.record(
                    "voice_capture_ms", (time.perf_counter() - t_cap) * 1000.0
                )
                return None
            except Exception as e:
                print(f"[Jarvis-Mic] Primary mic failed: {e}")
                audio = _listen_with_sounddevice(
                    timeout=timeout, phrase_time_limit=phrase_time_limit
                )
        finally:
            perf_monitor.record(
                "voice_fallback_ms", (time.perf_counter() - fallback_started) * 1000.0
            )

    perf_monitor.record("voice_capture_ms", (time.perf_counter() - t_cap) * 1000.0)

    if audio is None:
        return None

    if not _audio_has_energy(audio, min_peak=8):
        print("[Jarvis-Mic] Audio captured but appears silent — mic may be muted or disconnected")
        return None

    return _recognize_hybrid(audio)


# ── Sounddevice Fallback ──────────────────────────────────────────────────────

_cached_device_info = None


def _get_input_device():
    global _cached_device_info
    if _cached_device_info is not None:
        return _cached_device_info
    try:
        import sounddevice as sd

        # Prefer Microsoft Sound Mapper (device 0) at 44100Hz on MME
        dev_idx = 0
        rate = 44100
        with sd.InputStream(samplerate=rate, channels=1, dtype="int16", device=dev_idx) as s:
            s.read(100)
        dev_name = sd.query_devices(dev_idx)["name"]
        _cached_device_info = (dev_idx, rate)
        print(f"[Jarvis] Audio input initialized: [{dev_idx}] {dev_name} at {rate}Hz")
        return _cached_device_info
    except Exception:
        try:
            import sounddevice as sd

            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) > 0 and d.get("hostapi", 0) == 0:
                    rate = int(d.get("default_samplerate", 44100))
                    with sd.InputStream(samplerate=rate, channels=1, dtype="int16", device=i) as s:
                        s.read(100)
                    _cached_device_info = (i, rate)
                    print(f"[Jarvis] Audio input initialized: [{i}] {d['name']} at {rate}Hz")
                    return _cached_device_info
        except Exception as e:
            print(f"[Jarvis] Audio device detection error: {e}")

    _cached_device_info = (0, 44100)
    return _cached_device_info


def _listen_with_sounddevice(timeout: int = 5, phrase_time_limit: int = 8) -> sr.AudioData | None:
    try:
        import sounddevice as sd
        import numpy as np
        import time

        dev_idx, sample_rate = _get_input_device()
        block_size = int(sample_rate * 0.1)  # 100ms
        chunks = []
        has_speech = False
        silence_duration = 0.0
        start_time = time.time()

        # Start recording stream
        with sd.InputStream(
            samplerate=sample_rate, channels=1, dtype="int16", blocksize=block_size, device=dev_idx
        ) as stream:
            b1, _ = stream.read(block_size)
            b2, _ = stream.read(block_size)
            baseline = max(
                0.5,
                float(
                    np.mean(
                        [
                            np.sqrt(np.mean(b1.astype(np.float32) ** 2)),
                            np.sqrt(np.mean(b2.astype(np.float32) ** 2)),
                        ]
                    )
                ),
            )
            threshold = baseline * 1.5 + 1.0
            chunks.append(b1.tobytes())
            chunks.append(b2.tobytes())

            while True:
                data, _ = stream.read(block_size)
                rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
                peak = float(np.max(np.abs(data)))
                elapsed = time.time() - start_time

                chunks.append(data.tobytes())

                if rms > threshold or peak > 15.0:
                    has_speech = True
                    silence_duration = 0.0
                elif has_speech:
                    silence_duration += 0.1
                    if silence_duration >= 1.0:
                        break

                if elapsed >= phrase_time_limit:
                    break

                if not has_speech and elapsed >= timeout:
                    return None

        if not chunks:
            return None

        return sr.AudioData(b"".join(chunks), sample_rate, 2)
    except Exception as e:
        print(f"[Jarvis] sounddevice mic error: {e}")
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
