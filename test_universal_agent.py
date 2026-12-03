"""
Jarvis Universal Agent Test Suite
Validates the universal pipeline, all 15 supported platforms, universal commands, and safety guardrails.
"""

import unittest
from unittest.mock import patch, MagicMock

from engine.universal_agent import UniversalJarvisAgent, get_universal_agent
from engine.actions.planner import ActionPlanner
from engine.actions.types import RiskLevel
from engine.actions.conversation import ConversationManager, DialogState
from engine.platforms import (
    get_adapter,
    WhatsAppAdapter, MockWhatsAppAdapter, set_whatsapp_adapter,
    GmailAdapter, MockGmailAdapter, set_gmail_adapter,
    OutlookAdapter, MockOutlookAdapter, set_outlook_adapter,
    TelegramAdapter, MockTelegramAdapter, set_telegram_adapter,
    DiscordAdapter, MockDiscordAdapter, set_discord_adapter,
    SlackAdapter, MockSlackAdapter, set_slack_adapter,
    SpotifyAdapter, MockSpotifyAdapter, set_spotify_adapter,
    VSCodeAdapter, MockVSCodeAdapter, set_vscode_adapter,
    FileExplorerAdapter, MockFileExplorerAdapter, set_explorer_adapter,
    ChromeAdapter, MockChromeAdapter,
    EdgeAdapter, MockEdgeAdapter,
    YouTubeAdapter, MockYouTubeAdapter, set_youtube_adapter,
    GitHubAdapter, MockGitHubAdapter, set_github_adapter,
    WebsiteAdapter, MockWebsiteAdapter,
    DesktopAdapter, MockDesktopAdapter,
)


class TestUniversalAgentCommands(unittest.TestCase):
    """
    Tests the mandatory commands required by the user prompt:
    - "Jarvis, WhatsApp Rahul and tell him I'll call later."
    - "Jarvis, email my professor that I'll submit the assignment tomorrow."
    - "Jarvis, search Chrome for hackathons in Pune."
    - "Jarvis, open VS Code."
    - "Jarvis, play music on Spotify."
    - "Jarvis, cancel."
    And universal commands:
    - "Open WhatsApp and message Rahul."
    - "Open Gmail and email Professor Sharma."
    - "Open Chrome and search for hackathons."
    - "Open Spotify and play Arijit Singh."
    - "Open GitHub and show my repositories."
    """

    def setUp(self):
        self.conv = ConversationManager()
        self.conv.config.dry_run = True
        self.agent = UniversalJarvisAgent(conversation_manager=self.conv)
        self.planner = self.agent.planner

        # Set up mock adapters for clean deterministic execution
        self.mock_spotify = MockSpotifyAdapter()
        set_spotify_adapter(self.mock_spotify)

        self.mock_outlook = MockOutlookAdapter()
        set_outlook_adapter(self.mock_outlook)

        self.mock_gmail = MockGmailAdapter()
        set_gmail_adapter(self.mock_gmail)

        self.mock_tg = MockTelegramAdapter()
        set_telegram_adapter(self.mock_tg)

        self.mock_vscode = MockVSCodeAdapter()
        set_vscode_adapter(self.mock_vscode)

        self.mock_explorer = MockFileExplorerAdapter()
        set_explorer_adapter(self.mock_explorer)

        self.mock_github = MockGitHubAdapter()
        set_github_adapter(self.mock_github)

        self.mock_youtube = MockYouTubeAdapter()
        set_youtube_adapter(self.mock_youtube)

    def test_command_whatsapp_rahul(self):
        """Tests: 'Jarvis, WhatsApp Rahul and tell him I'll call later.'"""
        cmd = "Jarvis, WhatsApp Rahul and tell him I'll call later."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertIn("call later", plan.message.lower())
        self.assertTrue(plan.requires_confirmation)

    def test_command_email_professor(self):
        """Tests: 'Jarvis, email my professor that I'll submit the assignment tomorrow.'"""
        cmd = "Jarvis, email my professor that I'll submit the assignment tomorrow."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.platform, "gmail")
        self.assertEqual(plan.recipient, "My Professor")
        self.assertIn("assignment tomorrow", plan.body.lower())
        self.assertEqual(plan.subject, "Assignment Submission")
        self.assertTrue(plan.requires_confirmation)

    def test_command_search_chrome(self):
        """Tests: 'Jarvis, search Chrome for hackathons in Pune.'"""
        cmd = "Jarvis, search Chrome for hackathons in Pune."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "web_search")
        self.assertEqual(plan.platform, "chrome")
        self.assertEqual(plan.query, "hackathons in Pune")
        self.assertFalse(plan.requires_confirmation)
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("search_web", tool_names)

    def test_command_open_vscode(self):
        """Tests: 'Jarvis, open VS Code.'"""
        cmd = "Jarvis, open VS Code."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "open_application")
        self.assertEqual(plan.application, "Visual Studio Code")
        self.assertFalse(plan.requires_confirmation)
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("open_application", tool_names)

    def test_command_play_music_spotify(self):
        """Tests: 'Jarvis, play music on Spotify.'"""
        cmd = "Jarvis, play music on Spotify."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "play_music")
        self.assertEqual(plan.platform, "spotify")
        self.assertEqual(plan.query, "music")
        self.assertFalse(plan.requires_confirmation)
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("play_music", tool_names)

    def test_command_cancel(self):
        """Tests: 'Jarvis, cancel.'"""
        res = self.agent.execute_command("Jarvis, cancel.")
        self.assertTrue(res.is_cancelled)
        self.assertIn("cancelled", res.spoken_response.lower())
        self.assertEqual(self.conv.state, DialogState.IDLE)

    def test_universal_open_whatsapp_message(self):
        """Tests: 'Open WhatsApp and message Rahul.'"""
        cmd = "Open WhatsApp and message Rahul."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertTrue(plan.requires_confirmation)

    def test_universal_open_gmail_email(self):
        """Tests: 'Open Gmail and email Professor Sharma.'"""
        cmd = "Open Gmail and email Professor Sharma."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.platform, "gmail")
        self.assertEqual(plan.recipient, "Professor Sharma")
        self.assertTrue(plan.requires_confirmation)

    def test_universal_open_chrome_search(self):
        """Tests: 'Open Chrome and search for hackathons.'"""
        cmd = "Open Chrome and search for hackathons."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "web_search")
        self.assertEqual(plan.platform, "chrome")
        self.assertEqual(plan.query, "hackathons")
        self.assertFalse(plan.requires_confirmation)

    def test_universal_open_spotify_play(self):
        """Tests: 'Open Spotify and play Arijit Singh.'"""
        cmd = "Open Spotify and play Arijit Singh."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "play_music")
        self.assertEqual(plan.platform, "spotify")
        self.assertEqual(plan.query, "Arijit Singh")
        self.assertFalse(plan.requires_confirmation)

    def test_universal_open_github_repos(self):
        """Tests: 'Open GitHub and show my repositories.'"""
        cmd = "Open GitHub and show my repositories."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "browser_automation")
        self.assertIn(plan.platform, ["browser", "github"])
        self.assertIn("repositories", plan.query.lower())


class TestSupportedPlatformsCoverage(unittest.TestCase):
    """
    Tests that all 15 platforms have legitimate adapters and functions:
    WhatsApp, Gmail, Outlook, Telegram, Discord, Slack, Chrome, Edge,
    YouTube, GitHub, Spotify, VS Code, File Explorer, Generic websites, Desktop apps.
    """

    def test_platform_adapters_exist_and_register(self):
        platforms = [
            "whatsapp", "gmail", "outlook", "telegram", "discord", "slack",
            "chrome", "edge", "youtube", "github", "spotify", "vscode",
            "file explorer", "website", "desktop"
        ]
        for p in platforms:
            adapter = get_adapter(p)
            self.assertIsNotNone(adapter, f"Adapter for {p} must exist")
            self.assertTrue(hasattr(adapter, "open"), f"{p} must support open()")
            self.assertTrue(hasattr(adapter, "is_ready"), f"{p} must support is_ready()")

    def test_outlook_adapter_functionality(self):
        mock_outlook = MockOutlookAdapter()
        ok, msg = mock_outlook.compose("test@example.com", "Test Subj", "Test Body")
        self.assertTrue(ok)
        ok_send, send_msg = mock_outlook.send("test@example.com", "Test Subj", "Test Body")
        self.assertTrue(ok_send)
        self.assertEqual(len(mock_outlook.sent_emails), 1)

    def test_telegram_adapter_functionality(self):
        mock_tg = MockTelegramAdapter()
        ok_chat = mock_tg.open_chat("@friend")
        self.assertTrue(ok_chat)
        ok_send, send_msg = mock_tg.send_message("@friend", "Hello Telegram")
        self.assertTrue(ok_send)
        self.assertEqual(len(mock_tg.sent_messages), 1)

    def test_spotify_adapter_functionality(self):
        mock_spotify = MockSpotifyAdapter()
        ok, msg = mock_spotify.play("Arijit Singh")
        self.assertTrue(ok)
        self.assertEqual(mock_spotify.current_query, "Arijit Singh")
        self.assertEqual(mock_spotify.playback_state, "playing")

        mock_spotify.pause()
        self.assertEqual(mock_spotify.playback_state, "paused")

        mock_spotify.resume()
        self.assertEqual(mock_spotify.playback_state, "playing")

    def test_vscode_adapter_functionality(self):
        mock_vscode = MockVSCodeAdapter()
        ok = mock_vscode.open("e:/Projects/jarvis")
        self.assertTrue(ok)
        self.assertIn("e:/Projects/jarvis", mock_vscode.opened_paths)

    def test_file_explorer_adapter_functionality(self):
        mock_explorer = MockFileExplorerAdapter()
        ok = mock_explorer.open("Downloads")
        self.assertTrue(ok)
        self.assertIn("Downloads", mock_explorer.opened_paths)


if __name__ == "__main__":
    unittest.main()
