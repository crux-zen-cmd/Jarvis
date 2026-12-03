"""
Sarvam AI REST API Integration for Jarvis
Provides high-accuracy Indian English / Hinglish Speech-to-Text (saaras:v4),
Conversational Chat Completions (sarvam-105b-conversations), and Neural TTS (bulbul:v3).
"""

from __future__ import annotations

import base64
import io
import os
import threading
import wave
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv

load_dotenv()

SARVAM_BASE_URL = "https://api.sarvam.ai"
DEFAULT_STT_MODEL = "saaras:v4"
DEFAULT_CHAT_MODEL = "sarvam-105b-conversations"
FALLBACK_CHAT_MODEL = "sarvam-105b"
DEFAULT_TTS_MODEL = "bulbul:v3"
DEFAULT_TTS_SPEAKER = "shubh"


class SarvamClient:
    """Thread-safe REST client with connection pooling for Sarvam AI endpoints."""

    def __init__(self, api_key: Optional[str] = None, base_url: str = SARVAM_BASE_URL):
        self._explicit_key = api_key
        self.base_url = base_url.rstrip("/")
        self._lock = threading.Lock()
        self._session: Optional[requests.Session] = None

    @property
    def api_key(self) -> str:
        return (self._explicit_key or os.getenv("SARVAM_API_KEY") or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _get_session(self) -> requests.Session:
        with self._lock:
            if self._session is None:
                self._session = requests.Session()
            return self._session

    def _headers(self, json_body: bool = False) -> Dict[str, str]:
        h = {"api-subscription-key": self.api_key}
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def transcribe_wav_bytes(
        self,
        wav_bytes: bytes,
        language_code: str = "en-IN",
        mode: str = "transcribe",
        model: str = DEFAULT_STT_MODEL,
        timeout: float = 6.0,
    ) -> Optional[str]:
        """Transcribe WAV audio bytes using Sarvam saaras:v4 STT API."""
        if not self.is_configured or not wav_bytes:
            return None
        try:
            resp = self._get_session().post(
                f"{self.base_url}/speech-to-text",
                headers=self._headers(),
                files={"file": ("audio.wav", io.BytesIO(wav_bytes), "audio/wav")},
                data={
                    "model": model,
                    "mode": mode,
                    "language_code": language_code,
                },
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json() or {}
                transcript = (data.get("transcript") or "").strip()
                return transcript or None
        except Exception:
            pass
        return None

    def transcribe_pcm16(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        language_code: str = "en-IN",
        mode: str = "transcribe",
        model: str = DEFAULT_STT_MODEL,
        timeout: float = 6.0,
    ) -> Optional[str]:
        """Wrap raw mono 16-bit PCM bytes as WAV and transcribe via Sarvam STT."""
        if not self.is_configured or not pcm_bytes:
            return None
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_bytes)
        return self.transcribe_wav_bytes(
            buf.getvalue(),
            language_code=language_code,
            mode=mode,
            model=model,
            timeout=timeout,
        )

    def chat_completion(
        self,
        messages: List[Dict[str, Any]],
        model: str = DEFAULT_CHAT_MODEL,
        max_tokens: int = 1024,
        temperature: float = 0.5,
        timeout: float = 20.0,
    ) -> str:
        """Query Sarvam Chat Completions API (/v2/chat/completions)."""
        if not self.is_configured:
            raise RuntimeError("SARVAM_API_KEY is not configured")

        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        resp = self._get_session().post(
            f"{self.base_url}/v2/chat/completions",
            headers=self._headers(json_body=True),
            json=payload,
            timeout=timeout,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Sarvam Chat HTTP {resp.status_code}: {resp.text[:250]}")

        data = resp.json() or {}
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("Sarvam Chat returned empty choices")
        msg = choices[0].get("message") or {}
        content = (msg.get("content") or msg.get("reasoning_content") or "").strip()
        if not content:
            raise RuntimeError("Sarvam Chat returned empty content")
        return content

    def synthesize_speech_wav(
        self,
        text: str,
        speaker: str = DEFAULT_TTS_SPEAKER,
        language_code: str = "en-IN",
        model: str = DEFAULT_TTS_MODEL,
        timeout: float = 12.0,
    ) -> Optional[bytes]:
        """Synthesize speech WAV bytes via Sarvam bulbul:v3 TTS API."""
        if not self.is_configured or not text or not text.strip():
            return None
        try:
            payload = {
                "text": text.strip()[:1500],
                "target_language_code": language_code,
                "model": model,
                "speaker": speaker or DEFAULT_TTS_SPEAKER,
            }
            resp = self._get_session().post(
                f"{self.base_url}/text-to-speech",
                headers=self._headers(json_body=True),
                json=payload,
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json() or {}
                audios = data.get("audios") or []
                if audios:
                    return base64.b64decode(audios[0])
        except Exception:
            pass
        return None


sarvam_client = SarvamClient()
