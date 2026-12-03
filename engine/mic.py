"""
Jarvis Universal Microphone AudioSource
Provides a robust microphone interface for SpeechRecognition using sounddevice
with automatic fallback to PyAudio. Works seamlessly across all Python versions
(including Python 3.14+) on Windows without requiring PyAudio C compilation.
"""

from __future__ import annotations
import speech_recognition as sr
from typing import Optional, List, Dict, Any


class SoundDeviceMicrophone(sr.AudioSource):
    """Native sounddevice AudioSource compatible with SpeechRecognition."""

    def __init__(self, device_index: Optional[int] = None, sample_rate: int = 16000, chunk_size: int = 1024):
        self.device_index = device_index
        self.SAMPLE_RATE = sample_rate
        self.SAMPLE_WIDTH = 2  # 16-bit audio
        self.CHUNK = chunk_size
        self.stream = None
        self._sd_stream = None

    class SoundDeviceStream:
        def __init__(self, sd_stream):
            self._sd_stream = sd_stream

        def read(self, size: int) -> bytes:
            data, _ = self._sd_stream.read(size)
            return bytes(data)

        def close(self):
            if self._sd_stream:
                try:
                    self._sd_stream.stop()
                    self._sd_stream.close()
                except Exception:
                    pass

    def __enter__(self):
        import sounddevice as sd

        # If device_index is None, pick the best default input device
        target_dev = self.device_index
        if target_dev is None:
            target_dev = self._get_best_input_device()

        self._sd_stream = sd.RawInputStream(
            samplerate=self.SAMPLE_RATE,
            blocksize=self.CHUNK,
            device=target_dev,
            channels=1,
            dtype="int16",
        )
        self._sd_stream.start()
        self.stream = self.SoundDeviceStream(self._sd_stream)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.stream:
            self.stream.close()
            self.stream = None
        self._sd_stream = None

    @staticmethod
    def _get_best_input_device() -> Optional[int]:
        """Finds the active Windows microphone input device."""
        try:
            import sounddevice as sd
            # Check default input first
            def_in = sd.default.device[0]
            if def_in is not None and def_in >= 0:
                info = sd.query_devices(def_in)
                if info.get("max_input_channels", 0) > 0:
                    return def_in

            # Search devices for working microphone array or headset
            devices = sd.query_devices()
            for idx, dev in enumerate(devices):
                if dev.get("max_input_channels", 0) > 0:
                    name = dev.get("name", "").lower()
                    if "microphone array" in name or "mic" in name or "headset" in name:
                        return idx
            # Fallback to first available input device
            for idx, dev in enumerate(devices):
                if dev.get("max_input_channels", 0) > 0:
                    return idx
        except Exception:
            pass
        return None


def get_microphone(device_index: Optional[int] = None) -> sr.AudioSource:
    """
    Returns an AudioSource instance for SpeechRecognition.
    Uses native SoundDeviceMicrophone first (works on Python 3.14+),
    with fallback to PyAudio sr.Microphone if desired.
    """
    try:
        import sounddevice
        return SoundDeviceMicrophone(device_index=device_index)
    except Exception:
        # Fallback to PyAudio if sounddevice fails
        return sr.Microphone(device_index=device_index)


def list_microphones() -> List[Dict[str, Any]]:
    """List all available microphone input devices on the system."""
    mics = []
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                mics.append({
                    "index": idx,
                    "name": dev.get("name", "Unknown"),
                    "channels": dev.get("max_input_channels"),
                    "sample_rate": dev.get("default_samplerate"),
                })
    except Exception as e:
        print(f"[Jarvis-Mic] Device enumeration error: {e}")
    return mics

