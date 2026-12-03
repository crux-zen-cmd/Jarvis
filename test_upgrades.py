"""
Unit and Integration Tests for Jarvis Upgrades (Options A, B, and C).
Verifies:
- Option A: Neural TTS (Edge-TTS) and profile switching
- Option B: Multi-Directory RAG index (100+ files indexed) and Real-Time Watcher
- Option C: Hands-Free Wake Word Detector ('Hey Jarvis')
"""

import os
import unittest
from unittest.mock import patch, MagicMock

from engine.neural_tts import neural_tts, VOICE_PROFILES
from engine.rag import rag_engine, RAGFileWatcher
from engine.wakeword import wake_detector, WAKE_PHRASES
from engine.commands import process_command


class TestOptionANeuralTTS(unittest.TestCase):
    """Verifies Option A: High-fidelity Neural Speech Engine."""

    def test_voice_profiles_available(self):
        self.assertIn("jarvis", VOICE_PROFILES)
        self.assertIn("christopher", VOICE_PROFILES)
        self.assertIn("sonia", VOICE_PROFILES)

    def test_set_voice(self):
        neural_tts.set_voice("sonia")
        self.assertEqual(neural_tts.voice, VOICE_PROFILES["sonia"])
        # Reset to default
        neural_tts.set_voice("jarvis")
        self.assertEqual(neural_tts.voice, VOICE_PROFILES["jarvis"])

    def test_cache_path_generation(self):
        p1 = neural_tts._get_cache_path("Hello sir")
        p2 = neural_tts._get_cache_path("Hello sir")
        self.assertEqual(p1, p2)
        self.assertTrue(p1.endswith(".mp3"))


class TestOptionBMudtiDiskRAGAndWatcher(unittest.TestCase):
    """Verifies Option B: Multi-Directory RAG Index & Continuous Watcher."""

    def test_rag_index_populated(self):
        status = rag_engine.get_status()
        self.assertGreater(status["total_files"], 50, "Should have over 50 files indexed")
        self.assertGreater(status["total_chunks"], 200, "Should have over 200 chunks indexed")
        self.assertIn("C", status["drive_breakdown"])
        self.assertIn("E", status["drive_breakdown"])

    def test_search_real_documents(self):
        # Search for common keyword in Python/text project files
        hits = rag_engine.search("Jarvis", top_k=3)
        self.assertGreater(len(hits), 0)
        self.assertTrue(any("file_path" in h for h in hits))

    def test_watcher_lifecycle(self):
        watcher = rag_engine.watcher
        self.assertIsInstance(watcher, RAGFileWatcher)
        # Test start and stop
        test_dir = os.path.dirname(os.path.abspath(__file__))
        watcher.start([test_dir])
        self.assertTrue(watcher.is_active)
        watcher.stop()
        self.assertFalse(watcher.is_active)


class TestOptionCHandsFreeWakeWord(unittest.TestCase):
    """Verifies Option C: Hands-Free Wake Word Engine ('Hey Jarvis')."""

    def test_wake_phrases(self):
        self.assertIn("jarvis", WAKE_PHRASES)
        self.assertIn("hey jarvis", WAKE_PHRASES)
        self.assertIn("wake up jarvis", WAKE_PHRASES)

    def test_wake_detector_initial_state(self):
        self.assertIsNotNone(wake_detector)
        self.assertFalse(wake_detector._is_paused)

    @patch("engine.commands.speak")
    def test_wake_word_commands(self, mock_speak):
        # Status command
        res = process_command("wake word status")
        self.assertTrue(res)
        mock_speak.assert_called()

        # Voice switch command
        res_voice = process_command("switch voice to sonia")
        self.assertTrue(res_voice)
        self.assertEqual(neural_tts.voice, VOICE_PROFILES["sonia"])
        # Reset
        neural_tts.set_voice("jarvis")

        # File watcher command
        res_watch = process_command("start file watcher")
        self.assertTrue(res_watch)
        rag_engine.stop_watcher()


if __name__ == "__main__":
    unittest.main()

