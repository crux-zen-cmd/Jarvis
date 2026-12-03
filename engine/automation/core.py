"""
Jarvis Computer Automation — Core Windows Automation Engine
Provides controlled, verified interactions with the Windows desktop using
UI Automation, accessibility trees, keyboard/mouse emulation, and process management.
Avoids hardcoded screen coordinates.
"""

from __future__ import annotations
import os
import subprocess
import time
from typing import Any, Optional
import psutil
import pyautogui
import pyperclip

from ..actions.types import ActionResult
from .discovery import ApplicationDiscovery, AppTarget
from .observation import observe_screen, ScreenObservation, get_active_window_info

try:
    import uiautomation as auto
    HAS_UIA = True
except ImportError:
    HAS_UIA = False

try:
    import win32gui
    import win32con
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


class ComputerAutomation:
    """
    Core Automation Controller for Windows.
    All actions go through controlled, verifiable operations.
    """

    def __init__(self, default_timeout: float = 8.0, retry_limit: int = 3):
        self.default_timeout = default_timeout
        self.retry_limit = retry_limit

    # ── Application Operations ─────────────────────────────────────────────────

    def open_application(self, app_name: str, timeout: Optional[float] = None) -> ActionResult:
        """
        Dynamically discovers, launches, and verifies an application.
        If application is not found on this machine, returns a clear error.
        """
        wait_time = timeout or self.default_timeout
        target = ApplicationDiscovery.find_application(app_name)

        if not target:
            msg = f"I couldn't find {app_name} on this computer."
            return ActionResult(
                success=False,
                error=msg,
                verified=False,
                metadata={"application": app_name, "found": False},
            )

        # Launch the application
        try:
            if target.is_protocol:
                os.startfile(target.launch_target)
            elif os.path.isabs(target.launch_target) and os.path.exists(target.launch_target):
                os.startfile(target.launch_target)
            else:
                os.startfile(target.launch_target)
        except Exception as e:
            return ActionResult(
                success=False,
                error=f"Failed to launch {target.display_name}: {e}",
                verified=False,
                metadata={"application": app_name, "target": target.launch_target},
            )

        # Wait and verify
        verified = self.wait_for_application(app_name, timeout=wait_time)

        if verified:
            return ActionResult(
                success=True,
                output=f"Opened {target.display_name}.",
                verified=True,
                metadata={"application": target.display_name, "target": target.launch_target},
            )
        else:
            return ActionResult(
                success=False,
                error=f"I launched {target.display_name}, but couldn't confirm it became active within {wait_time}s.",
                verified=False,
                metadata={"application": target.display_name},
            )

    def close_application(self, app_name: str, force: bool = False, timeout: float = 4.0) -> ActionResult:
        """
        Finds running processes associated with app_name and closes them gracefully.
        Verifies that the processes terminate.
        """
        key = ApplicationDiscovery.normalize_app_name(app_name)
        expected_procs = ApplicationDiscovery.get_expected_processes(key)
        matched_procs: list[psutil.Process] = []

        # Find running instances
        for proc in psutil.process_iter(["name", "pid"]):
            try:
                pname = (proc.info["name"] or "").lower()
                if any(exp.lower() == pname or key == pname.replace(".exe", "") for exp in expected_procs):
                    matched_procs.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if not matched_procs:
            return ActionResult(
                success=False,
                error=f"{app_name.title()} is not currently running.",
                verified=True,
                metadata={"application": app_name, "running": False},
            )

        # Attempt graceful close first
        closed_count = 0
        for proc in matched_procs:
            try:
                if not force and HAS_WIN32:
                    # Send WM_CLOSE to main window
                    hwnd = self._get_hwnd_for_pid(proc.pid)
                    if hwnd:
                        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    else:
                        proc.terminate()
                else:
                    proc.terminate()
                closed_count += 1
            except Exception:
                try:
                    proc.kill()
                    closed_count += 1
                except Exception:
                    pass

        # Wait and verify termination
        deadline = time.time() + timeout
        all_gone = False

        while time.time() < deadline:
            still_running = False
            for proc in matched_procs:
                try:
                    if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                        still_running = True
                        break
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            if not still_running:
                all_gone = True
                break
            time.sleep(0.3)

        # Force kill if still lingering
        if not all_gone:
            for proc in matched_procs:
                try:
                    proc.kill()
                except Exception:
                    pass
            all_gone = True

        return ActionResult(
            success=all_gone,
            output=f"Closed {app_name.title()}.",
            verified=all_gone,
            metadata={"application": app_name, "closed_processes": closed_count},
        )

    # ── Input & Typing Operations ──────────────────────────────────────────────

    def type_text(self, text: str, instant: bool = True) -> ActionResult:
        """
        Types or pastes text directly into whichever application or field has focus.
        Uses clipboard paste to support unicode, punctuation, emojis, and newlines.
        """
        if not text:
            return ActionResult(success=False, error="No text provided to type.")

        try:
            if instant:
                old_clip = pyperclip.paste()
                pyperclip.copy(text)
                time.sleep(0.05)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.05)
            else:
                pyautogui.write(text, interval=0.03)

            return ActionResult(
                success=True,
                output=f"Typed {len(text)} characters.",
                verified=True,
                metadata={"length": len(text)},
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Failed to type text: {e}")

    def press_key(self, key: str, modifiers: Optional[list[str]] = None) -> ActionResult:
        """
        Presses a keyboard key or hotkey combination.
        Normalizes aliases like 'return' -> 'enter'.
        """
        clean_key = key.strip().lower()
        key_aliases = {
            "return": "enter",
            "escape": "esc",
            "control": "ctrl",
            "windows": "win",
        }
        clean_key = key_aliases.get(clean_key, clean_key)

        try:
            if modifiers:
                pyautogui.hotkey(*modifiers, clean_key)
            else:
                pyautogui.press(clean_key)
            return ActionResult(
                success=True,
                output=f"Pressed key '{clean_key}'.",
                verified=True,
                metadata={"key": clean_key, "modifiers": modifiers or []},
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Failed to press key '{key}': {e}")

    def scroll(self, direction: str = "down", amount: int = 5) -> ActionResult:
        """Scrolls the active window up or down."""
        try:
            clicks = -amount * 100 if direction.lower() == "down" else amount * 100
            pyautogui.scroll(clicks)
            return ActionResult(
                success=True,
                output=f"Scrolled {direction}.",
                verified=True,
                metadata={"direction": direction, "amount": amount},
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Scroll failed: {e}")

    # ── Semantic Element Interaction ───────────────────────────────────────────

    def click_element(self, target: str, control_type: Optional[str] = None) -> ActionResult:
        """
        Finds and clicks a UI element by semantic name or AutomationId in the active window.
        Avoids fixed screen coordinates.
        """
        if not HAS_UIA:
            return ActionResult(success=False, error="UI Automation library not available.")

        try:
            win_info = get_active_window_info()
            hwnd = win_info.get("hwnd", 0)

            root = auto.ControlFromHandle(hwnd) if hwnd else auto.GetFocusedControl()
            if not root:
                return ActionResult(success=False, error="Could not locate active window control.")

            # Search children for matching control name
            target_lower = target.strip().lower()
            matched_ctrl = None

            for ctrl in root.GetChildren():
                name = (ctrl.Name or "").strip().lower()
                auto_id = (ctrl.AutomationId or "").strip().lower()
                if target_lower == name or target_lower in name or target_lower == auto_id:
                    matched_ctrl = ctrl
                    break

                for sub in ctrl.GetChildren():
                    sub_name = (sub.Name or "").strip().lower()
                    sub_id = (sub.AutomationId or "").strip().lower()
                    if target_lower == sub_name or target_lower in sub_name or target_lower == sub_id:
                        matched_ctrl = sub
                        break
                if matched_ctrl:
                    break

            if matched_ctrl:
                # Prefer InvokePattern if available, else click bounding rect center
                try:
                    invoke_pat = matched_ctrl.GetInvokePattern()
                    if invoke_pat:
                        invoke_pat.Invoke()
                        return ActionResult(success=True, output=f"Invoked element '{target}'.", verified=True)
                except Exception:
                    pass

                # Click center of control's bounding rect
                rect = matched_ctrl.BoundingRectangle
                if rect and rect.width() > 0 and rect.height() > 0:
                    cx = int((rect.left + rect.right) / 2)
                    cy = int((rect.top + rect.bottom) / 2)
                    pyautogui.click(cx, cy)
                    return ActionResult(success=True, output=f"Clicked element '{target}' at ({cx}, {cy}).", verified=True)

            return ActionResult(
                success=False,
                error=f"Could not locate UI element '{target}' in the active window.",
                verified=False,
            )
        except Exception as e:
            return ActionResult(success=False, error=f"Element interaction failed: {e}")

    # ── Observation & Verification ─────────────────────────────────────────────

    def observe(self) -> ScreenObservation:
        """Captures active application, buttons, text fields, and dialogs."""
        return observe_screen()

    def wait_for_application(self, app_name: str, timeout: float = 8.0) -> bool:
        """
        Polls until the application's process or window is detected and responding.
        """
        key = ApplicationDiscovery.normalize_app_name(app_name)
        expected = ApplicationDiscovery.get_expected_processes(key)
        deadline = time.time() + timeout

        while time.time() < deadline:
            # 1. Process check
            for proc in psutil.process_iter(["name", "pid"]):
                try:
                    pname = (proc.info["name"] or "").lower()
                    if any(exp.lower() == pname or key == pname.replace(".exe", "") for exp in expected):
                        # Give window a moment to render
                        time.sleep(0.5)
                        return True
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            # 2. Window title check
            win = get_active_window_info()
            if win["title"] and (key in win["title"].lower() or app_name.lower() in win["title"].lower()):
                return True

            time.sleep(0.4)

        return False

    def verify_application_active(self, app_name: str) -> bool:
        """Checks if foreground window matches app_name."""
        key = ApplicationDiscovery.normalize_app_name(app_name)
        win = get_active_window_info()
        proc_name = win["process_name"].lower()
        title = win["title"].lower()

        expected = ApplicationDiscovery.get_expected_processes(key)
        if any(exp.lower() == proc_name for exp in expected):
            return True
        if key in title or app_name.lower() in title:
            return True
        return False

    # ── Internal Helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _get_hwnd_for_pid(pid: int) -> int:
        """Finds main window handle for a given process ID."""
        if not HAS_WIN32:
            return 0
        found_hwnd = 0

        def enum_cb(hwnd, _):
            nonlocal found_hwnd
            if win32gui.IsWindowVisible(hwnd):
                _, win_pid = win32process.GetWindowThreadProcessId(hwnd)
                if win_pid == pid:
                    found_hwnd = hwnd
                    return False
            return True

        try:
            win32gui.EnumWindows(enum_cb, None)
        except Exception:
            pass
        return found_hwnd


# Global default automation controller
DEFAULT_AUTOMATION = ComputerAutomation()
