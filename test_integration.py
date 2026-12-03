"""
Jarvis Universal Action Engine — End-to-End Command Pipeline Test
Tests process_command routing, multi-turn conversation, and legacy command preservation.
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch
from engine.commands import process_command, conversation_manager
from engine.actions import DialogState
from engine.memory import ConversationMemory


class TestCommandsIntegration(unittest.TestCase):
    """End-to-End pipeline testing via process_command."""

    def setUp(self):
        conversation_manager.reset()
        conversation_manager.config.dry_run = True
        self._tmp_dir = tempfile.mkdtemp()
        self._tmp_mem = ConversationMemory(memory_file=os.path.join(self._tmp_dir, "int_mem.json"))
        self._mem_patcher = patch("engine.commands.memory", self._tmp_mem)
        self._mem_patcher.start()

    def tearDown(self):
        self._mem_patcher.stop()
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    @patch("engine.commands.speak")
    def test_whatsapp_ambiguity_and_confirmation_flow(self, mock_speak):
        """
        User: 'Jarvis, open WhatsApp and send Rahul a message saying I'm not available today.'
        JARVIS: 'I found 2 contacts named Rahul: Rahul Patil, Rahul Sharma. Which one do you mean?'
        User: 'Rahul Patil'
        JARVIS: 'Got it, Rahul Patil. The message is: 'I'm not available today.'. Send it?'
        User: 'Yes'
        JARVIS: 'Done. I sent Rahul Patil: I'm not available today.'
        """
        # Turn 1
        keep_going1 = process_command("Jarvis, open WhatsApp and send Rahul a message saying I'm not available today.")
        self.assertTrue(keep_going1)
        self.assertEqual(conversation_manager.state, DialogState.AWAITING_AMBIGUITY)
        mock_speak.assert_called()
        last_speech = mock_speak.call_args[0][0]
        self.assertIn("Rahul Patil", last_speech)
        self.assertIn("Rahul Sharma", last_speech)

        # Turn 2: Disambiguate
        keep_going2 = process_command("Rahul Patil")
        self.assertTrue(keep_going2)
        self.assertEqual(conversation_manager.state, DialogState.AWAITING_CONFIRMATION)
        last_speech2 = mock_speak.call_args[0][0]
        self.assertIn("Rahul Patil", last_speech2)
        self.assertIn("Should I send it?", last_speech2)

        # Turn 3: Confirm
        keep_going3 = process_command("Yes")
        self.assertTrue(keep_going3)
        self.assertEqual(conversation_manager.state, DialogState.IDLE)
        last_speech3 = mock_speak.call_args[0][0]
        self.assertIn("Done", last_speech3)

    @patch("engine.commands.speak")
    def test_incomplete_command_and_cancellation(self, mock_speak):
        """
        User: 'Jarvis, message Rahul.'
        JARVIS: 'What should I tell Rahul?'
        User: 'Cancel'
        JARVIS: 'Action cancelled sir.'
        """
        # Turn 1
        keep_going1 = process_command("Jarvis, message Rahul.")
        self.assertTrue(keep_going1)
        self.assertEqual(conversation_manager.state, DialogState.AWAITING_MESSAGE)
        last_speech = mock_speak.call_args[0][0]
        self.assertIn("What should I tell Rahul?", last_speech)

        # Turn 2: Cancel
        keep_going2 = process_command("Cancel")
        self.assertTrue(keep_going2)
        self.assertEqual(conversation_manager.state, DialogState.IDLE)
        last_speech2 = mock_speak.call_args[0][0]
        self.assertIn("cancelled", last_speech2.lower())

    @patch("engine.commands.speak")
    def test_legacy_commands_preserved(self, mock_speak):
        """Ensure time and joke commands still function normally."""
        keep_going = process_command("what is the time")
        self.assertTrue(keep_going)
        mock_speak.assert_called()
        self.assertIn("time is", mock_speak.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
