"""
Jarvis Phase 2: Computer Automation Layer Test Suite
Tests:
- Application discovery (installed vs uninstalled)
- Application launching and verification
- Application closing and process termination verification
- Typing text
- Pressing keyboard keys
- Screen observation (active window, controls, screen dimensions)
- Error handling and bounded retries
- Natural language pipeline commands via process_command
"""

import unittest
from unittest.mock import patch
import psutil

from engine.automation import (
    ApplicationDiscovery,
    ComputerAutomation,
    DEFAULT_AUTOMATION,
    observe_screen,
    ScreenObservation,
    ResilientExecutor,
)
from engine.commands import process_command, conversation_manager
from engine.actions import DialogState


class TestApplicationDiscovery(unittest.TestCase):
    """Test dynamic Windows application discovery."""

    def test_discover_installed_apps(self):
        chrome = ApplicationDiscovery.find_application("Chrome")
        self.assertIsNotNone(chrome, "Chrome should be discovered on this machine")
        self.assertIn("chrome", chrome.launch_target.lower())

        vscode = ApplicationDiscovery.find_application("VS Code")
        self.assertIsNotNone(vscode, "VS Code should be discovered on this machine")
        self.assertIn("code", vscode.launch_target.lower())

        whatsapp = ApplicationDiscovery.find_application("WhatsApp")
        self.assertIsNotNone(whatsapp, "WhatsApp should be discovered on this machine")

        calc = ApplicationDiscovery.find_application("Calculator")
        self.assertIsNotNone(calc, "Calculator should be discovered on this machine")

        explorer = ApplicationDiscovery.find_application("File Explorer")
        self.assertIsNotNone(explorer, "File Explorer should be discovered")

    def test_discover_uninstalled_app(self):
        # Spotify is not installed on this PC
        spotify = ApplicationDiscovery.find_application("Spotify")
        self.assertIsNone(spotify, "Spotify should return None when not installed")

        fake = ApplicationDiscovery.find_application("NonExistentProgram999")
        self.assertIsNone(fake)


class TestComputerAutomationCore(unittest.TestCase):
    """Test execution and verification of Windows operations."""

    def setUp(self):
        self.automation = DEFAULT_AUTOMATION

    def test_open_uninstalled_app_reports_clear_error(self):
        result = self.automation.open_application("Spotify")
        self.assertFalse(result.success)
        self.assertIn("I couldn't find Spotify on this computer", result.error)
        self.assertFalse(result.verified)

    def test_type_text_and_press_key(self):
        type_res = self.automation.type_text("hello", instant=True)
        self.assertTrue(type_res.success)
        self.assertTrue(type_res.verified)

        key_res = self.automation.press_key("enter")
        self.assertTrue(key_res.success)
        self.assertTrue(key_res.verified)

    def test_observe_screen(self):
        obs = observe_screen()
        self.assertIsInstance(obs, ScreenObservation)
        self.assertGreater(obs.screen_width, 0)
        self.assertGreater(obs.screen_height, 0)
        summary = obs.to_summary()
        self.assertIsInstance(summary, str)
        self.assertGreater(len(summary), 0)

    def test_close_non_running_app(self):
        result = self.automation.close_application("NonExistentAppXYZ")
        self.assertFalse(result.success)
        self.assertIn("not currently running", result.error)

    def test_launch_and_close_real_app(self):
        """Test real Windows launch, observe, verify, and close lifecycle on Calculator."""
        # 1. Launch
        open_res = self.automation.open_application("Calculator", timeout=6.0)
        self.assertTrue(open_res.success, f"Open failed: {open_res.error}")
        self.assertTrue(open_res.verified)

        # 2. Observe
        obs = self.automation.observe()
        self.assertIsNotNone(obs)

        # 3. Close
        close_res = self.automation.close_application("Calculator", timeout=4.0)
        self.assertTrue(close_res.success, f"Close failed: {close_res.error}")
        self.assertTrue(close_res.verified)


class TestAutomationVoicePipeline(unittest.TestCase):
    """Test user voice commands through process_command pipeline."""

    def setUp(self):
        conversation_manager.reset()

    @patch("engine.commands.speak")
    def test_command_open_uninstalled_spotify(self, mock_speak):
        keep_going = process_command("Jarvis, open Spotify.")
        self.assertTrue(keep_going)
        mock_speak.assert_called()
        spoken = mock_speak.call_args[0][0]
        self.assertIn("couldn't find Spotify", spoken)

    @patch("engine.commands.speak")
    def test_command_type_hello(self, mock_speak):
        keep_going = process_command("Jarvis, type hello.")
        self.assertTrue(keep_going)
        mock_speak.assert_called()
        spoken = mock_speak.call_args[0][0]
        self.assertIn("hello", spoken)

    @patch("engine.commands.speak")
    def test_command_press_enter(self, mock_speak):
        keep_going = process_command("Jarvis, press Enter.")
        self.assertTrue(keep_going)
        mock_speak.assert_called()
        spoken = mock_speak.call_args[0][0]
        self.assertIn("enter", spoken.lower())

    @patch("engine.commands.speak")
    def test_command_observe_screen(self, mock_speak):
        keep_going = process_command("Jarvis, observe screen.")
        self.assertTrue(keep_going)
        mock_speak.assert_called()


if __name__ == "__main__":
    unittest.main()
