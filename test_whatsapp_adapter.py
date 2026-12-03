"""
Test Suite for JARVIS Phase 3: WhatsApp Platform Adapter
Validates:
1. Flow: Voice -> Intent -> Action Plan -> Open WhatsApp -> Find Contact ->
   Resolve Contact -> Open Chat -> Type Message -> Confirm -> Send -> Verify -> Report Success
2. Message extraction variations (Message, Tell, WhatsApp, Send a WhatsApp saying...)
3. Ambiguity resolution (Multiple contacts -> Ask which one)
4. Contact resolution (1 match -> proceed, 0 matches -> report not found)
5. Logged out state handling ("WhatsApp requires login...")
6. Confirmation variations (Yes / Send it / Go ahead vs No / Cancel / Don't send)
7. Verification and error recovery (Success vs verification failure)
8. Generalized support for ANY contact and ANY message (not hardcoded)
"""

import unittest
from unittest.mock import patch, MagicMock

from engine.actions.planner import ActionPlanner
from engine.actions.conversation import ConversationManager, DialogState
from engine.actions.config import ActionConfig
from engine.platforms.whatsapp import (
    WhatsAppAdapter,
    MockWhatsAppAdapter,
    get_whatsapp_adapter,
    set_whatsapp_adapter,
)
from engine.platforms.whatsapp.adapter import clean_contact_name_from_item


class TestWhatsAppMessageExtraction(unittest.TestCase):
    """Test extracting recipient and message across diverse natural language commands."""

    def setUp(self):
        self.planner = ActionPlanner()

    def test_open_whatsapp_only(self):
        """User: 'Open WhatsApp.'"""
        plan = self.planner.plan("Open WhatsApp.")
        self.assertEqual(plan.intent, "open_application")
        self.assertEqual(plan.application.lower(), "whatsapp")
        self.assertIsNone(plan.recipient)
        self.assertIsNone(plan.message)

    def test_message_contact_without_body(self):
        """User: 'Message Rahul.'"""
        plan = self.planner.plan("Message Rahul.")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertIsNone(plan.message)

    def test_message_saying_format(self):
        """User: 'Message Rahul saying I'm not available today.'"""
        plan = self.planner.plan("Message Rahul saying I'm not available today.")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertEqual(plan.message, "I'm not available today")

    def test_tell_format(self):
        """User: 'Tell Rahul I'm not available today.'"""
        plan = self.planner.plan("Tell Rahul I'm not available today.")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertEqual(plan.message, "I'm not available today")

    def test_whatsapp_verb_format(self):
        """User: 'WhatsApp Rahul that I'll call later.'"""
        plan = self.planner.plan("WhatsApp Rahul that I'll call later.")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertEqual(plan.message, "I'll call later")

    def test_send_a_whatsapp_saying_format(self):
        """User: 'Send Rahul a WhatsApp saying I'll reach in 20 minutes.'"""
        plan = self.planner.plan("Send Rahul a WhatsApp saying I'll reach in 20 minutes.")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertEqual(plan.message, "I'll reach in 20 minutes")

    def test_send_contact_that_format(self):
        """User: 'Send Rahul that I'm not available today.'"""
        plan = self.planner.plan("Send Rahul that I'm not available today.")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.recipient, "Rahul")
        self.assertEqual(plan.message, "I'm not available today")

    def test_arbitrary_contact_and_message(self):
        """Must work with ANY contact and ANY message (not hardcoded to Rahul)."""
        plan1 = self.planner.plan("WhatsApp Priya that the presentation is ready.")
        self.assertEqual(plan1.recipient, "Priya")
        self.assertEqual(plan1.message, "the presentation is ready")

        plan2 = self.planner.plan("Tell David I will be there by 5 PM.")
        self.assertEqual(plan2.recipient, "David")
        self.assertEqual(plan2.message, "I will be there by 5 PM")


    def test_open_whatsapp_and_send_message_to_someone(self):
        """User: 'open whatsapp and send message to someone' -> ask who."""
        plan = self.planner.plan("open whatsapp and send message to someone")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertIsNone(plan.recipient)
        self.assertIsNone(plan.message)

    def test_open_whatsapp_without_and_multitoken_recipient(self):
        """User: 'open whatsapp send message to Rahul Patil' -> full recipient."""
        plan = self.planner.plan("open whatsapp send message to Rahul Patil")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertEqual(plan.recipient, "Rahul Patil")
        self.assertIsNone(plan.message)

    def test_open_whatsapp_and_chat_with_contact(self):
        """User: 'open whatsapp and chat with Sarah' -> chat_mode enabled."""
        plan = self.planner.plan("open whatsapp and chat with Sarah")
        self.assertEqual(plan.intent, "send_message")
        self.assertEqual(plan.platform, "whatsapp")
        self.assertEqual(plan.recipient, "Sarah")
        self.assertTrue(plan.metadata.get("chat_mode"))

    def test_msg_and_whatsaap_shorthand_variants(self):
        """User typos/shorthands like 'send msg on whatsaap' and 'can you send a msg to Priya on whats app' work cleanly."""
        from engine.commands import _is_action_engine_command
        from engine.brain import send_whatsapp_message_tool

        self.assertTrue(_is_action_engine_command("send msg on whatsaap"))
        self.assertTrue(_is_action_engine_command("can you send a msg to Priya on whats app"))

        plan1 = self.planner.plan("send msg on whatsaap")
        self.assertEqual(plan1.intent, "send_message")
        self.assertEqual(plan1.platform, "whatsapp")
        self.assertIsNone(plan1.recipient)
        self.assertIsNone(plan1.message)

        plan2 = self.planner.plan("can you send a msg to Priya on whats app")
        self.assertEqual(plan2.intent, "send_message")
        self.assertEqual(plan2.platform, "whatsapp")
        self.assertEqual(plan2.recipient, "Priya")
        self.assertIsNone(plan2.message)

        plan3 = self.planner.plan("sending msg on whatsapp to Sarah saying Hello there")
        self.assertEqual(plan3.intent, "send_message")
        self.assertEqual(plan3.platform, "whatsapp")
        self.assertEqual(plan3.recipient, "Sarah")
        self.assertEqual(plan3.message, "Hello there")

        self.assertTrue(callable(send_whatsapp_message_tool))

    def test_search_vaibhav_gadpe_spelled_letters_and_pronoun(self):
        """Covers 'search Vaibhav G-A-D-P-E on whatsapp' and follow-up pronoun phrasing."""
        from engine.commands import _is_action_engine_command

        cmd1 = "search Vaibhav G-A-D-P-E on whatsapp"
        self.assertTrue(_is_action_engine_command(cmd1))
        plan1 = self.planner.plan(cmd1)
        self.assertEqual(plan1.intent, "send_message")
        self.assertEqual(plan1.platform, "whatsapp")
        self.assertEqual(plan1.recipient, "Vaibhav Gadpe")
        self.assertIsNone(plan1.message)

        cmd2 = "no send him now search the search his name and send him send him a message"
        self.assertTrue(_is_action_engine_command(cmd2))
        plan2 = self.planner.plan(cmd2, context={"last_recipient": "Vaibhav Gadpe"})
        self.assertEqual(plan2.intent, "send_message")
        self.assertEqual(plan2.platform, "whatsapp")


class TestWhatsAppContactCleaning(unittest.TestCase):
    """Test extracting clean contact names from UI elements."""

    def test_clean_name_variations(self):
        self.assertEqual(
            clean_contact_name_from_item("Rohit Dhangar 22:51 Question_Bank_OOP.pdf • 1 page"),
            "Rohit Dhangar",
        )
        self.assertEqual(
            clean_contact_name_from_item("7 unread messages Ekasutram : Maths Community 2026-27 22:06"),
            "Ekasutram : Maths Community 2026-27",
        )
        self.assertEqual(
            clean_contact_name_from_item("Rahul Bora Owner 01/08/2026 Paid using PhonePe UPI"),
            "Rahul Bora Owner",
        )
        self.assertEqual(
            clean_contact_name_from_item("ROHIT MOHARIL"),
            "ROHIT MOHARIL",
        )


class TestWhatsAppAdapterOperations(unittest.TestCase):
    """Test WhatsAppAdapter methods with MockWhatsAppAdapter."""

    def setUp(self):
        self.mock_adapter = MockWhatsAppAdapter(
            logged_in=True,
            contacts_db={
                "rahul": ["Rahul Patil", "Rahul Sharma", "Rahul College"],
                "sarah": ["Sarah Connor"],
            },
        )
        set_whatsapp_adapter(self.mock_adapter)

    def tearDown(self):
        set_whatsapp_adapter(WhatsAppAdapter())

    def test_logged_out_state(self):
        """If WhatsApp is logged out: 'WhatsApp requires login. Please log in and tell me when you're ready.'"""
        self.mock_adapter.logged_in = False
        logged_in, msg = self.mock_adapter.is_logged_in()
        self.assertFalse(logged_in)
        self.assertEqual(msg, "WhatsApp requires login. Please log in and tell me when you're ready.")

        resolved, matches, res_msg = self.mock_adapter.resolve_contact("Rahul")
        self.assertIsNone(resolved)
        self.assertEqual(res_msg, "WhatsApp requires login. Please log in and tell me when you're ready.")

    def test_multiple_contacts_ambiguity(self):
        """Multiple Rahuls exist -> report multiple and ask which one."""
        resolved, matches, msg = self.mock_adapter.resolve_contact("Rahul")
        self.assertIsNone(resolved)
        self.assertEqual(len(matches), 3)
        self.assertIn("Rahul Patil", matches)
        self.assertIn("Rahul Sharma", matches)
        self.assertIn("Rahul College", matches)
        self.assertIn("I found multiple contacts named Rahul. Which one do you mean?", msg)

    def test_single_contact_resolution(self):
        """Exactly one Sarah exists -> resolve cleanly."""
        resolved, matches, msg = self.mock_adapter.resolve_contact("Sarah")
        self.assertEqual(resolved, "Sarah Connor")
        self.assertEqual(len(matches), 1)
        self.assertIn("I found Sarah Connor.", msg)

    def test_zero_contacts_found(self):
        """Contact does not exist -> 'I couldn't find {name} on WhatsApp.'"""
        resolved, matches, msg = self.mock_adapter.resolve_contact("ZackaryNonExistent")
        self.assertIsNone(resolved)
        self.assertEqual(matches, [])
        self.assertIn("I couldn't find ZackaryNonExistent on WhatsApp.", msg)

    def test_send_and_verify_success(self):
        """Send message and verify appearance in conversation."""
        self.mock_adapter.open_chat("Sarah Connor")
        self.mock_adapter.type_message("See you soon")
        success, report = self.mock_adapter.send_message("See you soon", verify=True)
        self.assertTrue(success)
        self.assertEqual(self.mock_adapter.sent_messages, [("Sarah Connor", "See you soon")])

    def test_verification_failure_handled(self):
        """If message does not appear in conversation -> report failure."""
        self.mock_adapter.fail_verification = True
        self.mock_adapter.open_chat("Sarah Connor")
        self.mock_adapter.type_message("See you soon")
        success, report = self.mock_adapter.send_message("See you soon", verify=True)
        self.assertFalse(success)
        self.assertEqual(report, "I couldn't confirm that the WhatsApp message was sent.")


class TestWhatsAppConversationFlow(unittest.TestCase):
    """End-to-end multi-turn conversation flow tests."""

    def setUp(self):
        # Configure empty local contacts to ensure resolution queries WhatsApp adapter
        self.config = ActionConfig(contacts={})
        self.mock_adapter = MockWhatsAppAdapter(
            logged_in=True,
            contacts_db={
                "rahul": ["Rahul Patil", "Rahul Sharma", "Rahul College"],
                "sarah": ["Sarah Connor"],
                "alex": ["Alex Smith"],
            },
        )
        set_whatsapp_adapter(self.mock_adapter)
        self.manager = ConversationManager(config=self.config)

    def tearDown(self):
        set_whatsapp_adapter(WhatsAppAdapter())

    def test_flow_open_whatsapp(self):
        """Test 1: 'Open WhatsApp.'"""
        resp = self.manager.process_turn("Open WhatsApp.")
        self.assertEqual(resp.state, DialogState.IDLE)
        self.assertIn("Open", resp.spoken_text)

    def test_flow_message_rahul_incomplete(self):
        """Test 2: 'Message Rahul.' -> Expected: 'What should I tell Rahul?'"""
        resp = self.manager.process_turn("Message Rahul.")
        self.assertEqual(resp.state, DialogState.AWAITING_MESSAGE)
        self.assertEqual(resp.spoken_text, "What should I tell Rahul?")

    def test_flow_tell_rahul_followup(self):
        """Test 3: 'Tell Rahul I'm not available today.' -> message preparation."""
        # Step A: Incomplete command
        self.manager.process_turn("Message Rahul.")
        # Step B: Provide message -> detects multiple Rahuls
        resp2 = self.manager.process_turn("I'm not available today.")
        self.assertEqual(resp2.state, DialogState.AWAITING_AMBIGUITY)
        self.assertIn("multiple contacts named Rahul", resp2.spoken_text)

    def test_flow_ambiguity_and_confirmation(self):
        """Test 4 & 6: 'Send Rahul that I'm not available today.' -> Disambiguation + Confirmation."""
        # Turn 1: Initial command
        resp1 = self.manager.process_turn("Send Rahul that I'm not available today.")
        self.assertEqual(resp1.state, DialogState.AWAITING_AMBIGUITY)
        self.assertIn("multiple contacts named Rahul", resp1.spoken_text)
        self.assertIn("Rahul Patil", resp1.spoken_text)
        self.assertIn("Rahul Sharma", resp1.spoken_text)
        self.assertIn("Rahul College", resp1.spoken_text)

        # Turn 2: User specifies 'Rahul Patil'
        resp2 = self.manager.process_turn("Rahul Patil")
        self.assertEqual(resp2.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("I found Rahul Patil", resp2.spoken_text)
        self.assertIn("I'm not available today", resp2.spoken_text)
        self.assertIn("Should I send it?", resp2.spoken_text)

        # Turn 3: User confirms 'Yes'
        resp3 = self.manager.process_turn("Yes")
        self.assertTrue(resp3.is_complete)
        self.assertEqual(resp3.state, DialogState.IDLE)
        self.assertEqual(resp3.spoken_text, "Done. I sent the message to Rahul Patil.")
        self.assertEqual(self.mock_adapter.sent_messages, [("Rahul Patil", "I'm not available today")])

    def test_flow_positive_confirmation_variations(self):
        """Test confirmation with 'Send it' and 'Go ahead'."""
        for confirm_phrase in ["Send it", "Go ahead"]:
            self.manager.reset()
            self.mock_adapter.sent_messages = []

            # Turn 1: Single contact (Sarah)
            resp1 = self.manager.process_turn("Tell Sarah I'll be late.")
            self.assertEqual(resp1.state, DialogState.AWAITING_CONFIRMATION)
            self.assertIn("Sarah Connor", resp1.spoken_text)

            # Turn 2: Confirm with phrase
            resp2 = self.manager.process_turn(confirm_phrase)
            self.assertTrue(resp2.is_complete)
            self.assertEqual(resp2.spoken_text, "Done. I sent the message to Sarah Connor.")
            self.assertEqual(self.mock_adapter.sent_messages, [("Sarah Connor", "I'll be late")])

    def test_flow_cancellation(self):
        """Test 5: 'Cancel.' -> Expected: no message sent."""
        # Turn 1: Setup confirmation state
        resp1 = self.manager.process_turn("Tell Sarah I'm heading out.")
        self.assertEqual(resp1.state, DialogState.AWAITING_CONFIRMATION)

        # Turn 2: Cancel
        resp2 = self.manager.process_turn("Cancel")
        self.assertTrue(resp2.cancelled)
        self.assertEqual(resp2.state, DialogState.IDLE)
        self.assertIn("cancelled", resp2.spoken_text.lower())
        self.assertEqual(self.mock_adapter.sent_messages, [])

    def test_flow_negative_confirmation_variations(self):
        """Test negative confirmations: 'No', 'Don't send'."""
        for decline_phrase in ["No", "Don't send"]:
            self.manager.reset()
            self.mock_adapter.sent_messages = []

            resp1 = self.manager.process_turn("Tell Sarah hello.")
            self.assertEqual(resp1.state, DialogState.AWAITING_CONFIRMATION)

            resp2 = self.manager.process_turn(decline_phrase)
            self.assertTrue(resp2.cancelled)
            self.assertEqual(resp2.state, DialogState.IDLE)
            self.assertTrue("won't send" in resp2.spoken_text.lower() or "cancelled" in resp2.spoken_text.lower())
            self.assertEqual(self.mock_adapter.sent_messages, [])

    def test_flow_logged_out(self):
        """If WhatsApp is logged out, inform user and do not proceed."""
        self.mock_adapter.logged_in = False
        resp = self.manager.process_turn("Tell Sarah I'm ready.")
        self.assertEqual(resp.state, DialogState.IDLE)
        self.assertEqual(
            resp.spoken_text,
            "WhatsApp requires login. Please log in and tell me when you're ready.",
        )
        self.assertEqual(self.mock_adapter.sent_messages, [])

    def test_flow_contact_not_found(self):
        """If contact not found: 'I couldn't find {name} on WhatsApp.'"""
        resp = self.manager.process_turn("Tell UnknownPerson hello.")
        self.assertEqual(resp.state, DialogState.IDLE)
        self.assertIn("couldn't find", resp.spoken_text.lower())
        self.assertIn("unknownperson", resp.spoken_text.lower())
        self.assertEqual(self.mock_adapter.sent_messages, [])

    def test_flow_verification_failure(self):
        """If verification fails after sending: 'I couldn't confirm that the WhatsApp message was sent.'"""
        self.mock_adapter.fail_verification = True
        resp1 = self.manager.process_turn("Tell Sarah test message.")
        self.assertEqual(resp1.state, DialogState.AWAITING_CONFIRMATION)

        resp2 = self.manager.process_turn("Yes")
        self.assertFalse(resp2.is_complete)
        self.assertEqual(resp2.spoken_text, "I couldn't confirm that the WhatsApp message was sent.")

    def test_flow_send_message_to_someone_and_search(self):
        """User: 'open whatsapp and send message to someone' -> 'Sarah' -> 'Hello' -> 'Yes'."""
        resp1 = self.manager.process_turn("open whatsapp and send message to someone")
        self.assertEqual(resp1.state, DialogState.AWAITING_RECIPIENT)
        self.assertIn("Who do you want to message", resp1.spoken_text)

        resp2 = self.manager.process_turn("Sarah")
        self.assertEqual(resp2.state, DialogState.AWAITING_MESSAGE)
        self.assertIn("What should I tell Sarah?", resp2.spoken_text)
        self.assertTrue(self.mock_adapter.opened)
        self.assertEqual(self.mock_adapter.active_chat, "Sarah Connor")

        resp3 = self.manager.process_turn("Hello Sarah!")
        self.assertEqual(resp3.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("Sarah Connor", resp3.spoken_text)

        resp4 = self.manager.process_turn("Yes")
        self.assertTrue(resp4.is_complete)
        self.assertEqual(resp4.state, DialogState.IDLE)
        self.assertEqual(self.mock_adapter.sent_messages, [("Sarah Connor", "Hello Sarah!")])

    def test_flow_continuous_chat_mode(self):
        """User: 'open whatsapp and chat with Sarah' -> multi-turn chat until 'done'."""
        resp1 = self.manager.process_turn("open whatsapp and chat with Sarah")
        self.assertEqual(resp1.state, DialogState.AWAITING_MESSAGE)
        self.assertEqual(self.mock_adapter.active_chat, "Sarah Connor")

        resp2 = self.manager.process_turn("Hey there")
        self.assertEqual(resp2.state, DialogState.AWAITING_CONFIRMATION)

        resp3 = self.manager.process_turn("Send it")
        self.assertEqual(resp3.state, DialogState.AWAITING_MESSAGE)
        self.assertIn("What else would you like to say", resp3.spoken_text)

        resp4 = self.manager.process_turn("Are we meeting at 5?")
        self.assertEqual(resp4.state, DialogState.AWAITING_CONFIRMATION)

        resp5 = self.manager.process_turn("Yes")
        self.assertEqual(resp5.state, DialogState.AWAITING_MESSAGE)
        self.assertEqual(
            self.mock_adapter.sent_messages,
            [("Sarah Connor", "Hey there"), ("Sarah Connor", "Are we meeting at 5?")],
        )

        resp6 = self.manager.process_turn("done")
        self.assertEqual(resp6.state, DialogState.IDLE)
        self.assertTrue(resp6.is_complete)


if __name__ == "__main__":
    unittest.main()
