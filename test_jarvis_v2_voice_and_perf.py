"""
Jarvis 2.0 Voice Engine & Performance Optimization Test Suite
Covers:
1. Offline wake-word detection (no cloud calls by default, false-trigger gate, pause/resume/stop).
2. Persistent reusable local SAPI recognizer & clean shutdown + concurrency safety.
3. True concurrent Cloud STT race (fast Google wins immediately without blocking on slow Sarvam) & STT fallback.
4. Microphone failure & cache invalidation handling.
5. Unified TTS queue (FIFO ordering, offline fast ack, no overlapping playback) & interruption/cancellation.
6. Contextual multi-turn conversation ("open Chrome" -> "search for ML" -> "open the second result").
7. PerformanceMonitor accuracy (P50/P95/avg, counters, system resources).
"""

import io
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
import speech_recognition as sr


class TestJarvisV2WakeWordAndMic(unittest.TestCase):
    """Wake-word offline operation, false-activation gating, pause/resume, and mic resilience."""

    def test_01_wake_word_offline_only_no_cloud_calls(self):
        from engine.wakeword import WakeWordDetector

        triggered = []
        det = WakeWordDetector(
            on_wake=lambda cmd="": triggered.append(cmd),
            allow_cloud_fallback=False,
            cooldown_seconds=0.05,
        )
        det._is_running = True
        det._is_paused = False

        # Generate a speech-shaped 0.4s signal with changing syllabic energy.
        t = np.linspace(0, 0.4, int(16000 * 0.4), endpoint=False)
        envelope = 0.08 + 0.92 * np.sin(2 * np.pi * 3.0 * t) ** 2
        voiced = (
            np.sin(2 * np.pi * 180.0 * t)
            + 0.55 * np.sin(2 * np.pi * 360.0 * t)
            + 0.25 * np.sin(2 * np.pi * 720.0 * t)
        )
        pcm = (voiced * envelope * 4500).astype(np.int16).tobytes()

        with patch("engine.local_stt.local_stt.recognize_wake_word", return_value="hey jarvis open chrome") as mock_local, \
             patch.object(det._recognizer, "recognize_google") as mock_cloud:
            hit = det.process_pcm_utterance(pcm, sample_rate=16000)

        self.assertTrue(hit)
        mock_local.assert_called_once()
        mock_cloud.assert_not_called()
        self.assertEqual(triggered, ["open chrome"])
        # pause() should have been invoked cleanly on trigger
        self.assertTrue(det._is_paused)

    def test_02_wake_word_rejects_silence_clicks_and_steady_tones(self):
        from engine.wakeword import WakeWordDetector

        det = WakeWordDetector()
        det._is_running = True
        det._is_paused = False

        silent_pcm = b"\x00\x00" * 4800
        too_short_pcm = b"\xff\x0f" * 500
        self.assertFalse(det.process_pcm_utterance(silent_pcm))
        self.assertFalse(det.process_pcm_utterance(too_short_pcm))

        # A 40 ms burst is long enough to be embedded in a 200 ms buffer,
        # but it must not pass the multi-frame speech-activity requirement.
        click_t = np.arange(640) / 16000.0
        click = np.zeros(4800, dtype=np.int16)
        click[800:1440] = (np.sin(2 * np.pi * 440.0 * click_t) * 5000).astype(np.int16)
        self.assertFalse(det.process_pcm_utterance(click.tobytes()))

        # A continuous electrical tone has level and duration, but no changing
        # short-time energy envelope like a spoken wake phrase.
        tone_t = np.arange(9600) / 16000.0
        steady_tone = (np.sin(2 * np.pi * 440.0 * tone_t) * 4000).astype(np.int16)
        self.assertFalse(det.process_pcm_utterance(steady_tone.tobytes()))

    def test_wake_phrase_must_start_utterance_and_supports_punctuation(self):
        from engine.wakeword import WAKE_PHRASES, WakeWordDetector

        triggered = []
        det = WakeWordDetector(on_wake=lambda cmd="": triggered.append(cmd))
        det._is_running = True
        det._is_paused = False

        # A mention in the middle of a sentence must not activate the assistant.
        self.assertFalse(det._dispatch_if_matched("I mentioned Jarvis in conversation"))
        self.assertEqual(triggered, [])

        # Generic "wake up" is intentionally not an activation phrase.
        self.assertNotIn("wake up", WAKE_PHRASES)
        self.assertFalse(det._dispatch_if_matched("wake up"))

        # Punctuation and a command in the same utterance remain supported.
        self.assertTrue(det._dispatch_if_matched("Hey Jarvis, open Chrome!"))
        self.assertEqual(triggered, ["open chrome"])
        self.assertIn("wake up jarvis", WAKE_PHRASES)

    def test_03_pause_from_wake_worker_does_not_wait_for_its_own_stream(self):
        from engine.wakeword import WakeWordDetector

        det = WakeWordDetector()
        det._worker_thread = threading.current_thread()
        det._stream_released_event.clear()

        started = time.perf_counter()
        det.pause()
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        # The current worker can only release its stream after pause() returns.
        self.assertLess(elapsed_ms, 50.0)
        self.assertTrue(det._is_paused)

    def test_04_mic_cache_and_failure_handling(self):
        from engine.mic import SoundDeviceMicrophone, get_microphone

        SoundDeviceMicrophone.invalidate_device_cache()
        dev = SoundDeviceMicrophone._get_best_input_device()
        # Cached lookup should be near-instant (<1ms)
        t0 = time.perf_counter()
        dev2 = SoundDeviceMicrophone._get_best_input_device()
        dt_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(dev, dev2)
        self.assertLess(dt_ms, 5.0)

        # Missing both backends must raise a clear RuntimeError (never hide critically)
        with patch.dict("sys.modules", {"sounddevice": None}), \
             patch("engine.mic.sr.Microphone", side_effect=OSError("PyAudio missing")):
            with self.assertRaises(RuntimeError):
                get_microphone()


class TestJarvisV2STTRaceAndLocalSAPI(unittest.TestCase):
    """Concurrent STT winner selection, failure fallback, and local SAPI reuse & thread safety."""

    def test_05_parallel_stt_fast_google_beats_slow_sarvam(self):
        from engine.speech import _recognize_hybrid
        from engine.perf import perf_monitor

        # Build dummy 0.5s AudioData
        pcm = (np.ones(8000, dtype=np.int16) * 500).tobytes()
        audio = sr.AudioData(pcm, 16000, 2)

        def slow_sarvam(*args, **kwargs):
            time.sleep(2.0)  # Intentionally slow
            return "slow sarvam response"

        def fast_google(self_rec, audio_arg, language="en-IN"):
            if language == "en-IN":
                time.sleep(0.03)
                return "what is the time"
            time.sleep(0.5)
            return "what is the time us"

        fake_sarvam = MagicMock()
        fake_sarvam.is_configured = True
        fake_sarvam.transcribe_wav_bytes.side_effect = slow_sarvam
        before_cloud = perf_monitor.get_metric_stats("cloud_stt_ms")
        before_cloud_count = before_cloud.count if before_cloud else 0

        with patch("engine.local_stt.local_stt.recognize_local_command", return_value=None), \
             patch("engine.sarvam.sarvam_client", fake_sarvam), \
             patch("engine.speech.sr.Recognizer.recognize_google", new=fast_google):
            t0 = time.perf_counter()
            res = _recognize_hybrid(audio)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertEqual(res, "what is the time")
        # Must NOT block 2000ms waiting for Sarvam when Google finished in ~30ms!
        self.assertLess(elapsed_ms, 600.0)
        after_cloud = perf_monitor.get_metric_stats("cloud_stt_ms")
        self.assertIsNotNone(after_cloud)
        self.assertEqual(after_cloud.count, before_cloud_count + 1)

    def test_06_parallel_stt_all_cloud_fail_gracefully(self):
        from engine.speech import _recognize_hybrid
        from engine.perf import perf_monitor

        before_fail = perf_monitor.get_summary()["counters"].get("stt_failures", 0)
        pcm = (np.ones(8000, dtype=np.int16) * 500).tobytes()
        audio = sr.AudioData(pcm, 16000, 2)

        fake_sarvam = MagicMock()
        fake_sarvam.is_configured = True
        fake_sarvam.transcribe_wav_bytes.return_value = None

        with patch("engine.local_stt.local_stt.recognize_local_command", return_value=None), \
             patch("engine.sarvam.sarvam_client", fake_sarvam), \
             patch("engine.speech.sr.Recognizer.recognize_google", side_effect=sr.UnknownValueError()):
            res = _recognize_hybrid(audio)

        self.assertIsNone(res)
        after_fail = perf_monitor.get_summary()["counters"].get("stt_failures", 0)
        self.assertEqual(after_fail, before_fail + 1)

    def test_07_persistent_local_sapi_thread_safety_and_cleanup(self):
        from engine.local_stt import LocalSpeechEngine

        eng = LocalSpeechEngine()
        eng.ensure_started()

        # SAPI COM registration can be slow on a fresh Windows runner. The
        # production API has a short bounded wait so it can fall back to cloud
        # STT; the test waits for the background STA worker before judging it.
        ready_deadline = time.monotonic() + 15.0
        while (
            eng._available is None
            and eng._worker is not None
            and eng._worker.is_alive()
            and time.monotonic() < ready_deadline
        ):
            time.sleep(0.1)

        if not eng._available:
            eng.shutdown()
            self.skipTest(
                "This Windows runner does not provide a ready in-process SAPI "
                "recognition engine; local SAPI is optional and cloud STT is the fallback."
            )

        silent = b"\x00\x00" * 8000
        results = []
        errs = []

        def _worker():
            try:
                results.append(eng.recognize_wake_word(silent))
            except Exception as e:
                errs.append(e)

        threads = [threading.Thread(target=_worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3.0)

        self.assertEqual(errs, [])
        self.assertEqual(len(results), 4)
        eng.shutdown()
        self.assertFalse(eng._started)


class TestJarvisV2TTSQueueAndInterruption(unittest.TestCase):
    """Unified TTS FIFO queue, zero overlap, offline ack, and interruption."""

    def test_08_tts_queue_fifo_and_interruption(self):
        from engine.neural_tts import NeuralTTS

        tmp_cache = tempfile.mkdtemp()
        tts = NeuralTTS(cache_dir=tmp_cache)
        try:
            tts._edge_available = False  # Deterministic offline SAPI mock test
            spoken_order = []

            def fake_sapi(text, item_epoch, on_started=None):
                spoken_order.append(text)
                if on_started:
                    on_started()
                # Simulate slow utterance to test interrupt() cancellation of subsequent queued items
                for _ in range(25):
                    if item_epoch != tts._epoch or tts._interrupt_event.is_set():
                        return False
                    time.sleep(0.01)
                return True

            with patch.object(tts, "_fallback_sapi_speak", side_effect=fake_sapi):
                tts.speak_async("First long sentence", prefer_offline=True)
                tts.speak_async("Second sentence that should be purged", prefer_offline=True)
                time.sleep(0.04)  # Let first item enter playback
                tts.interrupt()
                time.sleep(0.08)

            self.assertEqual(spoken_order, ["First long sentence"])
            self.assertEqual(tts.queue_size, 0)
            self.assertFalse(tts.is_speaking)
        finally:
            tts.shutdown()
            shutil.rmtree(tmp_cache, ignore_errors=True)


class TestJarvisV2RoutingContextAndPerf(unittest.TestCase):
    """Priority command routing, multi-turn browser context, and PerformanceMonitor stats."""

    def setUp(self):
        from engine.commands import conversation_manager
        conversation_manager.reset()
        conversation_manager.last_browser = None
        conversation_manager.last_search_query = None
        conversation_manager.config.dry_run = True

    @patch("engine.commands.speak")
    def test_09_contextual_chrome_search_and_second_result(self, mock_speak):
        from engine.commands import process_command, conversation_manager
        from engine.browser import get_browser_agent
        from engine.browser.dom import DOMParser

        html = """
        <html><head><title>Google - machine learning courses</title></head><body>
            <a href="https://coursera.org/ml">First Course</a>
            <a href="https://fast.ai/ml">Second Course Result</a>
            <a href="https://stanford.edu/cs229">Third Course</a>
        </body></html>
        """
        agent = get_browser_agent()
        agent.tools.headless = True
        agent.tools.current_url = "https://www.google.com/search?q=machine+learning+courses"
        agent.tools.current_observation = DOMParser.parse_html(html, url=agent.tools.current_url)

        with patch("engine.commands.local_app_index.resolve_app", return_value=("chrome", "chrome.exe")), \
             patch("engine.commands.local_app_index.launch_target", return_value=True), \
             patch("engine.actions.registry.SearchWebTool.execute") as mock_search, \
             patch.object(agent.tools, "navigate", return_value=True) as mock_nav:
            mock_search.return_value = MagicMock(
                success=True,
                output="Searched web for: 'machine learning courses' on Chrome",
                verified=True,
                error=None,
            )

            # Turn 1: Open Chrome
            self.assertTrue(process_command("Hey Jarvis, open Chrome."))
            self.assertEqual(conversation_manager.last_browser, "chrome")

            # Turn 2: Contextual search without repeating Chrome
            self.assertTrue(process_command("Search for machine learning courses."))
            mock_search.assert_called()

            # Turn 3: Open the second result
            self.assertTrue(process_command("Open the second result."))
            mock_nav.assert_called_with("https://fast.ai/ml")

    def test_10_performance_monitor_p50_p95_avg(self):
        from engine.perf import PerformanceMonitor

        pm = PerformanceMonitor()
        for v in (10.0, 20.0, 30.0, 40.0, 100.0):
            pm.record("stt_ms", v)
        pm.increment("wake_detections", 2)

        snap = pm.get_summary()
        stt = snap["metrics"]["stt_ms"]
        self.assertEqual(stt["count"], 5)
        self.assertAlmostEqual(stt["avg_ms"], 40.0, places=1)
        self.assertAlmostEqual(stt["p50_ms"], 30.0, places=1)
        self.assertGreaterEqual(stt["p95_ms"], 80.0)
        self.assertEqual(snap["counters"]["wake_detections"], 2)
        self.assertIn("JARVIS 2.0 PERFORMANCE TELEMETRY", pm.format_report())


    def test_11_action_pipeline_latency_metrics(self):
        from types import SimpleNamespace
        from engine.actions.conversation import ConversationManager, ConversationResponse
        from engine.actions.types import ActionPlan, ActionStep, ActionResult, RiskLevel
        from engine.perf import perf_monitor

        def count(metric):
            stats = perf_monitor.get_metric_stats(metric)
            return stats.count if stats else 0

        manager = ConversationManager()
        manager.planner.plan = MagicMock(
            return_value=ActionPlan(intent="unknown", raw_command="unmatched test command")
        )
        planning_before = count("planning_ms")
        with patch("engine.actions.conversation.ActionLogger.log_plan"), patch("engine.activity.activity_tracker.emit"):
            manager._handle_new_command("unmatched test command")
        self.assertEqual(count("planning_ms"), planning_before + 1)

        fake_tool = MagicMock()
        fake_tool.risk_level = RiskLevel.LOW
        fake_tool.execute.return_value = ActionResult(success=True, output="Opened Chrome", verified=True)
        manager.registry = SimpleNamespace(get=lambda _name: fake_tool)
        plan = ActionPlan(
            intent="open_application",
            steps=[ActionStep(
                tool_name="open_application",
                parameters={"application": "Chrome"},
                description="Open Chrome",
            )],
        )
        action_before = count("action_execution_ms")
        tool_before = count("tool_execution_ms")
        launch_before = count("app_launch_ms")
        with patch("engine.actions.conversation.ActionLogger.log_step"), patch("engine.activity.activity_tracker.emit"), patch("engine.activity.activity_tracker.step_done"):
            manager._execute_safe_steps(plan)
        self.assertEqual(count("action_execution_ms"), action_before + 1)
        self.assertEqual(count("tool_execution_ms"), tool_before + 1)
        self.assertEqual(count("app_launch_ms"), launch_before + 1)

        routing_before = count("routing_ms")
        response = ConversationResponse(
            spoken_text="Done sir.",
            status_text="Completed",
        )
        with patch.object(manager, "_process_turn_impl", return_value=response):
            manager.process_turn("open chrome")
        self.assertEqual(count("routing_ms"), routing_before + 1)

    def test_12_ai_provider_latency_metric(self):
        from engine.brain import get_ai_response
        from engine.perf import perf_monitor

        before = perf_monitor.get_metric_stats("ai_provider_ms")
        before_count = before.count if before else 0
        legacy_before = perf_monitor.get_metric_stats("ai_response_ms")
        legacy_count = legacy_before.count if legacy_before else 0
        with patch("engine.brain._get_ai_response_impl", return_value=("Ready sir.", "Ready sir.")):
            result = get_ai_response("test prompt", ai_provider="gemini")
        self.assertEqual(result, ("Ready sir.", "Ready sir."))
        after = perf_monitor.get_metric_stats("ai_provider_ms")
        self.assertIsNotNone(after)
        self.assertEqual(after.count, before_count + 1)
        legacy_after = perf_monitor.get_metric_stats("ai_response_ms")
        self.assertEqual(legacy_after.count if legacy_after else 0, legacy_count)


    def test_13_local_stt_confidence_selection(self):
        from engine.local_stt import LocalSpeechEngine

        matches = [
            ("open chrome", 1, 0.91),
            ("open notepad", 1, 0.65),
            ("unknown phrase", 0, 0.99),
            ("open calculator", 1, 0.84),
        ]
        self.assertEqual(
            LocalSpeechEngine._select_confident_match(matches, 0.72),
            "open chrome",
        )
        self.assertIsNone(
            LocalSpeechEngine._select_confident_match(matches[1:3], 0.72)
        )

    def test_14_local_stt_short_circuits_cloud_and_records_stage_latency(self):
        from engine.speech import _recognize_hybrid
        from engine.perf import perf_monitor

        before_local = perf_monitor.get_metric_stats("local_stt_ms")
        before_count = before_local.count if before_local else 0
        before_cloud = perf_monitor.get_metric_stats("cloud_stt_ms")
        before_cloud_count = before_cloud.count if before_cloud else 0
        audio = sr.AudioData((np.ones(8000, dtype=np.int16) * 500).tobytes(), 16000, 2)

        with patch(
            "engine.local_stt.local_stt.recognize_local_command",
            return_value="what is the time",
        ) as local_mock, patch("engine.speech.sr.Recognizer.recognize_google") as cloud_mock:
            result = _recognize_hybrid(audio)

        self.assertEqual(result, "what is the time")
        cloud_mock.assert_not_called()
        local_mock.assert_called_once()
        after_local = perf_monitor.get_metric_stats("local_stt_ms")
        after_cloud = perf_monitor.get_metric_stats("cloud_stt_ms")
        self.assertEqual(after_local.count, before_count + 1)
        self.assertEqual(after_cloud.count if after_cloud else 0, before_cloud_count)


    def test_15_ai_fallback_queues_acknowledgements_and_records_turn_latency(self):
        from engine.commands import process_command
        from engine.perf import perf_monitor

        before = perf_monitor.get_metric_stats("ai_turn_ms")
        before_count = before.count if before else 0
        with patch("engine.commands.get_ai_response", return_value=("Summary sir.", "Full response.")), \
             patch("engine.commands.speak") as mock_speak, \
             patch("engine.commands.activity_tracker.emit"), \
             patch("engine.commands.activity_tracker.finish_task"), \
             patch("engine.commands.memory.add_turn"), \
             patch("builtins.print"):
            self.assertTrue(process_command("Explain quantum computing"))

        self.assertEqual([call.args[0] for call in mock_speak.call_args_list], [
            "Thinking...", "Summary sir."
        ])
        self.assertEqual(mock_speak.call_args_list[0].kwargs, {})
        self.assertEqual(
            mock_speak.call_args_list[1].kwargs, {"prefer_offline": True}
        )
        after = perf_monitor.get_metric_stats("ai_turn_ms")
        self.assertIsNotNone(after)
        self.assertEqual(after.count, before_count + 1)

    def test_16_tts_records_queue_wait_and_first_audio_start(self):
        from engine.neural_tts import NeuralTTS
        from engine.perf import perf_monitor

        tmp_cache = tempfile.mkdtemp()
        tts = NeuralTTS(cache_dir=tmp_cache)
        try:
            tts._edge_available = False
            before_queue = perf_monitor.get_metric_stats("tts_queue_wait_ms")
            before_queue_count = before_queue.count if before_queue else 0
            before_first = perf_monitor.get_metric_stats("tts_first_audio_ms")
            before_first_count = before_first.count if before_first else 0

            def fake_sapi(text, item_epoch, on_started=None):
                if on_started:
                    on_started()
                return True

            with patch.object(tts, "_fallback_sapi_speak", side_effect=fake_sapi):
                tts.speak_async("Quick acknowledgement", prefer_offline=True)
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    current = perf_monitor.get_metric_stats("tts_first_audio_ms")
                    current_count = current.count if current else 0
                    if current_count >= before_first_count + 1 and tts.queue_size == 0 and not tts.is_speaking:
                        break
                    time.sleep(0.01)

            after_queue = perf_monitor.get_metric_stats("tts_queue_wait_ms")
            after_first = perf_monitor.get_metric_stats("tts_first_audio_ms")
            self.assertIsNotNone(after_queue)
            self.assertIsNotNone(after_first)
            self.assertEqual(after_queue.count, before_queue_count + 1)
            self.assertEqual(after_first.count, before_first_count + 1)
        finally:
            tts.shutdown()
            shutil.rmtree(tmp_cache, ignore_errors=True)

    def test_17_streaming_vad_records_onset_and_utterance_latency(self):
        from engine.speech import _listen_streaming_vad
        from engine.perf import perf_monitor

        class FakeRawInputStream:
            def __init__(self, **kwargs):
                silence = np.zeros(480, dtype=np.int16).tobytes()
                tone = (
                    np.sin(2 * np.pi * 220 * np.arange(480) / 16000.0) * 4000
                ).astype(np.int16).tobytes()
                self.frames = [silence] * 4 + [tone] * 6 + [silence] * 25

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self, _frame_samples):
                if self.frames:
                    return self.frames.pop(0), False
                return np.zeros(480, dtype=np.int16).tobytes(), False

        before_onset = perf_monitor.get_metric_stats("voice_onset_wait_ms")
        before_onset_count = before_onset.count if before_onset else 0
        before_utterance = perf_monitor.get_metric_stats("speech_utterance_ms")
        before_utterance_count = before_utterance.count if before_utterance else 0

        with patch("sounddevice.RawInputStream", FakeRawInputStream), \
             patch("engine.speech._get_working_mic", return_value=None), \
             patch("engine.mic.SoundDeviceMicrophone._get_best_input_device", return_value=None):
            audio = _listen_streaming_vad(timeout=1, phrase_time_limit=5)

        self.assertIsNotNone(audio)
        after_onset = perf_monitor.get_metric_stats("voice_onset_wait_ms")
        after_utterance = perf_monitor.get_metric_stats("speech_utterance_ms")
        self.assertIsNotNone(after_onset)
        self.assertIsNotNone(after_utterance)
        self.assertEqual(after_onset.count, before_onset_count + 1)
        self.assertEqual(after_utterance.count, before_utterance_count + 1)

    def test_18_listen_does_not_run_second_timeout_after_vad_silence(self):
        from engine.speech import listen
        from engine.perf import perf_monitor

        before = perf_monitor.get_metric_stats("voice_capture_ms")
        before_count = before.count if before else 0

        with patch("engine.speech._listen_streaming_vad", return_value=False), \
             patch("engine.speech._get_working_mic") as mic_fallback:
            self.assertIsNone(listen(timeout=0.01, phrase_time_limit=1))

        mic_fallback.assert_not_called()
        after = perf_monitor.get_metric_stats("voice_capture_ms")
        self.assertIsNotNone(after)
        self.assertEqual(after.count, before_count + 1)


    def test_19_ai_api_metrics_separate_provider_calls_and_model_fallbacks(self):
        from types import SimpleNamespace
        from engine.brain import get_ai_response
        from engine.perf import perf_monitor

        responses = [
            RuntimeError("primary model temporarily unavailable"),
            SimpleNamespace(text="Summary: Ready sir.\nFull: Provider fallback completed."),
        ]
        requested_models = []

        def fake_generate_content(**kwargs):
            requested_models.append(kwargs["model"])
            result = responses.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        fake_client = SimpleNamespace(
            models=SimpleNamespace(generate_content=fake_generate_content)
        )
        before_api = perf_monitor.get_metric_stats("ai_gemini_api_ms")
        before_api_count = before_api.count if before_api else 0
        before_fallback = perf_monitor.get_metric_stats("ai_model_fallback_ms")
        before_fallback_count = before_fallback.count if before_fallback else 0
        before_context = perf_monitor.get_metric_stats("ai_context_build_ms")
        before_context_count = before_context.count if before_context else 0

        fake_clients = {
            "gemini": {
                "client": fake_client,
                "model": "primary-model",
                "fallback_model": "fallback-model",
            }
        }
        with patch("engine.brain.clients", fake_clients):
            result = get_ai_response(
                "test provider timing",
                ai_provider="gemini",
                include_history=False,
                save_to_history=False,
            )

        self.assertEqual(result[0], "Ready sir.")
        self.assertEqual(requested_models, ["primary-model", "fallback-model"])
        after_api = perf_monitor.get_metric_stats("ai_gemini_api_ms")
        after_fallback = perf_monitor.get_metric_stats("ai_model_fallback_ms")
        after_context = perf_monitor.get_metric_stats("ai_context_build_ms")
        self.assertEqual(after_api.count, before_api_count + 2)
        self.assertEqual(after_fallback.count, before_fallback_count + 1)
        self.assertEqual(after_context.count, before_context_count + 1)

    def test_20_default_browser_preference_is_persisted_and_loaded_at_startup(self):
        from engine.commands import (
            _parse_default_browser_command,
            conversation_manager,
            process_command,
        )
        from engine.memory import memory
        from engine.actions.conversation import ConversationManager

        self.assertEqual(
            _parse_default_browser_command("use default browser as brave"),
            ("set", "brave"),
        )
        self.assertEqual(
            _parse_default_browser_command("make Brave my default browser"),
            ("set", "brave"),
        )
        self.assertEqual(
            _parse_default_browser_command("what is my default browser"),
            ("query", None),
        )

        with patch("engine.commands.memory.remember_fact", return_value=True) as save_fact, \
             patch("engine.commands._fast_speak"), \
             patch("engine.commands._record_turn"):
            self.assertTrue(process_command("use default browser as brave"))
        save_fact.assert_called_once_with("default_browser", "brave")
        self.assertEqual(conversation_manager.default_browser, "brave")
        self.assertEqual(conversation_manager.last_browser, "brave")

        original_facts = memory.facts
        try:
            memory.facts = {"default_browser": "brave"}
            restored = ConversationManager()
            self.assertEqual(restored.default_browser, "brave")
            self.assertEqual(restored.last_browser, "brave")
            plan = restored.planner.plan(
                "search for recursion",
                context={"last_browser": restored.last_browser},
            )
            self.assertEqual(plan.platform, "brave")
            self.assertEqual(plan.steps[0].parameters["application"], "Brave Browser")
        finally:
            memory.facts = original_facts

    def test_21_folder_alias_normalization_targets_downloads_and_documents(self):
        from engine.commands import process_command
        from engine.local_router import USER_FOLDERS

        with patch("engine.commands.open_directory_fast", return_value=(True, "Opening Downloads, sir.")) as open_dir, \
             patch("engine.commands._fast_speak"), \
             patch("engine.commands.memory.add_turn"):
            self.assertTrue(process_command("open downloaders in file explorers"))
        open_dir.assert_called_once_with(USER_FOLDERS["downloads"])

        with patch("engine.commands.open_directory_fast", return_value=(True, "Opening Documents, sir.")) as open_dir, \
             patch("engine.commands._fast_speak"), \
             patch("engine.commands.memory.add_turn"):
            self.assertTrue(process_command("open document section"))
        open_dir.assert_called_once_with(USER_FOLDERS["documents"])


    def test_22_switch_ai_provider_changes_default_provider_used_by_requests(self):
        from types import SimpleNamespace
        from engine.brain import get_ai_response, switch_ai_provider
        from engine.perf import perf_monitor

        requested = []

        def fake_create(**kwargs):
            requested.append(kwargs)
            return SimpleNamespace(
                content=[
                    SimpleNamespace(
                        text="Summary: Claude is active sir.\nFull: The selected provider is Claude."
                    )
                ]
            )

        fake_clients = {
            "claude": {
                "client": SimpleNamespace(
                    messages=SimpleNamespace(create=fake_create)
                ),
                "model": "test-claude-model",
            }
        }
        before = perf_monitor.get_metric_stats("ai_claude_api_ms")
        before_count = before.count if before else 0

        with patch("engine.brain.clients", fake_clients), \
             patch("engine.brain.DEFAULT_AI", "gemini"):
            self.assertTrue(switch_ai_provider("claude"))
            result = get_ai_response(
                "confirm active AI provider",
                include_history=False,
                save_to_history=False,
            )

        self.assertEqual(result[0], "Claude is active sir.")
        self.assertEqual(len(requested), 1)
        self.assertEqual(requested[0]["model"], "test-claude-model")
        after = perf_monitor.get_metric_stats("ai_claude_api_ms")
        self.assertIsNotNone(after)
        self.assertEqual(after.count, before_count + 1)


    def test_23_confirmation_requires_a_standalone_yes(self):
        from engine.actions.conversation import ConversationManager, DialogState
        from engine.actions.types import ActionPlan

        manager = ConversationManager()
        manager.state = DialogState.AWAITING_CONFIRMATION
        manager.pending_plan = ActionPlan(
            intent="send_message",
            platform="whatsapp",
            recipient="Rohit Dhangar",
            message="We are eating today.",
            requires_confirmation=True,
        )

        send_tool = MagicMock()
        with patch.object(manager.registry, "get", return_value=send_tool):
            response = manager.process_turn(
                "I don't know how you found that contact, but okay, send it. I want to see what you send."
            )
            send_tool.execute.assert_not_called()
            self.assertEqual(response.state, DialogState.AWAITING_CONFIRMATION)

            response = manager.process_turn("yes.")
            send_tool.execute.assert_called_once()
            self.assertEqual(response.state, DialogState.IDLE)

    def test_24_complete_message_command_during_followup_is_reparsed(self):
        from engine.actions.conversation import ConversationManager, DialogState, ConversationResponse
        from engine.actions.types import ActionPlan

        manager = ConversationManager()
        manager.state = DialogState.AWAITING_MESSAGE
        manager.pending_plan = ActionPlan(
            intent="send_message",
            platform="whatsapp",
            recipient="Wrong Previous Recipient",
            requires_confirmation=True,
        )
        expected_response = ConversationResponse(
            spoken_text="Ready for confirmation.",
            status_text="Awaiting Confirmation",
            state=DialogState.AWAITING_CONFIRMATION,
        )
        with patch.object(
            manager,
            "_check_contact_and_proceed",
            return_value=expected_response,
        ) as check:
            response = manager.process_turn(
                "send message to Rohit Dhangar that we are eating today."
            )

        self.assertIs(response, expected_response)
        check.assert_called_once()
        new_plan = check.call_args.args[0]
        self.assertEqual(new_plan.recipient, "Rohit Dhangar")
        self.assertEqual(new_plan.message, "we are eating today")

    def test_25_ambiguous_compound_recipient_is_not_saved_as_contact(self):
        from engine.actions.conversation import ConversationManager, DialogState
        from engine.actions.types import ActionPlan

        manager = ConversationManager()
        manager.state = DialogState.AWAITING_RECIPIENT
        original_plan = ActionPlan(
            intent="send_message",
            platform="whatsapp",
            requires_confirmation=True,
        )
        manager.pending_plan = original_plan

        response = manager.process_turn(
            "send message to Rohit Dhangar when we are eating today."
        )

        self.assertEqual(response.state, DialogState.AWAITING_RECIPIENT)
        self.assertIs(manager.pending_plan, original_plan)
        self.assertIsNone(original_plan.recipient)
        self.assertIn("couldn't separate", response.spoken_text.lower())

    def test_26_provider_switch_command_is_routed_before_ai_fallback(self):
        from engine.commands import process_command

        with patch("engine.commands.switch_ai_provider", return_value=True) as switch, \
             patch("engine.commands._fast_speak"), \
             patch("engine.commands._record_turn"), \
             patch("engine.commands.get_ai_response") as ai:
            self.assertTrue(process_command("switch ai to claude."))
        switch.assert_called_once_with("claude")
        ai.assert_not_called()

    def test_27_open_my_default_browser_uses_saved_browser(self):
        from engine.commands import process_command

        with patch.dict("engine.commands.memory.facts", {"default_browser": "brave"}), \
             patch("engine.commands.local_app_index.resolve_app", return_value=("brave", "brave.exe")) as resolve, \
             patch("engine.commands.local_app_index.launch_target", return_value=True) as launch, \
             patch("engine.commands._fast_speak"), \
             patch("engine.commands._record_turn"):
            self.assertTrue(process_command("open my default browser."))
        resolve.assert_called_once_with("brave")
        launch.assert_called_once_with("brave.exe")

    def test_28_brave_browser_name_resolves_through_windows_discovery(self):
        from engine.automation.discovery import ApplicationDiscovery

        self.assertEqual(ApplicationDiscovery.normalize_app_name("Brave Browser"), "brave")
        self.assertEqual(ApplicationDiscovery.get_expected_processes("brave"), ["brave.exe"])

    def test_29_whatsapp_delete_request_never_becomes_a_new_message(self):
        from engine.commands import process_command

        with patch("engine.commands._fast_speak"), \
             patch("engine.commands._record_turn"), \
             patch("engine.commands.get_ai_response") as ai, \
             patch("engine.brain.send_whatsapp_message_tool") as whatsapp_tool:
            self.assertTrue(process_command("okay, delete that previous message."))
        ai.assert_not_called()
        whatsapp_tool.assert_not_called()

    def test_30_bare_whatsapp_command_only_opens_the_app(self):
        from engine.commands import process_command

        with patch("engine.commands.local_app_index.resolve_app", return_value=("WhatsApp", "whatsapp:")) as resolve, \
             patch("engine.commands.local_app_index.launch_target", return_value=True) as launch, \
             patch("engine.commands._fast_speak"), \
             patch("engine.commands._record_turn"), \
             patch("engine.commands.get_ai_response") as ai:
            self.assertTrue(process_command("whatsapp."))
        resolve.assert_called_once_with("whatsapp")
        launch.assert_called_once_with("whatsapp:")
        ai.assert_not_called()


if __name__ == "__main__":
    unittest.main()
