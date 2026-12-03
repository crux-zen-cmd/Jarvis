"""
Jarvis Spotify Platform Adapter
Automates Spotify Desktop on Windows using protocol URIs and Windows Multimedia Keyboard Events.
"""

from __future__ import annotations
import ctypes
import os
import subprocess
import time
import urllib.parse
import webbrowser
from typing import Any, Optional

from ..base import BasePlatformAdapter

# Windows Virtual Key Codes for Media Keys
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3


def _send_media_key(vk_code: int):
    """Sends a hardware media key press using Windows user32 keybd_event."""
    try:
        u32 = ctypes.windll.user32
        u32.keybd_event(vk_code, 0, 0, 0)  # Key down
        time.sleep(0.05)
        u32.keybd_event(vk_code, 0, 2, 0)  # Key up (KEYEVENTF_KEYUP = 2)
        return True
    except Exception:
        return False


class SpotifyAdapter(BasePlatformAdapter):
    """
    Legitimate Spotify automation adapter for Windows.
    Uses 'spotify:search:<query>' URI protocol and Windows Multimedia API.
    """

    def __init__(self):
        super().__init__(name="spotify", platform_type="media")

    def open(self) -> bool:
        """Launches or focuses Spotify desktop application."""
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.open_application("Spotify")
        if not res.success:
            webbrowser.open("spotify:")
        return True

    def is_ready(self) -> bool:
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("Spotify.exe")

    def play(self, query: Optional[str] = None) -> tuple[bool, str]:
        """
        Plays requested artist, song, or playlist on Spotify.
        If no query is given or query is generic 'music', toggles playback via Media Play.
        """
        self.open()
        if not query or query.lower().strip() in ("music", "songs", "a song", "track"):
            # Resume/Play current track via Windows Media Key
            ok = _send_media_key(VK_MEDIA_PLAY_PAUSE)
            return True, "Resumed music playback on Spotify."

        clean_q = query.strip()
        # Launch search in Spotify client via protocol
        uri = f"spotify:search:{urllib.parse.quote(clean_q)}"
        try:
            webbrowser.open(uri)
            # Give Spotify a moment to focus and load search results, then press Enter
            try:
                import pyautogui
                time.sleep(1.0)
                pyautogui.press("enter")
            except Exception:
                pass
            return True, f"Playing '{clean_q}' on Spotify."
        except Exception as e:
            return False, f"Failed to play '{clean_q}' on Spotify: {e}"

    def pause(self) -> tuple[bool, str]:
        """Pauses Spotify playback."""
        _send_media_key(VK_MEDIA_PLAY_PAUSE)
        return True, "Paused Spotify playback."

    def resume(self) -> tuple[bool, str]:
        """Resumes Spotify playback."""
        _send_media_key(VK_MEDIA_PLAY_PAUSE)
        return True, "Resumed Spotify playback."

    def next_track(self) -> tuple[bool, str]:
        """Skips to the next track."""
        _send_media_key(VK_MEDIA_NEXT_TRACK)
        return True, "Skipped to next track on Spotify."

    def previous_track(self) -> tuple[bool, str]:
        """Goes to the previous track."""
        _send_media_key(VK_MEDIA_PREV_TRACK)
        return True, "Returned to previous track on Spotify."

    def is_playing(self) -> bool:
        return self.is_ready()


class MockSpotifyAdapter(SpotifyAdapter):
    """Mock Spotify adapter for deterministic testing."""

    def __init__(self):
        super().__init__()
        self.current_query: Optional[str] = None
        self.playback_state: str = "stopped"

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def play(self, query: Optional[str] = None) -> tuple[bool, str]:
        self.current_query = query or "music"
        self.playback_state = "playing"
        return True, f"Playing '{self.current_query}' on Spotify."

    def pause(self) -> tuple[bool, str]:
        self.playback_state = "paused"
        return True, "Paused Spotify playback."

    def resume(self) -> tuple[bool, str]:
        self.playback_state = "playing"
        return True, "Resumed Spotify playback."

    def next_track(self) -> tuple[bool, str]:
        return True, "Skipped to next track on Spotify."

    def previous_track(self) -> tuple[bool, str]:
        return True, "Returned to previous track on Spotify."


_global_spotify_adapter: Optional[SpotifyAdapter] = None


def get_spotify_adapter() -> SpotifyAdapter:
    global _global_spotify_adapter
    if _global_spotify_adapter is None:
        _global_spotify_adapter = SpotifyAdapter()
    return _global_spotify_adapter


def set_spotify_adapter(adapter: SpotifyAdapter):
    global _global_spotify_adapter
    _global_spotify_adapter = adapter


def reset_spotify_adapter():
    global _global_spotify_adapter
    _global_spotify_adapter = None
