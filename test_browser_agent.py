"""
Unit and Integration Tests for General Browser Automation Agent
Verifies:
- All 11 browser tools: open_browser, navigate, search, click, type_text, scroll, go_back,
  read_page, find_element, take_screenshot, verify_page
- Agent loop: PLAN -> ACT -> OBSERVE -> VERIFY -> NEXT ACTION
- Specific sites & generic sites:
  - Google (search)
  - YouTube (open, search box, submit, verify results)
  - GitHub (navigation, repo opening, verification)
  - VIT website (navigation, registration page discovery)
  - Generic unfamiliar websites (DOM, accessibility, form interaction)
- Safety confirmation enforcement:
  - purchase
  - submit application
  - delete content
  - cancellation flow
"""

import os
import unittest

from engine.browser.dom import DOMElement, DOMParser, PageObservation
from engine.browser.safety import BrowserSafetyManager
from engine.browser.tools import BrowserTools
from engine.browser.agent import BrowserAgent, MockBrowserAgent, BrowserStep, BrowserAgentResult
from engine.browser import (
    get_browser_agent,
    set_browser_agent,
    reset_browser_agent,
)
from engine.actions.planner import ActionPlanner
from engine.actions.registry import (
    DEFAULT_REGISTRY,
    RunBrowserGoalTool,
    NavigateTool,
    ClickBrowserElementTool,
    TypeBrowserTextTool,
    ReadPageTool,
    VerifyPageTool,
)
from engine.actions.conversation import ConversationManager, DialogState


class TestBrowserToolsCore(unittest.TestCase):
    """Tests the 11 core browser tools."""

    def setUp(self):
        self.tools = BrowserTools(headless=True)
        # Pre-seed a page observation for element testing
        sample_html = """
        <html>
            <head><title>Test Portal</title></head>
            <body>
                <h1>Welcome to Portal</h1>
                <input id="search-input" name="q" placeholder="Search..." type="text" />
                <button id="submit-btn" type="submit">Submit</button>
                <a id="docs-link" href="/docs">Documentation</a>
                <a id="register-link" href="/register">Register Now</a>
            </body>
        </html>
        """
        self.tools.current_observation = DOMParser.parse_html(sample_html, url="https://example.com")
        self.tools.current_url = "https://example.com"

    def test_open_browser(self):
        ok = self.tools.open_browser("chrome")
        self.assertTrue(ok)
        self.assertTrue(self.tools.is_browser_open)

    def test_navigate(self):
        ok = self.tools.navigate("https://example.org")
        self.assertTrue(ok)
        self.assertEqual(self.tools.current_url, "https://example.org")

    def test_search(self):
        ok = self.tools.search("hackathons in Pune", engine="google")
        self.assertTrue(ok)
        self.assertIn("hackathons+in+Pune", self.tools.current_url)

    def test_find_element(self):
        el = self.tools.find_element("search-input")
        self.assertIsNotNone(el)
        self.assertEqual(el.element_id, "search-input")

        el_by_text = self.tools.find_element("Documentation")
        self.assertIsNotNone(el_by_text)
        self.assertEqual(el_by_text.tag, "a")

    def test_click(self):
        ok, msg = self.tools.click("Documentation")
        self.assertTrue(ok)
        self.assertIn("navigated to https://example.com/docs", msg)
        self.assertEqual(self.tools.current_url, "https://example.com/docs")

    def test_type_text(self):
        ok, msg = self.tools.type_text("search-input", "Python AI")
        self.assertTrue(ok)
        self.assertIn("Typed 'Python AI'", msg)

    def test_scroll(self):
        ok = self.tools.scroll("down", 3)
        self.assertTrue(ok)

    def test_go_back(self):
        self.tools.navigate("https://example.com/page1")
        self.tools.navigate("https://example.com/page2")
        self.assertEqual(self.tools.current_url, "https://example.com/page2")
        ok = self.tools.go_back()
        self.assertTrue(ok)
        self.assertEqual(self.tools.current_url, "https://example.com/page1")

    def test_read_page(self):
        content = self.tools.read_page()
        self.assertIn("Page Title:", content)
        self.assertIn("URL:", content)

    def test_take_screenshot(self):
        path = self.tools.take_screenshot()
        self.assertTrue(isinstance(path, str))

    def test_verify_page(self):
        ok, msg = self.tools.verify_page("Test Portal")
        self.assertTrue(ok)
        self.assertIn("Verified", msg)

        fail_ok, fail_msg = self.tools.verify_page("NonExistentString")
        self.assertFalse(fail_ok)


class TestBrowserAgentWebsites(unittest.TestCase):
    """Tests BrowserAgent across Google, YouTube, GitHub, VIT, and generic websites."""

    def setUp(self):
        self.mock_agent = MockBrowserAgent()
        set_browser_agent(self.mock_agent)

    def tearDown(self):
        reset_browser_agent()

    def test_youtube_search_agent_loop(self):
        """
        Tests: 'Search YouTube for Java DSA.'
        Follows: PLAN -> ACT -> OBSERVE -> VERIFY -> NEXT ACTION
        """
        result = self.mock_agent.execute_goal("Search YouTube for Java DSA.")
        self.assertTrue(result.success)
        self.assertEqual(len(result.steps_executed), 5)

        actions = [s.action for s in result.steps_executed]
        self.assertEqual(actions, ["open_browser", "navigate", "find_element", "type_text", "verify"])
        # Verify search action occurred and observation was captured
        self.assertIn("youtube.com", result.final_url.lower())
        self.assertTrue(any(s.status in ["executed", "verified"] for s in result.steps_executed))

    def test_google_search(self):
        """Tests: 'Open Chrome and search for hackathons in Pune.'"""
        result = self.mock_agent.execute_goal("Open Chrome and search for hackathons in Pune.")
        self.assertTrue(result.success)
        self.assertIn("google.com/search", result.final_url)
        self.assertIn("hackathons in pune", result.page_title.lower())

    def test_github_repository(self):
        """Tests: 'Open GitHub and open my repository.'"""
        result = self.mock_agent.execute_goal("Open GitHub and open my repository.")
        self.assertTrue(result.success)
        self.assertIn("github.com", result.final_url)
        self.assertIn("my-repo", result.final_url)

    def test_vit_website_and_registration(self):
        """Tests: 'Open the VIT website.' and finding registration."""
        result = self.mock_agent.execute_goal("Open the VIT website.")
        self.assertTrue(result.success)
        self.assertIn("vit.ac.in", result.final_url)
        self.assertIn("VIT", result.page_title)

    # Find registration page
        reg_result = self.mock_agent.execute_goal("Find the registration page for this hackathon.")
        self.assertTrue(reg_result.success)
        self.assertIn("register", reg_result.final_url)
        self.assertIn("Registration", reg_result.page_title)

    def test_generic_unfamiliar_website(self):
        """Tests interacting with an unfamiliar generic website using DOM structure and links."""
        custom_html = """
        <html>
            <head><title>Pune AI Hackathon 2026</title></head>
            <body>
                <h1>Welcome to Pune AI Hackathon</h1>
                <p>Build the future of autonomous agents.</p>
                <a id="rules" href="/rules">Event Rules</a>
                <a id="apply" href="/apply">Register Now</a>
            </body>
        </html>
        """
        self.mock_agent.tools.current_url = "https://pune-hackathon.org"
        self.mock_agent.tools.current_observation = DOMParser.parse_html(custom_html, url="https://pune-hackathon.org")

        # Find and click element on this unfamiliar website
        ok, msg = self.mock_agent.tools.click("Event Rules")
        self.assertTrue(ok)
        self.assertIn("/rules", self.mock_agent.tools.current_url)


class TestBrowserSafetyGuardrails(unittest.TestCase):
    """Tests safety confirmation enforcement for purchases, applications, posts, and deletions."""

    def setUp(self):
        self.mock_agent = MockBrowserAgent()
        set_browser_agent(self.mock_agent)
        self.manager = ConversationManager()

    def tearDown(self):
        reset_browser_agent()

    def test_purchase_requires_confirmation(self):
        requires_confirm, category, warning = BrowserSafetyManager.check_action(
            action_type="click",
            target_label="Buy Now",
        )
        self.assertTrue(requires_confirm)
        self.assertEqual(category, "purchase")

    def test_submit_application_requires_confirmation(self):
        requires_confirm, category, warning = BrowserSafetyManager.check_action(
            action_type="click",
            target_label="Submit Application",
        )
        self.assertTrue(requires_confirm)
        self.assertEqual(category, "submit application")

    def test_delete_content_requires_confirmation(self):
        requires_confirm, category, warning = BrowserSafetyManager.check_action(
            action_type="click",
            target_label="Delete Repository",
        )
        self.assertTrue(requires_confirm)
        self.assertEqual(category, "delete content")

    def test_conversation_flow_blocks_and_confirms(self):
        """
        User asks for purchase -> JARVIS pauses and requests confirmation -> User cancels -> Action cancelled.
        """
        resp = self.manager.process_turn("Purchase the laptop on Amazon.")
        self.assertEqual(resp.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("purchase", resp.spoken_text.lower())

        cancel_resp = self.manager.process_turn("Cancel")
        self.assertTrue(cancel_resp.cancelled)
        self.assertEqual(cancel_resp.state, DialogState.IDLE)


class TestActionPlannerBrowserCommands(unittest.TestCase):
    """Tests ActionPlanner routing for browser automation commands."""

    def setUp(self):
        self.planner = ActionPlanner()

    def test_planner_youtube_command(self):
        plan = self.planner.plan("Go to YouTube and search for Java tutorials.")
        self.assertEqual(plan.intent, "browser_automation")
        self.assertEqual(plan.platform, "browser")
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("browser_agent", tool_names)

    def test_planner_github_command(self):
        plan = self.planner.plan("Open GitHub and open my repository.")
        self.assertEqual(plan.intent, "browser_automation")
        self.assertEqual(plan.platform, "browser")

    def test_planner_vit_command(self):
        plan = self.planner.plan("Open the VIT website.")
        self.assertEqual(plan.intent, "browser_automation")

    def test_planner_find_registration_command(self):
        plan = self.planner.plan("Find the registration page for this hackathon.")
        self.assertEqual(plan.intent, "browser_automation")


if __name__ == "__main__":
    unittest.main()
