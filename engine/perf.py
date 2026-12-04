"""
Jarvis 2.0 Performance Monitoring & Telemetry Engine
Tracks real P50, P95, and average latencies across wake-word, voice capture,
STT, routing, app launch, AI response, TTS first-audio, and end-to-end execution
using time.perf_counter(), alongside live CPU and memory usage via psutil.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Deque, Dict, Iterator, List, Optional

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False


TRACKED_METRICS = (
    "wake_word_ms",
    "voice_capture_ms",
    "voice_onset_wait_ms",
    "speech_utterance_ms",
    "voice_no_speech_timeout_ms",
    "voice_fallback_ms",
    "stt_ms",
    "local_stt_ms",
    "cloud_stt_ms",
    "google_en_in_stt_ms",
    "google_en_us_stt_ms",
    "sarvam_stt_ms",
    "routing_ms",
    "planning_ms",
    "action_execution_ms",
    "tool_execution_ms",
    "app_launch_ms",
    "ai_provider_ms",
    "ai_context_build_ms",
    "ai_memory_save_ms",
    "ai_gemini_api_ms",
    "ai_chatgpt_api_ms",
    "ai_claude_api_ms",
    "ai_sarvam_api_ms",
    "ai_model_fallback_ms",
    "ai_turn_ms",
    "tts_queue_wait_ms",
    "tts_generation_ms",
    "tts_first_audio_ms",
    "total_command_ms",
)

TRACKED_COUNTERS = (
    "wake_detections",
    "false_wake_activations",
    "stt_failures",
    "total_commands",
    "local_routed",
    "ai_routed",
    "external_routed",
    "tts_interruptions",
    "ai_api_errors",
    "ai_model_fallbacks",
)


@dataclass
class MetricStats:
    count: int
    avg_ms: float
    p50_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float
    last_ms: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "count": self.count,
            "avg_ms": round(self.avg_ms, 2),
            "p50_ms": round(self.p50_ms, 2),
            "p95_ms": round(self.p95_ms, 2),
            "min_ms": round(self.min_ms, 2),
            "max_ms": round(self.max_ms, 2),
            "last_ms": round(self.last_ms, 2),
        }


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


class PerformanceMonitor:
    """Thread-safe rolling latency & resource telemetry tracker."""

    def __init__(self, window_size: int = 200):
        self._lock = threading.RLock()
        self._window_size = window_size
        self._samples: Dict[str, Deque[float]] = {
            name: deque(maxlen=window_size) for name in TRACKED_METRICS
        }
        self._counters: Dict[str, int] = {name: 0 for name in TRACKED_COUNTERS}
        self._proc = psutil.Process() if HAS_PSUTIL else None
        if self._proc:
            try:
                self._proc.cpu_percent(interval=None)
            except Exception:
                pass

    def record(self, metric: str, elapsed_ms: float) -> None:
        if elapsed_ms < 0:
            elapsed_ms = 0.0
        with self._lock:
            buf = self._samples.get(metric)
            if buf is None:
                buf = deque(maxlen=self._window_size)
                self._samples[metric] = buf
            buf.append(float(elapsed_ms))

    def increment(self, counter: str, delta: int = 1) -> None:
        with self._lock:
            self._counters[counter] = self._counters.get(counter, 0) + delta

    @contextmanager
    def measure(self, metric: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.record(metric, (time.perf_counter() - start) * 1000.0)

    def get_metric_stats(self, metric: str) -> Optional[MetricStats]:
        with self._lock:
            vals = list(self._samples.get(metric) or ())
        if not vals:
            return None
        s = sorted(vals)
        return MetricStats(
            count=len(vals),
            avg_ms=sum(vals) / len(vals),
            p50_ms=_percentile(s, 50.0),
            p95_ms=_percentile(s, 95.0),
            min_ms=s[0],
            max_ms=s[-1],
            last_ms=vals[-1],
        )

    def get_system_resources(self) -> Dict[str, float]:
        if not HAS_PSUTIL or not self._proc:
            return {"cpu_percent": 0.0, "process_cpu_percent": 0.0, "ram_mb": 0.0, "system_ram_percent": 0.0}
        try:
            sys_cpu = float(psutil.cpu_percent(interval=0))
            proc_cpu = float(self._proc.cpu_percent(interval=None))
            ram_mb = float(self._proc.memory_info().rss) / (1024.0 * 1024.0)
            sys_ram = float(psutil.virtual_memory().percent)
            return {
                "cpu_percent": round(sys_cpu, 1),
                "process_cpu_percent": round(proc_cpu, 1),
                "ram_mb": round(ram_mb, 1),
                "system_ram_percent": round(sys_ram, 1),
            }
        except Exception:
            return {"cpu_percent": 0.0, "process_cpu_percent": 0.0, "ram_mb": 0.0, "system_ram_percent": 0.0}

    def get_summary(self) -> Dict[str, Any]:
        metrics_out: Dict[str, Any] = {}
        with self._lock:
            metric_keys = list(self._samples.keys())
            counters_copy = dict(self._counters)
        for key in metric_keys:
            st = self.get_metric_stats(key)
            if st is not None:
                metrics_out[key] = st.to_dict()
        return {
            "metrics": metrics_out,
            "counters": counters_copy,
            "resources": self.get_system_resources(),
        }

    def format_compact_badge(self) -> str:
        """Compact single-line status string suitable for GUI footer."""
        stt = self.get_metric_stats("stt_ms")
        tot = self.get_metric_stats("total_command_ms")
        tts = self.get_metric_stats("tts_first_audio_ms")
        res = self.get_system_resources()
        parts: List[str] = []
        if stt:
            parts.append(f"STT:{stt.p50_ms:.0f}ms")
        if tot:
            parts.append(f"CMD:{tot.p50_ms:.0f}ms")
        if tts:
            parts.append(f"TTS:{tts.p50_ms:.0f}ms")
        if res["ram_mb"] > 0:
            parts.append(f"MEM:{res['ram_mb']:.0f}MB")
        return " | ".join(parts) if parts else "PERF: READY"

    def format_report(self) -> str:
        snap = self.get_summary()
        lines = ["=== JARVIS 2.0 PERFORMANCE TELEMETRY ==="]
        res = snap["resources"]
        lines.append(
            f"System CPU: {res['cpu_percent']}% | Jarvis RAM: {res['ram_mb']} MB | Sys RAM: {res['system_ram_percent']}%"
        )
        lines.append("Counters: " + ", ".join(f"{k}={v}" for k, v in snap["counters"].items()))
        if snap["metrics"]:
            for name, m in snap["metrics"].items():
                lines.append(
                    f"  {name:20s} n={m['count']:<3d} p50={m['p50_ms']:>7.1f}ms p95={m['p95_ms']:>7.1f}ms avg={m['avg_ms']:>7.1f}ms"
                )
        else:
            lines.append("  No latency samples recorded yet.")
        return "\n".join(lines)

    def reset(self) -> None:
        with self._lock:
            for buf in self._samples.values():
                buf.clear()
            for k in self._counters:
                self._counters[k] = 0


perf_monitor = PerformanceMonitor()
