"""
Unit tests for Jarvis Continuous Learning & Autonomous Self-Healing Engines
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch
from engine.learning import LearningEngine
from engine.self_healing import SelfHealingEngine, self_healer
from engine.memory import ConversationMemory
from engine.commands import process_command


class TestLearningAndSelfHealing(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.learning = LearningEngine(rules_file=os.path.join(self.tmp_dir, "rules.json"))
        self.tmp_memory = ConversationMemory(memory_file=os.path.join(self.tmp_dir, "mem.json"))
        self.healer = self_healer

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_01_learned_rules_persistence(self):
        """Verify rules can be added and persisted to disk."""
        rule = self.learning.add_rule(
            trigger="test_trigger_alpha",
            lesson="Always test your code before deploying.",
            category="test",
            source="unit_test",
        )
        self.assertIsNotNone(rule)
        self.assertIn("Always test your code", rule["lesson"])

        # Reload from disk
        new_engine = LearningEngine(rules_file=self.learning.rules_file)
        matching = [r for r in new_engine.rules if r.get("trigger") == "test_trigger_alpha"]
        self.assertTrue(len(matching) >= 1)

    def test_02_dialogue_correction_detection(self):
        """Verify heuristic detection of user corrections."""
        res = self.learning.detect_and_learn_from_dialogue(
            current_user_text="No, I said D drive not dish key",
            previous_assistant_text="I did not understand dish key.",
        )
        self.assertIsNotNone(res)
        self.assertEqual(res.get("category"), "phonetic_mapping")

    def test_03_prompt_injection(self):
        """Verify learned rules are formatted for LLM system instruction."""
        self.learning.add_rule(
            trigger="test_prompt_rule",
            lesson="Always double check paths before opening.",
            category="test",
            source="unit_test",
        )
        prompt_block = self.learning.get_learning_system_prompt()
        self.assertIn("LEARNED LESSONS", prompt_block)

    def test_04_self_healer_safety(self):
        """Verify file safety boundaries."""
        # Safe path
        safe_file = os.path.join(self.healer.project_root, "engine", "speech.py")
        self.assertTrue(self.healer.is_safe_path(safe_file))

        # Unsafe path
        unsafe_file = "C:\\Windows\\System32\\cmd.exe"
        self.assertFalse(self.healer.is_safe_path(unsafe_file))

    def test_05_syntax_verification(self):
        """Verify Python AST syntax verification."""
        valid_code = "def hello():\n    return 'world'\n"
        is_valid, msg = self.healer.verify_syntax(valid_code)
        self.assertTrue(is_valid)

        invalid_code = "def broken(\n    return 'bad'"
        is_valid, msg = self.healer.verify_syntax(invalid_code)
        self.assertFalse(is_valid)
        self.assertIn("SyntaxError", msg)

    def test_06_backup_creation(self):
        """Verify timestamped backup creation."""
        test_file = os.path.join(self.healer.project_root, "engine", "mic.py")
        backup = self.healer.backup_file(test_file)
        self.assertIsNotNone(backup)
        self.assertTrue(os.path.exists(backup))

    @patch("engine.commands.speak")
    def test_07_learning_voice_commands(self, mock_speak):
        """Verify learning voice commands work without mutating live user memory/rules."""
        with patch("engine.commands.learning_engine", self.learning), patch("engine.commands.memory", self.tmp_memory):
            # Show rules
            res = process_command("show learned rules")
            self.assertTrue(res)

            # Learn that command
            res = process_command("learn that my favorite editor is VS Code")
            self.assertTrue(res)

            # Self repair diagnostic
            res = process_command("repair yourself")
            self.assertTrue(res)


if __name__ == "__main__":
    unittest.main()

