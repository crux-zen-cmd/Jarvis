"""
Jarvis Live Background Activity Tracker
Provides real-time ChatGPT/Antigravity-style execution step transparency
across voice, planner, local router, UI automation, RAG, and cloud AI.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional


@dataclass
class ActivityEvent:
    timestamp: str
    stage: str
    message: str
    status: str = "running"  # running | done | error | info
    task_id: int = 0

    def to_dict(self) -> Dict[str, object]:
        return {
            "timestamp": self.timestamp,
            "stage": self.stage,
            "message": self.message,
            "status": self.status,
            "task_id": self.task_id,
        }


class ActivityTracker:
    """Thread-safe pub/sub tracker for background Jarvis execution steps."""

    _ICONS = {
        "running": "⟳",
        "done": "✓",
        "error": "✗",
        "info": "•",
    }

    def __init__(self, max_events: int = 200):
        self._lock = threading.RLock()
        self._events: Deque[ActivityEvent] = deque(maxlen=max_events)
        self._subscribers: List[Callable[[ActivityEvent], None]] = []
        self._task_counter = 0

    def subscribe(self, callback: Callable[[ActivityEvent], None]) -> None:
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[ActivityEvent], None]) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def start_task(self, command: str) -> int:
        with self._lock:
            self._task_counter += 1
            tid = self._task_counter
        self.emit("TASK", f"Command: {command}", status="running", task_id=tid)
        return tid

    def emit(
        self,
        stage: str,
        message: str,
        status: str = "running",
        task_id: Optional[int] = None,
    ) -> ActivityEvent:
        with self._lock:
            tid = task_id if task_id is not None else self._task_counter
            ev = ActivityEvent(
                timestamp=time.strftime("%H:%M:%S"),
                stage=stage.upper(),
                message=message,
                status=status if status in self._ICONS else "info",
                task_id=tid,
            )
            self._events.append(ev)
            subs = list(self._subscribers)

        icon = self._ICONS.get(ev.status, "•")
        print(f"  {icon} [{ev.stage}] {ev.message}")

        for cb in subs:
            try:
                cb(ev)
            except Exception:
                pass
        return ev

    def step_done(self, stage: str, message: str) -> ActivityEvent:
        return self.emit(stage, message, status="done")

    def step_error(self, stage: str, message: str) -> ActivityEvent:
        return self.emit(stage, message, status="error")

    def finish_task(self, summary: str = "Completed", success: bool = True) -> ActivityEvent:
        return self.emit("TASK", summary or "Completed", status="done" if success else "error")

    def get_recent(self, limit: int = 30) -> List[Dict[str, object]]:
        with self._lock:
            items = list(self._events)[-limit:]
        return [e.to_dict() for e in items]


activity_tracker = ActivityTracker()
