"""
Jarvis Computer Vision Study Focus & Drowsiness Monitor Manager

Integrates the user's computer vision focus/eye-movement detector cleanly into
Jarvis with an explicit CAMERA-OFF-BY-DEFAULT guarantee:
- The webcam NEVER opens at Jarvis startup or in standby mode.
- The camera opens ONLY when the user explicitly commands "start the study session"
  (or equivalent), and releases immediately when stopped.
- Auto-discovers any custom CV model script dropped by the user into:
    * vision/study_focus.py (or models/study_focus.py or ./study_focus.py)
    * or any *focus* / *study* / *drows*.py inside vision/ or models/
    * or via env var JARVIS_STUDY_SCRIPT
- Also provides a ready-to-run built-in OpenCV face+eye focus/drowsiness
  edge pipeline fallback (offline, using cv2 Haar cascades) if the user hasn't
  placed their custom script yet or wants instant testing.
"""

from __future__ import annotations

import datetime
import glob
import importlib.util
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Tuple


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VISION_DIR = os.path.join(PROJECT_ROOT, "vision")
MODELS_DIR = os.path.join(PROJECT_ROOT, "models")


@dataclass
class StudySessionStats:
    """Telemetry recorded during a live CV study focus session."""

    active: bool = False
    mode: str = "idle"  # "custom_api", "custom_subprocess", "builtin_cv"
    script_path: Optional[str] = None
    started_at: Optional[datetime.datetime] = None
    current_state: str = "FOCUSED"  # FOCUSED | DISTRACTED | DROWSY
    focused_seconds: float = 0.0
    distracted_seconds: float = 0.0
    drowsy_seconds: float = 0.0
    drowsy_alerts: int = 0
    distracted_alerts: int = 0

    @property
    def total_seconds(self) -> float:
        return self.focused_seconds + self.distracted_seconds + self.drowsy_seconds

    @property
    def focus_percentage(self) -> float:
        tot = self.total_seconds
        if tot <= 0.1:
            return 100.0
        return round((self.focused_seconds / tot) * 100.0, 1)


class StudyFocusManager:
    """
    Controls lifecycle of the CV Study Focus session.
    Guarantees only one camera session runs at a time and releases webcam hardware cleanly.
    """

    def __init__(self, project_root: str = PROJECT_ROOT):
        self.project_root = project_root
        self.vision_dir = os.path.join(project_root, "vision")
        self.models_dir = os.path.join(project_root, "models")
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._subprocess: Optional[subprocess.Popen] = None
        self.stats = StudySessionStats()

    @property
    def is_running(self) -> bool:
        with self._lock:
            if self._subprocess is not None:
                if self._subprocess.poll() is None:
                    return True
                self._subprocess = None
            if self._thread is not None and self._thread.is_alive():
                return True
            return False

    # ── Custom User Model Discovery ───────────────────────────────────────────

    def discover_custom_script(self) -> Optional[str]:
        """Locate the user's custom CV focus model script if present."""
        env_path = os.getenv("JARVIS_STUDY_SCRIPT", "").strip()
        if env_path and os.path.isfile(env_path):
            return os.path.abspath(env_path)

        explicit_candidates = [
            os.path.join(self.vision_dir, "study_focus.py"),
            os.path.join(self.vision_dir, "focus_detector.py"),
            os.path.join(self.vision_dir, "focus_model.py"),
            os.path.join(self.models_dir, "study_focus.py"),
            os.path.join(self.models_dir, "focus_detector.py"),
            os.path.join(self.project_root, "study_focus.py"),
            os.path.join(self.project_root, "focus_detector.py"),
        ]
        for c in explicit_candidates:
            if os.path.isfile(c):
                return os.path.abspath(c)

        # Pattern scan strictly inside vision/ and models/ (safe, fast, zero deep recursion)
        for folder in (self.vision_dir, self.models_dir):
            if os.path.isdir(folder):
                for pat in ("*focus*.py", "*study*.py", "*drows*.py", "*eye*.py"):
                    matches = sorted(glob.glob(os.path.join(folder, pat)))
                    for m in matches:
                        if not os.path.basename(m).startswith("test_"):
                            return os.path.abspath(m)

        return None

    # ── Session Lifecycle ─────────────────────────────────────────────────────

    def start_session(
        self,
        speak_alert_fn: Optional[Callable[[str], None]] = None,
        on_status_fn: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str]:
        """
        Open the webcam and begin focus monitoring.
        Only called on explicit user voice/text request ("start the study session").
        """
        with self._lock:
            if self.is_running:
                return True, "Study session is already active, sir."

            self._stop_event.clear()
            self.stats = StudySessionStats(
                active=True,
                started_at=datetime.datetime.now(),
                current_state="FOCUSED",
            )

            custom_script = self.discover_custom_script()
            if custom_script:
                self.stats.script_path = custom_script
                # Inspect module first for an in-process hook (run_focus_session / FocusDetector)
                hook_fn = self._try_load_hook(custom_script)
                if hook_fn is not None:
                    self.stats.mode = "custom_api"
                    self._thread = threading.Thread(
                        target=self._run_custom_hook,
                        args=(hook_fn, speak_alert_fn, on_status_fn),
                        daemon=True,
                        name="Jarvis-StudyCV-Hook",
                    )
                    self._thread.start()
                    name = os.path.basename(custom_script)
                    return True, f"Study session started using your custom model ({name}), opening camera now, sir."

                # Otherwise launch the user's standalone CV script directly in its own process!
                self.stats.mode = "custom_subprocess"
                try:
                    self._subprocess = subprocess.Popen(
                        [sys.executable, custom_script],
                        cwd=os.path.dirname(custom_script),
                    )
                    # Background watcher thread logs session completion when window closes
                    self._thread = threading.Thread(
                        target=self._watch_subprocess,
                        args=(on_status_fn,),
                        daemon=True,
                        name="Jarvis-StudyCV-Subproc",
                    )
                    self._thread.start()
                    name = os.path.basename(custom_script)
                    return True, f"Launching your study focus model ({name}) with camera access now, sir."
                except Exception as e:
                    self.stats.active = False
                    return False, f"Could not launch study focus script {custom_script}: {e}"

            # No custom script dropped yet -> run Jarvis built-in offline OpenCV eye/face focus monitor
            self.stats.mode = "builtin_cv"
            self._thread = threading.Thread(
                target=self._run_builtin_opencv_monitor,
                args=(speak_alert_fn, on_status_fn),
                daemon=True,
                name="Jarvis-StudyCV-Builtin",
            )
            self._thread.start()
            return True, "Study session started. Opening camera with eye and focus tracking now, sir."

    def stop_session(self) -> Tuple[bool, str]:
        """Stop the active camera session, release webcam hardware, and record summary."""
        with self._lock:
            if not self.is_running and not self.stats.active:
                return False, "No study session is currently running, sir."

            self._stop_event.set()

            if self._subprocess is not None and self._subprocess.poll() is None:
                try:
                    self._subprocess.terminate()
                    self._subprocess.wait(timeout=3.0)
                except Exception:
                    try:
                        self._subprocess.kill()
                    except Exception:
                        pass
                self._subprocess = None

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)

        with self._lock:
            self.stats.active = False
            elapsed = 0.0
            if self.stats.started_at:
                elapsed = (datetime.datetime.now() - self.stats.started_at).total_seconds()
            mins = int(elapsed // 60)
            secs = int(elapsed % 60)

            if self.stats.total_seconds > 2:
                summary = (
                    f"Study session ended, sir. Duration: {mins} minutes {secs} seconds. "
                    f"Focus score: {self.stats.focus_percentage} percent, "
                    f"with {self.stats.drowsy_alerts} drowsiness alerts."
                )
            else:
                summary = f"Study session ended and camera closed, sir. Duration: {mins} minutes {secs} seconds."

            self._record_session_memory(summary)
            return True, summary

    def get_status_summary(self) -> str:
        """Return live telemetry summary of current or last study session."""
        custom = self.discover_custom_script()
        model_info = f"custom model '{os.path.basename(custom)}'" if custom else "built-in OpenCV eye monitor"
        if self.is_running:
            elapsed = 0.0
            if self.stats.started_at:
                elapsed = (datetime.datetime.now() - self.stats.started_at).total_seconds()
            mins = int(elapsed // 60)
            if self.stats.total_seconds > 1:
                return (
                    f"Study session active for {mins} minutes using {model_info}. "
                    f"Current state: {self.stats.current_state}. Focus score: {self.stats.focus_percentage} percent, sir."
                )
            return f"Study session active for {mins} minutes using {model_info}, sir."

        return (
            f"Study session is currently idle (camera off) and configured to use {model_info}. "
            "Say 'start the study session' whenever you're ready, sir."
        )

    # ── Internal Runners ──────────────────────────────────────────────────────

    def _try_load_hook(self, script_path: str) -> Optional[Callable]:
        """Check if user script defines run_focus_session(stop_event, on_state) or FocusDetector."""
        try:
            spec = importlib.util.spec_from_file_location("jarvis_user_study_focus", script_path)
            if not spec or not spec.loader:
                return None
            # Quick AST/text inspection first so standalone scripts with top-level cv2.VideoCapture don't auto-execute on import!
            with open(script_path, "r", encoding="utf-8", errors="ignore") as f:
                src = f.read()
            if "def run_focus_session" not in src and "class FocusDetector" not in src:
                return None

            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "run_focus_session") and callable(mod.run_focus_session):
                return mod.run_focus_session
            if hasattr(mod, "FocusDetector"):
                detector = mod.FocusDetector()
                if hasattr(detector, "run") and callable(detector.run):
                    return detector.run
        except Exception as e:
            print(f"[Jarvis-StudyCV] Hook load note (falling back to subprocess): {e}")
        return None

    def _run_custom_hook(
        self,
        hook_fn: Callable,
        speak_alert_fn: Optional[Callable[[str], None]],
        on_status_fn: Optional[Callable[[str], None]],
    ) -> None:
        last_alert_ts = 0.0

        def _on_state(state: str):
            nonlocal last_alert_ts
            norm = (state or "FOCUSED").strip().upper()
            self.stats.current_state = norm
            if on_status_fn:
                on_status_fn(f"Study Mode: {norm}")
            now = time.time()
            if norm == "DROWSY" and now - last_alert_ts > 20.0:
                last_alert_ts = now
                self.stats.drowsy_alerts += 1
                if speak_alert_fn:
                    speak_alert_fn("Sir, you appear drowsy. Take a quick stretch or sip of water.")
            elif norm == "DISTRACTED" and now - last_alert_ts > 30.0:
                last_alert_ts = now
                self.stats.distracted_alerts += 1
                if speak_alert_fn:
                    speak_alert_fn("Gentle reminder sir, please stay focused on your study session.")

        try:
            try:
                hook_fn(stop_event=self._stop_event, on_state=_on_state)
            except TypeError:
                hook_fn()
        except Exception as e:
            print(f"[Jarvis-StudyCV] Custom hook error: {e}")
        finally:
            self.stats.active = False

    def _watch_subprocess(self, on_status_fn: Optional[Callable[[str], None]]) -> None:
        try:
            if self._subprocess:
                self._subprocess.wait()
        finally:
            self._subprocess = None
            self.stats.active = False
            if on_status_fn:
                on_status_fn("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")

    def _run_builtin_opencv_monitor(
        self,
        speak_alert_fn: Optional[Callable[[str], None]],
        on_status_fn: Optional[Callable[[str], None]],
    ) -> None:
        """
        Offline OpenCV computer vision study monitor using bundled Haar cascades
        (frontal face + eyes). Releases webcam hardware immediately on stop or 'Q'.
        """
        cap = None
        try:
            import cv2

            face_xml = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
            eye_xml = os.path.join(cv2.data.haarcascades, "haarcascade_eye.xml")
            face_cascade = cv2.CascadeClassifier(face_xml)
            eye_cascade = cv2.CascadeClassifier(eye_xml)

            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                if speak_alert_fn:
                    speak_alert_fn("Unable to access the camera for your study session, sir.")
                return

            last_ts = time.perf_counter()
            no_face_since: Optional[float] = None
            no_eye_since: Optional[float] = None
            last_voice_alert = 0.0
            win_name = "Jarvis Study Focus Monitor (Press Q to End)"

            while not self._stop_event.is_set():
                ok, frame = cap.read()
                now = time.perf_counter()
                dt = min(0.25, max(0.01, now - last_ts))
                last_ts = now

                if not ok or frame is None:
                    time.sleep(0.05)
                    continue

                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80))

                state = "FOCUSED"
                if len(faces) == 0:
                    if no_face_since is None:
                        no_face_since = now
                    no_eye_since = None
                    if (now - no_face_since) >= 2.5:
                        state = "DISTRACTED"
                else:
                    no_face_since = None
                    # Inspect largest face for open eyes
                    x, y, w, h = max(faces, key=lambda r: r[2] * r[3])
                    cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 220, 120), 2)
                    roi_gray = gray[y : y + int(h * 0.6), x : x + w]
                    eyes = eye_cascade.detectMultiScale(roi_gray, scaleFactor=1.1, minNeighbors=4, minSize=(18, 18))

                    if len(eyes) == 0:
                        if no_eye_since is None:
                            no_eye_since = now
                        if (now - no_eye_since) >= 2.0:
                            state = "DROWSY"
                    else:
                        no_eye_since = None
                        for ex, ey, ew, eh in eyes[:2]:
                            cv2.rectangle(
                                frame,
                                (x + ex, y + ey),
                                (x + ex + ew, y + ey + eh),
                                (255, 210, 0),
                                2,
                            )

                self.stats.current_state = state
                if state == "FOCUSED":
                    self.stats.focused_seconds += dt
                    color = (0, 230, 120)
                elif state == "DISTRACTED":
                    self.stats.distracted_seconds += dt
                    color = (0, 180, 255)
                else:
                    self.stats.drowsy_seconds += dt
                    color = (0, 60, 255)

                # Non-spam voice nudges
                wall_now = time.time()
                if state == "DROWSY" and wall_now - last_voice_alert > 25.0:
                    last_voice_alert = wall_now
                    self.stats.drowsy_alerts += 1
                    if speak_alert_fn:
                        speak_alert_fn("Sir, eyes look drowsy. Please take a quick breather.")
                elif state == "DISTRACTED" and wall_now - last_voice_alert > 35.0:
                    last_voice_alert = wall_now
                    self.stats.distracted_alerts += 1
                    if speak_alert_fn:
                        speak_alert_fn("Sir, staying focused will boost your session score.")

                if on_status_fn:
                    on_status_fn(f"STUDY SESSION: {state} ({self.stats.focus_percentage}%)")

                # Render sleek dark HUD overlay bar
                cv2.rectangle(frame, (0, 0), (frame.shape[1], 48), (15, 18, 28), -1)
                hud = f"JARVIS FOCUS: {state}  |  SCORE: {self.stats.focus_percentage}%  |  [Q] STOP"
                cv2.putText(frame, hud, (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)
                cv2.imshow(win_name, frame)

                if (cv2.waitKey(30) & 0xFF) in (ord("q"), ord("Q"), 27):
                    self._stop_event.set()
                    break

        except Exception as e:
            print(f"[Jarvis-StudyCV] Monitor error: {e}")
        finally:
            self.stats.active = False
            try:
                if cap is not None:
                    cap.release()
                import cv2
                cv2.destroyAllWindows()
            except Exception:
                pass
            if on_status_fn:
                on_status_fn("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")

    def _record_session_memory(self, summary: str) -> None:
        try:
            from .memory import memory
            memory.add_turn(
                user_message="Study focus session",
                assistant_full=summary,
                summary=summary,
                provider="study_focus_cv",
            )
        except Exception:
            pass


# Global singleton
study_focus_manager = StudyFocusManager()
