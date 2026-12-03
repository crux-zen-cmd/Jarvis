"""
Jarvis Universal Action Engine — Comprehensive Automated Test Suite
Tests all Phase 1 capabilities:
1. send_message intent & variations
2. send_email intent
3. open_application intent
4. web_search intent
5. multi-step plan generation
6. incomplete commands (multi-turn)
7. cancellation flow
8. confirmation flow
9. ambiguous contact resolution
10. safety & risk enforcement
"""

import unittest
from engine.actions import (
    ActionPlanner,
    ActionRegistry,
    ConversationManager,
    DialogState,
    RiskLevel,
    DEFAULT_CONFIG,
    DEFAULT_REGISTRY,
    ActionConfig,
)


class TestActionPlanner(unittest.TestCase):
    """Test natural language to structured ActionPlan conversion."""

    def setUp(self):
        self.planner = ActionPlanner()

    def test_send_message_full(self):
        cmd = "Jarvis, open WhatsApp and send Rahul a message saying I'm not available today."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertIn("not available today", plan.message.lower())
        self.assertTrue(plan.requires_confirmation)
        self.assertGreaterEqual(len(plan.steps), 5)

        # Check step sequence
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("open_application", tool_names)
        self.assertIn("find_contact", tool_names)
        self.assertIn("open_chat", tool_names)
        self.assertIn("prepare_message", tool_names)
        self.assertIn("send_message", tool_names)
        self.assertIn("verify_action", tool_names)

    def test_send_message_variations(self):
        variations = [
            ("open whatsapp and message rahul that i'll be late", "Rahul", "i'll be late"),
            ("send rahul a message saying i'll call him later", "Rahul", "i'll call him later"),
            ("whatsapp rahul that i'll call later", "Rahul", "i'll call later"),
            ("tell rahul i'm busy today", "Rahul", "i'm busy today"),
        ]
        for cmd, expected_recipient, expected_submsg in variations:
            plan = self.planner.plan(cmd)
            self.assertEqual(plan.intent, "send_message", f"Failed for {cmd}")
            self.assertEqual(plan.recipient, expected_recipient, f"Failed recipient for {cmd}")
            self.assertIn(expected_submsg, plan.message.lower(), f"Failed message for {cmd}")
            self.assertTrue(plan.requires_confirmation)

    def test_send_email_intent(self):
        cmd = "Jarvis, send an email to Professor Sharma saying I'll submit the assignment tomorrow."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.platform, "gmail")
        self.assertEqual(plan.recipient, "Professor Sharma")
        self.assertIn("submit the assignment tomorrow", plan.body.lower())
        self.assertTrue(plan.requires_confirmation)
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("send_email", tool_names)

    def test_open_application_intent(self):
        cmd = "Jarvis, open VS Code."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "open_application")
        self.assertEqual(plan.application, "Visual Studio Code")
        self.assertFalse(plan.requires_confirmation)
        self.assertEqual(len(plan.steps), 1)
        self.assertEqual(plan.steps[0].tool_name, "open_application")
        self.assertEqual(plan.steps[0].risk_level, RiskLevel.LOW)

    def test_web_search_intent(self):
        cmd = "Jarvis, open Chrome and search for hackathons in Pune."
        plan = self.planner.plan(cmd)

        self.assertEqual(plan.intent, "web_search")
        self.assertEqual(plan.platform, "chrome")
        self.assertEqual(plan.query, "hackathons in Pune")
        self.assertFalse(plan.requires_confirmation)
        tool_names = [s.tool_name for s in plan.steps]
        self.assertIn("search_web", tool_names)

    def test_to_dict_structure(self):
        cmd = "Open WhatsApp and send Rahul a message saying I'm not available today."
        plan = self.planner.plan(cmd)
        d = plan.to_dict()

        self.assertIn("intent", d)
        self.assertIn("platform", d)
        self.assertIn("recipient", d)
        self.assertIn("message", d)
        self.assertIn("requires_confirmation", d)
        self.assertIn("steps", d)
        self.assertIsInstance(d["steps"], list)


class TestConversationManager(unittest.TestCase):
    """Test multi-turn state, incomplete commands, cancellation, and ambiguity."""

    def setUp(self):
        self.config = ActionConfig(
            contacts={
                "rahul": ["Rahul Patil", "Rahul Sharma"],  # Ambiguous
                "alex": "+12345678900",                     # Unambiguous
            },
            dry_run=True,
        )
        self.manager = ConversationManager(config=self.config)

    def test_incomplete_command_multi_turn(self):
        """User says 'message Alex' then provides the message in turn 2."""
        # Turn 1
        resp1 = self.manager.process_turn("Jarvis, message Alex.")
        self.assertEqual(resp1.state, DialogState.AWAITING_MESSAGE)
        self.assertIn("What should I tell Alex?", resp1.spoken_text)

        # Turn 2
        resp2 = self.manager.process_turn("I'm not available today.")
        self.assertEqual(resp2.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("Alex", resp2.spoken_text)
        self.assertIn("I'm not available today", resp2.spoken_text)

        # Turn 3: Confirm
        resp3 = self.manager.process_turn("Yes")
        self.assertTrue(resp3.is_complete)
        self.assertIn("Done", resp3.spoken_text)
        self.assertEqual(self.manager.state, DialogState.IDLE)

    def test_cancellation(self):
        """User cancels mid-flow."""
        # Turn 1: Start incomplete command
        self.manager.process_turn("Jarvis, message Alex.")
        self.assertEqual(self.manager.state, DialogState.AWAITING_MESSAGE)

        # Turn 2: User says Cancel
        resp = self.manager.process_turn("Cancel")
        self.assertTrue(resp.cancelled)
        self.assertEqual(resp.state, DialogState.IDLE)
        self.assertIn("cancelled", resp.spoken_text.lower())
        self.assertIsNone(self.manager.pending_plan)

    def test_negative_confirmation(self):
        """User declines confirmation."""
        # Start complete command for unambiguous contact Alex
        resp1 = self.manager.process_turn("Send Alex a message saying hello.")
        self.assertEqual(resp1.state, DialogState.AWAITING_CONFIRMATION)

        # User says 'No'
        resp2 = self.manager.process_turn("No")
        self.assertTrue(resp2.cancelled)
        self.assertEqual(self.manager.state, DialogState.IDLE)
        self.assertIn("won't send", resp2.spoken_text.lower())

    def test_ambiguous_contact_resolution(self):
        """Multiple Rahuls exist in contacts -> ask user to disambiguate."""
        resp1 = self.manager.process_turn("Jarvis, send Rahul that I'm not available today.")
        self.assertEqual(resp1.state, DialogState.AWAITING_AMBIGUITY)
        self.assertIn("Rahul Patil", resp1.spoken_text)
        self.assertIn("Rahul Sharma", resp1.spoken_text)

        # User specifies Rahul Patil
        resp2 = self.manager.process_turn("Rahul Patil")
        self.assertEqual(resp2.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("Rahul Patil", resp2.spoken_text)

        # User confirms
        resp3 = self.manager.process_turn("Yes")
        self.assertTrue(resp3.is_complete)
        self.assertIn("Rahul Patil", resp3.spoken_text)


class TestActionRegistryAndSafety(unittest.TestCase):
    """Test registry tools and strict security boundaries."""

    def setUp(self):
        self.registry = DEFAULT_REGISTRY

    def test_registry_contains_required_tools(self):
        required = [
            "open_application",
            "open_url",
            "search_web",
            "send_message",
            "send_email",
            "type_text",
            "click",
            "press_key",
            "find_contact",
            "read_screen",
            "take_screenshot",
            "verify_action",
        ]
        for name in required:
            tool = self.registry.get(name)
            self.assertIsNotNone(tool, f"Tool {name} missing from registry")
            self.assertEqual(tool.name, name)
            self.assertIsNotNone(tool.description)
            self.assertIsNotNone(tool.parameters)

    def test_risk_levels(self):
        high_tools = ["send_message", "send_email"]
        for name in high_tools:
            tool = self.registry.get(name)
            self.assertEqual(tool.risk_level, RiskLevel.HIGH)
            self.assertTrue(tool.requires_confirmation)

        low_tools = ["open_application", "open_url", "search_web", "find_contact", "read_screen"]
        for name in low_tools:
            tool = self.registry.get(name)
            self.assertEqual(tool.risk_level, RiskLevel.LOW)
            self.assertFalse(tool.requires_confirmation)


if __name__ == "__main__":
    unittest.main()
