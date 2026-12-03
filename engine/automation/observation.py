"""
Jarvis Computer Automation — Screen Observation & Inspection
Inspects active windows, visible text, buttons, input fields, and dialogs
using Windows UI Automation, Win32 APIs, and process inspection.
"""

from __future__ import annotations
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any, Optional
import psutil

try:
    import uiautomation as auto
    HAS_UIA = True
except ImportError:
    HAS_UIA = False

try:
    import win32gui
    import win32process
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


@dataclass
class ScreenObservation:
    """Structured inspection of the user's active screen and window state."""
    active_window_title: str = "Unknown"
    active_process_name: str = "Unknown"
    active_pid: int = 0
    window_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    visible_text: list[str] = field(default_factory=list)
    detected_buttons: list[str] = field(default_factory=list)
    detected_inputs: list[str] = field(default_factory=list)
    detected_dialogs: list[str] = field(default_factory=list)
    screen_width: int = 1920
    screen_height: int = 1080

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_window_title": self.active_window_title,
            "active_process_name": self.active_process_name,
            "active_pid": self.active_pid,
            "window_rect": self.window_rect,
            "visible_text": self.visible_text[:25],
            "detected_buttons": self.detected_buttons[:15],
            "detected_inputs": self.detected_inputs[:10],
            "detected_dialogs": self.detected_dialogs[:5],
            "screen_width": self.screen_width,
            "screen_height": self.screen_height,
        }

    def to_summary(self) -> str:
        parts = []
        if self.active_window_title:
            parts.append(f"Active window: '{self.active_window_title}' ({self.active_process_name})")
        if self.detected_dialogs:
            parts.append(f"Dialogs: {', '.join(self.detected_dialogs)}")
        if self.detected_buttons:
            parts.append(f"Buttons: {', '.join(self.detected_buttons[:5])}")
        if self.detected_inputs:
            parts.append(f"Input fields: {', '.join(self.detected_inputs[:3])}")
        return " | ".join(parts) if parts else "Desktop active."


def get_active_window_info() -> dict[str, Any]:
    """Retrieve title, process name, PID, and dimensions of the current foreground window."""
    info = {
        "title": "",
        "process_name": "Unknown",
        "pid": 0,
        "hwnd": 0,
        "rect": (0, 0, 0, 0),
    }

    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            info["hwnd"] = hwnd
            # Title
            length = user32.GetWindowTextLengthW(hwnd)
            buff = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buff, length + 1)
            info["title"] = buff.value

            # Process ID
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value > 0:
                info["pid"] = pid.value
                try:
                    proc = psutil.Process(pid.value)
                    info["process_name"] = proc.name()
                except Exception:
                    pass

            # Rect
            rect = wintypes.RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                info["rect"] = (rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        pass

    return info


def observe_screen(max_depth: int = 3, max_controls: int = 50) -> ScreenObservation:
    """
    Inspect the active window, extracting interactive controls, visible text,
    buttons, and input fields using UI Automation.
    """
    # 1. Base window info
    win_info = get_active_window_info()
    obs = ScreenObservation(
        active_window_title=win_info["title"],
        active_process_name=win_info["process_name"],
        active_pid=win_info["pid"],
        window_rect=win_info["rect"],
    )

    # Screen dimensions
    try:
        user32 = ctypes.windll.user32
        obs.screen_width = user32.GetSystemMetrics(0)
        obs.screen_height = user32.GetSystemMetrics(1)
    except Exception:
        pass

    if not HAS_UIA:
        return obs

    # 2. UI Automation Inspection
    try:
        target_ctrl = None
        # Try finding control matching foreground window handle
        if win_info["hwnd"]:
            try:
                target_ctrl = auto.ControlFromHandle(win_info["hwnd"])
            except Exception:
                target_ctrl = None

        if not target_ctrl:
            try:
                focused = auto.GetFocusedControl()
                if focused:
                    target_ctrl = focused.GetTopLevelControl() or focused
            except Exception:
                target_ctrl = None

        if not target_ctrl:
            return obs

        # Enumerate controls in target window
        count = 0
        buttons = []
        inputs = []
        texts = []
        dialogs = []

        # Walk children with safe limits
        for ctrl in target_ctrl.GetChildren():
            count += 1
            if count > max_controls:
                break

            try:
                name = (ctrl.Name or "").strip()
                type_name = ctrl.ControlTypeName or ""

                if "Button" in type_name and name:
                    buttons.append(name)
                elif "Edit" in type_name:
                    inputs.append(name or f"Input_{len(inputs)+1}")
                elif "Text" in type_name and name:
                    texts.append(name)
                elif "Window" in type_name or "Dialog" in type_name:
                    if name:
                        dialogs.append(name)

                # Check 2nd level children for rich composite controls
                for child in ctrl.GetChildren():
                    count += 1
                    if count > max_controls:
                        break
                    child_name = (child.Name or "").strip()
                    child_type = child.ControlTypeName or ""
                    if "Button" in child_type and child_name and child_name not in buttons:
                        buttons.append(child_name)
                    elif "Edit" in child_type:
                        inputs.append(child_name or f"Input_{len(inputs)+1}")
                    elif "Text" in child_type and child_name and child_name not in texts:
                        texts.append(child_name)

            except Exception:
                continue

        obs.detected_buttons = list(dict.fromkeys(buttons))
        obs.detected_inputs = list(dict.fromkeys(inputs))
        obs.visible_text = list(dict.fromkeys(texts))
        obs.detected_dialogs = list(dict.fromkeys(dialogs))

    except Exception:
        pass

    return obs
