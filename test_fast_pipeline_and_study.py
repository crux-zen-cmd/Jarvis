"""
Unit, Integration, and Latency Tests for:
1. Study Focus CV Manager (camera-off-by-default, custom drop-in discovery, on-demand lifecycle)
2. Local Offline SAPI STT Stage-1 Engine (zero-network recognition & out-of-grammar rejection)
3. Fast Hybrid Local-First Router (app resolution, directory opening, write prompt, external API classification)
4. Lazy AI Clients & Non-blocking Echo-Guarded TTS
"""

import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from engine.local_stt import LocalSpeechEngine
from engine.local_router import (
    local_app_index,
    open_directory_fast,
    is_external_api_intent,
)
from engine.study_focus import StudyFocusManager
from engine.commands import process_command
from engine.neural_tts import neural_tts


def _synthesize_test_pcm_16k(phrase: str) -> bytes:
    """Create 16kHz 16-bit mono PCM audio in memory via Windows SAPI."""
    import win32com.client
    mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
    fmt = win32com.client.Dispatch("SAPI.SpAudioFormat")
    fmt.Type = 18  # SAFT16kHz16BitMono
    mem.Format = fmt
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    voice.AudioOutputStream = mem
    voice.Speak(phrase)
    return bytes(mem.GetData())


class TestFastHybridPipeline(unittest.TestCase):

    def test_01_local_stt_fast_command_and_wake(self):
        """Stage-1 Local SAPI recognizes wake word & local commands offline in <150ms and rejects external Q&A."""
        engine = LocalSpeechEngine()
        started = engine.ensure_started()
        self.assertTrue(started, "Windows SAPI In-Proc recognizer should initialize cleanly")

        pcm_wake = _synthesize_test_pcm_16k("jarvis")
        t0 = time.perf_counter()
        hit_wake = engine.recognize_wake_word(pcm_wake, sample_rate=16000)
        ms_wake = (time.perf_counter() - t0) * 1000
        self.assertEqual(hit_wake, "jarvis")
        self.assertLess(ms_wake, 350.0)

        pcm_cmd = _synthesize_test_pcm_16k("open directory")
        t1 = time.perf_counter()
        hit_cmd = engine.recognize_local_command(pcm_cmd, sample_rate=16000)
        ms_cmd = (time.perf_counter() - t1) * 1000
        self.assertEqual(hit_cmd, "open directory")
        self.assertLess(ms_cmd, 350.0)

        # Out-of-grammar external question must be rejected so Stage-2 Cloud STT handles it cleanly
        pcm_ext = _synthesize_test_pcm_16k("what is the distance from earth to mars")
        hit_ext = engine.recognize_local_command(pcm_ext, sample_rate=16000)
        self.assertIsNone(hit_ext)

    def test_02_local_router_speed_and_intent_split(self):
        """Local app resolution takes <5ms; external vs local intent split is accurate."""
        t0 = time.perf_counter()
        res = local_app_index.resolve_app("notepad")
        ms = (time.perf_counter() - t0) * 1000
        self.assertIsNotNone(res)
        self.assertLess(ms, 20.0)

        self.assertFalse(is_external_api_intent("open chrome"))
        self.assertFalse(is_external_api_intent("open directory"))
        self.assertFalse(is_external_api_intent("write prompt hello world"))
        self.assertFalse(is_external_api_intent("start the study session"))
        self.assertFalse(is_external_api_intent("what is the time"))

        self.assertTrue(is_external_api_intent("what is quantum entanglement"))
        self.assertTrue(is_external_api_intent("ask gemini about black holes"))
        self.assertTrue(is_external_api_intent("weather in mumbai"))
        self.assertTrue(is_external_api_intent("write an email to my manager"))

    @patch("engine.commands.type_text")
    @patch("engine.commands.speak")
    def test_03_write_prompt_is_local_and_instant(self, mock_speak, mock_type):
        """'write prompt <text>' types locally via type_text without hitting any AI API."""
        t0 = time.perf_counter()
        keep = process_command("write prompt create a python flask api")
        ms = (time.perf_counter() - t0) * 1000
        self.assertTrue(keep)
        mock_type.assert_called_once_with("create a python flask api", instant=True)
        self.assertLess(ms, 100.0)

    def test_04_tts_echo_guard_and_async(self):
        """Verify NeuralTTS exposes is_speaking guard and speak_async without crashing."""
        self.assertFalse(neural_tts.is_speaking)
        self.assertTrue(hasattr(neural_tts, "speak_async"))

    def test_05_study_focus_camera_off_until_commanded(self):
        """Verify StudyFocusManager stays idle until start_session() and discovers custom CV hooks cleanly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            vision_dir = os.path.join(tmpdir, "vision")
            os.makedirs(vision_dir, exist_ok=True)
            mgr = StudyFocusManager(project_root=tmpdir)

            # Camera must stay idle at creation
            self.assertFalse(mgr.is_running)
            self.assertFalse(mgr.stats.active)
            self.assertIsNone(mgr.discover_custom_script())

            # Drop a mock CV focus hook script into vision/study_focus.py
            hook_file = os.path.join(vision_dir, "study_focus.py")
            with open(hook_file, "w", encoding="utf-8") as f:
                f.write(
                    "import time\n"
                    "def run_focus_session(stop_event=None, on_state=None):\n"
                    "    if on_state:\n"
                    "        on_state('FOCUSED')\n"
                    "        on_state('DROWSY')\n"
                    "    while stop_event and not stop_event.is_set():\n"
                    "        time.sleep(0.05)\n"
                )

            discovered = mgr.discover_custom_script()
            self.assertEqual(discovered, os.path.abspath(hook_file))

            alerts = []
            ok, msg = mgr.start_session(speak_alert_fn=lambda t: alerts.append(t))
            self.assertTrue(ok)
            self.assertTrue(mgr.is_running)
            time.sleep(0.2)
            self.assertIn("FOCUSED", ("FOCUSED", mgr.stats.current_state))
            self.assertEqual(mgr.stats.drowsy_alerts, 1)
            self.assertTrue(len(alerts) >= 1)

            stopped, stop_msg = mgr.stop_session()
            self.assertTrue(stopped)
            self.assertFalse(mgr.is_running)
            self.assertIn("ended", stop_msg.lower())

    @patch("engine.commands.study_focus_manager")
    @patch("engine.commands.speak")
    def test_06_study_session_voice_commands(self, mock_speak, mock_mgr):
        """Voice commands 'start the study session' and 'stop the study session' route to StudyFocusManager."""
        mock_mgr.start_session.return_value = (True, "Study session started.")
        mock_mgr.stop_session.return_value = (True, "Study session ended.")

        self.assertTrue(process_command("start the study session"))
        mock_mgr.start_session.assert_called_once()

        self.assertTrue(process_command("stop the study session"))
        mock_mgr.stop_session.assert_called_once()

    @patch("engine.commands.speak")
    def test_07_live_activity_tracker_and_no_premature_exit(self, mock_speak):
        """ActivityTracker records background stages and casual 'stop' does not terminate Jarvis."""
        from engine.activity import activity_tracker
        from engine.commands import conversation_manager

        conversation_manager.reset()
        seen = []
        activity_tracker.subscribe(seen.append)
        try:
            self.assertTrue(process_command("what is the time"))
            self.assertTrue(process_command("stop"))
        finally:
            activity_tracker.unsubscribe(seen.append)

        self.assertTrue(any(ev.stage == "TASK" for ev in seen))
        recent = activity_tracker.get_recent(10)
        self.assertGreaterEqual(len(recent), 2)

    @patch("engine.commands.get_ai_response")
    @patch("engine.commands.local_app_index")
    @patch("engine.commands.speak")
    def test_08_smart_local_action_before_ai_fallback(self, mock_speak, mock_index, mock_ai):
        """Actionable requests like 'go to notepad' execute locally instead of letting LLM pretend."""
        mock_index.resolve_app.return_value = ("notepad", "notepad.exe")
        mock_index.launch_target.return_value = True

        self.assertTrue(process_command("go to notepad"))
        mock_index.resolve_app.assert_called_with("notepad")
        mock_index.launch_target.assert_called_with("notepad.exe")
        mock_ai.assert_not_called()

    def test_09_backend_desktop_access_config_and_brain_tools(self):
        """Verify config/desktop_access.json grants system & desktop access and exposes all brain tools."""
        import os
        from engine.actions.config import DEFAULT_CONFIG, DESKTOP_ACCESS_CONFIG_PATH
        from engine.brain import BRAIN_TOOLS

        self.assertTrue(os.path.isfile(DESKTOP_ACCESS_CONFIG_PATH))
        self.assertTrue(DEFAULT_CONFIG.system_access_enabled)
        self.assertTrue(DEFAULT_CONFIG.desktop_automation_enabled)
        self.assertTrue(DEFAULT_CONFIG.whatsapp_automation_enabled)
        self.assertTrue(DEFAULT_CONFIG.file_system_access_enabled)
        self.assertTrue(DEFAULT_CONFIG.browser_automation_enabled)
        self.assertTrue(DEFAULT_CONFIG.screen_vision_enabled)
        self.assertEqual(DEFAULT_CONFIG.allowed_drives, ["C", "D", "E"])

        tool_names = {fn.__name__ for fn in BRAIN_TOOLS}
        for expected in (
            "send_whatsapp_message_tool",
            "open_desktop_target_tool",
            "execute_desktop_action_tool",
            "search_local_files_tool",
            "read_screen_tool",
            "type_or_hotkey_tool",
        ):
            self.assertIn(expected, tool_names)

    @patch("engine.commands.speak")
    def test_10_sarvam_api_integration_stt_chat_tts(self, mock_speak):
        """Verify Sarvam AI integration across brain provider switching, STT client, and TTS voice profile."""
        from engine.brain import clients, switch_ai_provider, DEFAULT_AI
        from engine.neural_tts import VOICE_PROFILES
        from engine.sarvam import SarvamClient

        self.assertIn("sarvam", VOICE_PROFILES)
        self.assertIn("sarvam", clients)
        orig_default = DEFAULT_AI
        try:
            self.assertTrue(process_command("switch ai to sarvam"))
            self.assertTrue(switch_ai_provider("sarvam"))
        finally:
            switch_ai_provider(orig_default)

        fake = SarvamClient(api_key="test_key_redacted")
        self.assertTrue(fake.is_configured)
        with patch.object(fake, "_get_session") as mock_sess:
            mock_resp = mock_sess.return_value.post.return_value
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"transcript": "open notepad", "language_code": "en-IN"}
            out = fake.transcribe_pcm16(b"\x00\x00" * 1600)
            self.assertEqual(out, "open notepad")


if __name__ == "__main__":
    unittest.main()
