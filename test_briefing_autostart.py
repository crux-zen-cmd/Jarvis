"""
Unit tests for Jarvis Startup Briefing and Auto-Start Configuration.
"""

import os
import unittest
from unittest.mock import patch, MagicMock

from engine.briefing import get_screen_summary, generate_startup_briefing
from engine.autostart import enable_autostart, disable_autostart, is_autostart_enabled, get_autostart_info
from engine.commands import process_command


class TestStartupBriefing(unittest.TestCase):
    """Test screen summary and proactive briefing generation."""

    def test_screen_summary_structure(self):
        ctx = get_screen_summary()
        self.assertIsInstance(ctx, dict)
        self.assertIn("active_window", ctx)
        self.assertIn("active_process", ctx)
        self.assertIn("open_apps", ctx)
        self.assertIsInstance(ctx["open_apps"], list)

    def test_generate_startup_briefing(self):
        summary, full = generate_startup_briefing()
        self.assertIsInstance(summary, str)
        self.assertIsInstance(full, str)
        self.assertTrue(len(summary) > 0)
        self.assertTrue(len(full) > 0)


class TestAutoStartManager(unittest.TestCase):
    """Test Windows startup registration and removal."""

    def setUp(self):
        self._initial_state = is_autostart_enabled()

    def tearDown(self):
        if self._initial_state:
            enable_autostart()
        else:
            disable_autostart()

    def test_autostart_lifecycle(self):
        # 1. Enable autostart
        ok, msg = enable_autostart()
        self.assertTrue(ok)
        self.assertTrue(is_autostart_enabled())

        info = get_autostart_info()
        self.assertTrue(info["enabled"])
        self.assertTrue(os.path.exists(info["vbs_path"]))

        # 2. Disable autostart
        ok_dis, msg_dis = disable_autostart()
        self.assertTrue(ok_dis)
        self.assertFalse(is_autostart_enabled())
        self.assertFalse(os.path.exists(info["vbs_path"]))


class TestBriefingAndAutostartCommands(unittest.TestCase):
    """Test voice command triggers for autostart and briefing."""

    def setUp(self):
        self._initial_state = is_autostart_enabled()

    def tearDown(self):
        if self._initial_state:
            enable_autostart()
        else:
            disable_autostart()

    @patch("engine.commands.speak")
    def test_autostart_commands(self, mock_speak):
        # Enable command
        res = process_command("enable autostart")
        self.assertTrue(res)
        self.assertTrue(is_autostart_enabled())
        mock_speak.assert_called()

        # Status command
        res_stat = process_command("is autostart enabled")
        self.assertTrue(res_stat)

        # Disable command
        res_dis = process_command("disable autostart")
        self.assertTrue(res_dis)
        self.assertFalse(is_autostart_enabled())


    @patch("engine.commands.speak")
    @patch("engine.commands.deliver_startup_briefing")
    def test_briefing_command(self, mock_briefing, mock_speak):
        res = process_command("give me a briefing")
        self.assertTrue(res)
        mock_briefing.assert_called_once()

    @patch("engine.commands.speak")
    @patch("engine.commands.explain_screen")
    def test_see_screen_command(self, mock_explain, mock_speak):
        mock_explain.return_value = ("Summary: test screen", "Full: test details")
        res = process_command("see my screen")
        self.assertTrue(res)
        mock_explain.assert_called_once()


if __name__ == "__main__":
    unittest.main()
