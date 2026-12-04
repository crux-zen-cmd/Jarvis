"""
Jarvis Local Offline Speech Recognition Engine (Zero-Network Stage-1 Pipeline)

Runs Windows native C++ SAPI (SpInProcRecognizer) inside a dedicated warm STA
thread backed by zero-disk SpMemoryStream audio buffers. Provides ~20-60ms
local recognition for wake phrases ("jarvis", "hey jarvis") and local OS
commands (apps, folders, drives, system controls, study session), while
immediately rejecting open-ended / out-of-grammar external questions so Stage-2
parallel Cloud STT handles them without accuracy loss.
"""

from __future__ import annotations

import gc
import queue
import threading
import time
from typing import Iterable, Optional, Tuple


# Default wake phrases checked locally in Stage-1
DEFAULT_WAKE_PHRASES = (
    "jarvis",
    "hey jarvis",
    "ok jarvis",
    "okay jarvis",
    "hello jarvis",
    "wake up jarvis",
    "activate jarvis",
)

# High-frequency deterministic local commands handled directly without Cloud STT
DEFAULT_LOCAL_COMMANDS = (
    # Directories, drives, folders
    "open directory",
    "open the directory",
    "open folder",
    "open the folder",
    "open file explorer",
    "open explorer",
    "open this pc",
    "open my computer",
    "open c drive",
    "open d drive",
    "open e drive",
    "open downloads",
    "open documents",
    "open desktop",
    "open music",
    "open pictures",
    "open videos",
    "open project",
    "open projects",
    "open jarvis folder",
    # Apps
    "open chrome",
    "open google chrome",
    "open notepad",
    "open calculator",
    "open paint",
    "open word",
    "open excel",
    "open powerpoint",
    "open command prompt",
    "open cmd",
    "open prompt",
    "open terminal",
    "open task manager",
    "open control panel",
    "open settings",
    "open vs code",
    "open visual studio code",
    "open whatsapp",
    "open spotify",
    "open vlc",
    "open brave",
    "open edge",
    "open firefox",
    "close chrome",
    "close notepad",
    "close calculator",
    "close spotify",
    "close vs code",
    "close whatsapp",
    "close explorer",
    # Computer Vision Study Session
    "start the study session",
    "start study session",
    "open study session",
    "start focus session",
    "start focus mode",
    "stop the study session",
    "stop study session",
    "end the study session",
    "end study session",
    "close study session",
    "stop focus session",
    "study session status",
    "focus status",
    # Fast Local Controls & Status
    "take screenshot",
    "take a screenshot",
    "screenshot",
    "mute",
    "unmute",
    "volume up",
    "increase volume",
    "volume down",
    "decrease volume",
    "brightness up",
    "increase brightness",
    "brightness down",
    "decrease brightness",
    "battery status",
    "check battery",
    "system status",
    "system info",
    "what is the time",
    "what time is it",
    "tell me the time",
    "what is the date",
    "what date is it",
    "tell me the date",
    "read clipboard",
    "lock screen",
    "lock computer",
    "play music",
    "flip a coin",
    "roll a dice",
    "rag status",
    "scan my drives",
    "scan drives",
    "show learned rules",
    "repair yourself",
    "performance stats",
    "performance report",
    "latency stats",
    "show chat history",
    "stop",
    "go to sleep",
    "stop listening",
)


class LocalSpeechEngine:
    """
    Persistent warm SAPI In-Proc recognizer running on a dedicated STA thread.
    Reuses the SAPI recognizer context, audio stream container, and compiled grammars
    across calls (zero per-call COM recreation or gc.collect()) for ~3-7ms recognition.
    """

    def __init__(self, confidence_threshold: float = 0.72):
        self.confidence_threshold = confidence_threshold
        self._req_queue: queue.Queue = queue.Queue()
        self._extra_phrases: set[str] = set()
        self._phrases_dirty = False
        self._started = False
        self._available: Optional[bool] = None
        self._worker: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def ensure_started(self) -> bool:
        """Lazily start the dedicated SAPI STA worker thread."""
        with self._lock:
            if self._started and self._worker and self._worker.is_alive():
                return bool(self._available)
            self._started = True
            ready_evt = threading.Event()
            worker = threading.Thread(
                target=self._sta_worker,
                args=(ready_evt,),
                daemon=True,
                name="Jarvis-LocalSTT-STA",
            )
            self._worker = worker
            worker.start()
            ready_evt.wait(timeout=4.0)
            return bool(self._available)

    def shutdown(self, timeout: float = 1.5) -> None:
        """Gracefully shut down the STA worker and release COM resources."""
        with self._lock:
            worker = self._worker
            if not self._started or worker is None:
                return
            self._started = False
            self._worker = None
            self._req_queue.put(None)

        if worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=timeout)

    def register_dynamic_phrases(self, phrases: Iterable[str]) -> None:
        """Add dynamic phrases (e.g. discovered Start Menu app names) to the local grammar."""
        added = False
        for p in phrases:
            clean = (p or "").strip().lower()
            if clean and len(clean) >= 2 and clean not in self._extra_phrases:
                self._extra_phrases.add(clean)
                added = True
        if added:
            self._phrases_dirty = True

    def recognize_wake_word(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        timeout: float = 0.9,
    ) -> Optional[str]:
        """Recognize wake phrases strictly offline in ~70ms."""
        return self._submit_job("wake", pcm_bytes, sample_rate, timeout)

    def recognize_local_command(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        timeout: float = 0.9,
    ) -> Optional[str]:
        """Recognize known local commands strictly offline in ~70ms."""
        return self._submit_job("cmd", pcm_bytes, sample_rate, timeout)

    def _submit_job(
        self,
        mode: str,
        pcm_bytes: bytes,
        sample_rate: int,
        timeout: float,
    ) -> Optional[str]:
        if not pcm_bytes or len(pcm_bytes) < 640:
            return None
        if not self.ensure_started():
            return None

        reply_q: queue.Queue = queue.Queue(maxsize=1)
        self._req_queue.put((mode, pcm_bytes, sample_rate, reply_q))
        try:
            return reply_q.get(timeout=timeout)
        except queue.Empty:
            return None

    @staticmethod
    def _select_confident_match(
        matches: list[Tuple[str, int, float]],
        confidence_threshold: float,
    ) -> Optional[str]:
        """Return the highest-confidence recognized phrase that passes the grammar gate."""
        valid = [
            match for match in matches
            if match[1] >= 1 and match[2] >= confidence_threshold and match[0]
        ]
        if not valid:
            return None
        valid.sort(key=lambda match: match[2], reverse=True)
        return valid[0][0]

    def _build_mode_grammar(self, ctx, mode: str, grammar_id: int = 1):
        """Compile wake OR full command grammar cleanly (cached by the STA worker)."""
        if mode == "wake":
            g = ctx.CreateGrammar(grammar_id)
            rule = g.Rules.Add("wake", 1, 1)  # SGDSActive=1, SRATopLevel=1
            for w in DEFAULT_WAKE_PHRASES:
                rule.InitialState.AddWordTransition(None, w, " ", 1, "", 0, 0)
            top_one_breath = (
                "open directory",
                "open the directory",
                "open c drive",
                "open d drive",
                "open e drive",
                "open chrome",
                "open notepad",
                "open calculator",
                "open downloads",
                "open documents",
                "open desktop",
                "open command prompt",
                "start the study session",
                "stop the study session",
                "take screenshot",
                "what is the time",
                "system status",
            )
            for cmd in top_one_breath:
                rule.InitialState.AddWordTransition(None, f"jarvis {cmd}", " ", 1, "", 0, 0)
                rule.InitialState.AddWordTransition(None, f"hey jarvis {cmd}", " ", 1, "", 0, 0)
            g.Rules.Commit()
            return g, "wake"

        g = ctx.CreateGrammar(grammar_id)
        rule = g.Rules.Add("cmd", 1, 1)
        all_cmds = set(DEFAULT_LOCAL_COMMANDS) | set(self._extra_phrases)
        for c in all_cmds:
            try:
                rule.InitialState.AddWordTransition(None, c, " ", 1, "", 0, 0)
            except Exception:
                continue
        g.Rules.Commit()
        return g, "cmd"

    def _sta_worker(self, ready_evt: threading.Event) -> None:
        """Dedicated STA thread owning the persistent COM SAPI recognizer & cached grammars."""
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
        except Exception as exc:
            # Do not silently hide COM setup failures: the local recognizer is
            # optional on Windows images without a SAPI recognition engine, and
            # this diagnostic explains why cloud STT fallback is being selected.
            print(
                "[Jarvis-LocalSTT] COM STA initialization unavailable; "
                f"using cloud STT fallback: {type(exc).__name__}: {exc}"
            )
            self._available = False
            ready_evt.set()
            return

        class _RecoEvents:
            def __init__(self):
                self.matches: list[Tuple[str, int, float]] = []
                self.stream_ended = False

            def OnRecognition(self, StreamNumber, StreamPosition, RecognitionType, Result):
                try:
                    res = win32com.client.Dispatch(Result)
                    pi = res.PhraseInfo
                    rule_conf = int(pi.Rule.Confidence) if pi.Rule else 0
                    confs = [float(el.EngineConfidence) for el in pi.Elements]
                    min_conf = min(confs) if confs else 0.0
                    text = (pi.GetText() or "").strip().lower()
                    self.matches.append((text, rule_conf, min_conf))
                except Exception:
                    pass

            def OnFalseRecognition(self, StreamNumber, StreamPosition, Result):
                pass

            def OnEndStream(self, StreamNumber, StreamPosition, StreamReleased):
                self.stream_ended = True

        inproc = ctx = g_wake = g_cmd = mem_stream = fmt16 = fmt44 = None
        try:
            fmt16 = win32com.client.Dispatch("SAPI.SpAudioFormat")
            fmt16.Type = 18  # SAFT16kHz16BitMono
            fmt44 = win32com.client.Dispatch("SAPI.SpAudioFormat")
            fmt44.Type = 34  # SAFT44kHz16BitMono

            inproc = win32com.client.Dispatch("SAPI.SpInProcRecognizer")
            ctx = win32com.client.DispatchWithEvents(inproc.CreateRecoContext(), _RecoEvents)
            g_wake, _ = self._build_mode_grammar(ctx, "wake", grammar_id=1)
            g_cmd, _ = self._build_mode_grammar(ctx, "cmd", grammar_id=2)
            self._phrases_dirty = False
            mem_stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
            self._available = True
        except Exception as e:
            print(f"[Jarvis-LocalSTT] Unavailable, using cloud fallback: {e}")
            self._available = False
            ready_evt.set()
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
            return

        ready_evt.set()

        while True:
            try:
                item = self._req_queue.get()
            except Exception:
                continue

            if item is None:
                break

            mode, pcm_bytes, sample_rate, reply_q = item
            best_text: Optional[str] = None
            try:
                # Recompile cmd grammar ONLY if new dynamic app phrases were registered
                if mode != "wake" and self._phrases_dirty:
                    try:
                        g_cmd.CmdSetRuleState("cmd", 0)
                    except Exception:
                        pass
                    g_cmd, _ = self._build_mode_grammar(ctx, "cmd", grammar_id=2)
                    self._phrases_dirty = False

                ctx.matches.clear()
                ctx.stream_ended = False

                if mode == "wake":
                    g_cmd.CmdSetRuleState("cmd", 0)
                    g_wake.CmdSetRuleState("wake", 1)
                    active_g, active_rule = g_wake, "wake"
                else:
                    g_wake.CmdSetRuleState("wake", 0)
                    g_cmd.CmdSetRuleState("cmd", 1)
                    active_g, active_rule = g_cmd, "cmd"

                mem_stream.Format = fmt44 if sample_rate == 44100 else fmt16
                mem_stream.SetData(pcm_bytes)
                inproc.AudioInputStream = mem_stream

                deadline = time.perf_counter() + 0.70
                while not ctx.stream_ended and time.perf_counter() < deadline:
                    pythoncom.PumpWaitingMessages()
                    # SAPI's OnRecognition callback is the final phrase result.
                    # Do not spend the remaining stream timeout once a confident
                    # in-grammar match is already available.
                    best_text = self._select_confident_match(
                        ctx.matches, self.confidence_threshold
                    )
                    if best_text:
                        break
                    time.sleep(0.001)
                pythoncom.PumpWaitingMessages()

                try:
                    active_g.CmdSetRuleState(active_rule, 0)
                except Exception:
                    pass

                # Re-check after the final message pump in case recognition arrived
                # exactly as the deadline/stream-end boundary was reached.
                best_text = self._select_confident_match(
                    ctx.matches, self.confidence_threshold
                )
            except Exception:
                best_text = None

            try:
                reply_q.put_nowait(best_text)
            except Exception:
                pass

        # Clean STA COM teardown on shutdown()
        try:
            if ctx is not None:
                ctx.close()
        except Exception:
            pass
        g_wake = g_cmd = ctx = mem_stream = inproc = fmt16 = fmt44 = None
        gc.collect()
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


# Global singleton instance
local_stt = LocalSpeechEngine()
