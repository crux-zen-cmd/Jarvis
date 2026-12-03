"""
Comprehensive Test Suite for Jarvis Conversation Memory Engine
Tests multi-session persistence, context generation, fact tracking, and voice command handlers.
"""

import os
import unittest
import tempfile
import shutil
from engine.memory import ConversationMemory


class TestConversationMemory(unittest.TestCase):
    def setUp(self):
        # Create a temporary directory and memory file for testing
        self.test_dir = tempfile.mkdtemp()
        self.test_memory_file = os.path.join(self.test_dir, "test_memory.json")
        self.memory = ConversationMemory(memory_file=self.test_memory_file)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_initialization_and_empty_state(self):
        """Test initial state of clean memory."""
        self.assertEqual(len(self.memory.sessions), 1)
        self.assertEqual(len(self.memory.current_session["turns"]), 0)
        self.assertEqual(len(self.memory.facts), 0)
        self.assertEqual(len(self.memory.notes), 0)
        self.assertTrue(os.path.exists(self.test_memory_file))

    def test_add_turn_and_persistence(self):
        """Test adding turns and disk persistence."""
        turn = self.memory.add_turn(
            user_message="Hello Jarvis, I am Bruce.",
            assistant_full="Hello Bruce! How can I assist you today?",
            summary="Hello Bruce, ready to assist.",
            provider="gemini",
        )
        self.assertEqual(turn["user"], "Hello Jarvis, I am Bruce.")
        self.assertEqual(turn["summary"], "Hello Bruce, ready to assist.")
        self.assertEqual(len(self.memory.get_recent_turns()), 1)

        # Reload from disk into a fresh instance
        reloaded = ConversationMemory(memory_file=self.test_memory_file)
        # Note: Reload starts a new session, so total sessions becomes 2, but recent turns preserves turn 1
        recent = reloaded.get_recent_turns(limit=5, include_previous_sessions=True)
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["user"], "Hello Jarvis, I am Bruce.")

    def test_multi_session_continuity(self):
        """Test that past session turns are accessible in new sessions (restart simulation)."""
        # Session 1: User mentions something
        self.memory.add_turn(
            user_message="I am building a flight simulator in Python.",
            assistant_full="That sounds like a great engineering project.",
            summary="A flight simulator in Python sounds great.",
        )
        self.memory.add_turn(
            user_message="The framework I chose is Pygame.",
            assistant_full="Pygame is a suitable library for 2D simulators.",
            summary="Pygame is suitable for 2D.",
        )

        # Simulate Jarvis rebooting by creating a new instance on the same file
        jarvis_rebooted = ConversationMemory(memory_file=self.test_memory_file)
        self.assertEqual(len(jarvis_rebooted.sessions), 2)
        # Current session starts empty
        self.assertEqual(len(jarvis_rebooted.current_session["turns"]), 0)

        # But recent turns cross session boundary
        turns = jarvis_rebooted.get_recent_turns(limit=5, include_previous_sessions=True)
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0]["user"], "I am building a flight simulator in Python.")
        self.assertEqual(turns[1]["user"], "The framework I chose is Pygame.")

        # Previous session lookup
        prev = jarvis_rebooted.get_previous_session()
        self.assertIsNotNone(prev)
        self.assertEqual(len(prev["turns"]), 2)

        # Previous session summary text
        summary_text = jarvis_rebooted.get_previous_session_summary()
        self.assertIn("flight simulator in Python", summary_text)

    def test_fact_extraction_and_notes(self):
        """Test explicit and heuristic fact storage."""
        # Auto-extraction
        self.memory.add_turn(
            user_message="My name is Sarah.",
            assistant_full="Nice to meet you Sarah.",
        )
        self.assertEqual(self.memory.facts.get("user_name"), "Sarah")

        # Explicit facts and notes
        self.memory.remember_fact("editor", "VS Code")
        self.memory.remember_note("User prefers dark cyan UI theme")

        prompt = self.memory.get_facts_prompt()
        self.assertIn("Sarah", prompt)
        self.assertIn("VS Code", prompt)
        self.assertIn("dark cyan UI theme", prompt)

        # Forget fact
        self.assertTrue(self.memory.forget_fact("editor"))
        self.assertNotIn("VS Code", self.memory.get_facts_prompt())

    def test_llm_payload_generation(self):
        """Test formatting for Gemini, OpenAI, and Claude."""
        self.memory.add_turn(
            user_message="What is the speed of light?",
            assistant_full="Summary: 300,000 km/s.\nFull: Light travels at approximately 299,792 km/s.",
            summary="300,000 km/s.",
        )

        # Gemini contents
        gemini_contents = self.memory.get_gemini_contents("Can you convert that to miles per second?")
        self.assertEqual(len(gemini_contents), 3)
        self.assertEqual(gemini_contents[0]["role"], "user")
        self.assertEqual(gemini_contents[0]["parts"][0]["text"], "What is the speed of light?")
        self.assertEqual(gemini_contents[1]["role"], "model")
        self.assertEqual(gemini_contents[2]["role"], "user")
        self.assertEqual(gemini_contents[2]["parts"][0]["text"], "Can you convert that to miles per second?")

        # OpenAI messages
        openai_msgs = self.memory.get_openai_messages("Convert to miles", "System instruction")
        self.assertEqual(len(openai_msgs), 4)  # system + user + assistant + user
        self.assertEqual(openai_msgs[0]["role"], "system")
        self.assertEqual(openai_msgs[1]["role"], "user")
        self.assertEqual(openai_msgs[2]["role"], "assistant")
        self.assertEqual(openai_msgs[3]["role"], "user")

        # Claude messages
        claude_msgs = self.memory.get_claude_messages("Convert to miles")
        self.assertEqual(len(claude_msgs), 3)  # user + assistant + user
        self.assertEqual(claude_msgs[0]["role"], "user")
        self.assertEqual(claude_msgs[1]["role"], "assistant")
        self.assertEqual(claude_msgs[2]["role"], "user")

    def test_clear_history(self):
        """Test clearing conversation while preserving facts."""
        self.memory.remember_fact("city", "Tokyo")
        self.memory.add_turn("Hello", "Hi")

        self.memory.clear_history(keep_facts=True)
        self.assertEqual(len(self.memory.get_recent_turns()), 0)
        self.assertEqual(self.memory.facts.get("city"), "Tokyo")

        self.memory.clear_all()
        self.assertEqual(len(self.memory.facts), 0)


from unittest.mock import patch


class TestMemoryCommands(unittest.TestCase):
    """Test process_command memory triggers using an isolated temp memory store."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.tmp_memory = ConversationMemory(memory_file=os.path.join(self.test_dir, "cmd_memory.json"))

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    @patch("engine.commands.speak")
    def test_commands_memory_routing(self, mock_speak):
        from engine.commands import process_command

        with patch("engine.commands.memory", self.tmp_memory):
            # Test "remember that"
            res = process_command("remember that I have an exam on Friday")
            self.assertTrue(res)
            mock_speak.assert_called()
            self.assertTrue(any("exam on friday" in n.lower() for n in self.tmp_memory.notes))

            # Test "forget our conversation"
            self.tmp_memory.add_turn("Test query", "Test response")
            self.assertTrue(len(self.tmp_memory.get_recent_turns()) > 0)
            res_forget = process_command("forget our previous conversation")
            self.assertTrue(res_forget)
            mock_speak.assert_called()
            self.assertEqual(len(self.tmp_memory.get_recent_turns()), 0)

    def test_llm_history_filters_briefing_and_duplicates_and_tracks_context(self):
        self.tmp_memory.add_turn("[Laptop Opened / System Boot]", "Good morning!", provider="briefing")
        self.tmp_memory.add_turn("Hello", "Hi sir", provider="gemini")
        self.tmp_memory.add_turn("Hello", "Hi sir", provider="gemini")
        contents = self.tmp_memory.get_gemini_contents("How are you?")
        self.assertEqual(len(contents), 3)  # deduplicated 'Hello' + model + current prompt

        self.tmp_memory.set_context(folders=[self.test_dir])
        self.assertEqual(self.tmp_memory.resolve_last_path(prefer_folder=True), self.test_dir)


if __name__ == "__main__":
    unittest.main()
