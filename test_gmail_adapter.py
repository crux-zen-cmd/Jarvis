"""
Unit and Integration Tests for JARVIS Email Automation & Gmail Platform Adapter
Verifies:
- open Gmail
- draft email
- recipient resolution
- subject generation
- body extraction
- confirmation prompt & flow
- send execution
- verification enforcement
- cancellation
- file attachments (locator, attachment, security)
- security sanitization (no passwords, tokens, cookies, OTPs)
"""

import os
import shutil
import tempfile
import unittest

from engine.actions.types import ActionPlan, ActionStep, RiskLevel, ActionResult
from engine.actions.planner import ActionPlanner
from engine.actions.registry import ActionRegistry, SendEmailTool, AttachFileTool
from engine.actions.conversation import ConversationManager, DialogState
from engine.actions.config import ActionConfig
from engine.platforms.gmail import (
    GmailAdapter,
    MockGmailAdapter,
    get_gmail_adapter,
    set_gmail_adapter,
    reset_gmail_adapter,
    generate_email_subject,
    locate_requested_file,
    sanitize_secret_output,
)


class TestGmailAdapterCore(unittest.TestCase):
    """Tests for the GmailAdapter and MockGmailAdapter methods."""

    def setUp(self):
        self.mock_adapter = MockGmailAdapter()
        set_gmail_adapter(self.mock_adapter)
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        reset_gmail_adapter()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_open_gmail(self):
        """Test opening Gmail."""
        self.assertFalse(self.mock_adapter.is_opened)
        ok = self.mock_adapter.open()
        self.assertTrue(ok)
        self.assertTrue(self.mock_adapter.is_opened)

    def test_recipient_resolution_exact_and_partial(self):
        """Test recipient resolution with exact matches, partial matches, and raw emails."""
        # Exact match
        ok, emails, msg = self.mock_adapter.search_contact("professor sharma")
        self.assertTrue(ok)
        self.assertEqual(emails, ["prof.sharma@university.edu"])

        # Partial match
        ok, emails, msg = self.mock_adapter.search_contact("john")
        self.assertTrue(ok)
        self.assertEqual(emails, ["john.doe@example.com"])

        # Direct email address
        ok, emails, msg = self.mock_adapter.search_contact("alice@custom.org")
        self.assertTrue(ok)
        self.assertEqual(emails, ["alice@custom.org"])

        # Multiple ambiguous matches
        custom = {
            "rahul patil": "rahul.patil@test.com",
            "rahul sharma": "rahul.sharma@test.com",
        }
        ok, emails, msg = self.mock_adapter.search_contact("rahul", custom_contacts=custom)
        self.assertFalse(ok)
        self.assertEqual(len(emails), 2)
        self.assertIn("rahul.patil@test.com", emails)

    def test_compose_setters(self):
        """Test compose and field setters."""
        self.mock_adapter.compose(to="test@example.com", subject="Test", body="Hello")
        self.assertEqual(self.mock_adapter.current_draft["to"], "test@example.com")
        self.assertEqual(self.mock_adapter.current_draft["subject"], "Test")
        self.assertEqual(self.mock_adapter.current_draft["body"], "Hello")

        self.mock_adapter.set_recipient("new@example.com")
        self.assertEqual(self.mock_adapter.current_draft["to"], "new@example.com")

        self.mock_adapter.set_subject("Updated Subject")
        self.assertEqual(self.mock_adapter.current_draft["subject"], "Updated Subject")

        self.mock_adapter.set_body("Updated Body")
        self.assertEqual(self.mock_adapter.current_draft["body"], "Updated Body")

    def test_attachment_handling_and_security(self):
        """Test attaching valid files and rejecting sensitive/missing files."""
        # Create a valid test file
        valid_file = os.path.join(self.temp_dir, "report.pdf")
        with open(valid_file, "w") as f:
            f.write("report content")

        self.mock_adapter.compose()
        ok, msg = self.mock_adapter.attach_file(valid_file)
        self.assertTrue(ok)
        self.assertIn(os.path.abspath(valid_file), self.mock_adapter.current_draft["attachments"])

        # Non-existent file
        ok, msg = self.mock_adapter.attach_file("non_existent_file.pdf")
        self.assertFalse(ok)
        self.assertIn("does not exist", msg)

        # Security check: attempt to attach .env
        env_file = os.path.join(self.temp_dir, ".env")
        with open(env_file, "w") as f:
            f.write("SECRET_KEY=12345")
        ok, msg = self.mock_adapter.attach_file(env_file)
        self.assertFalse(ok)
        self.assertIn("Security check", msg)

    def test_send_and_verification_success(self):
        """Test email sending and automatic verification."""
        self.mock_adapter.compose(to="prof.sharma@university.edu", subject="Assignment", body="Submitting tomorrow")
        ok, msg = self.mock_adapter.send(verify=True)
        self.assertTrue(ok)
        self.assertIn("verified", msg.lower())
        self.assertEqual(len(self.mock_adapter.sent_history), 1)
        self.assertEqual(self.mock_adapter.sent_history[0]["to"], "prof.sharma@university.edu")

    def test_verification_failure_never_claims_success(self):
        """Test that if verification fails, send reports failure."""
        self.mock_adapter.compose(to="prof.sharma@university.edu", subject="Assignment", body="Submitting tomorrow")
        self.mock_adapter.should_fail_verification = True
        ok, msg = self.mock_adapter.send(verify=True)
        self.assertFalse(ok)
        self.assertIn("verification failure", msg.lower())

    def test_send_failure(self):
        """Test simulated transmission failure."""
        self.mock_adapter.compose(to="prof.sharma@university.edu", subject="Assignment", body="Submitting tomorrow")
        self.mock_adapter.should_fail_send = True
        ok, msg = self.mock_adapter.send(verify=True)
        self.assertFalse(ok)
        self.assertIn("network connection lost", msg.lower())


class TestFileLocatorAndSubjectGenerator(unittest.TestCase):
    """Tests for file locator and intelligent subject generation."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_locate_requested_file(self):
        """Test finding resume and report files by natural language keywords."""
        resume_file = os.path.join(self.temp_dir, "My_Resume.pdf")
        report_file = os.path.join(self.temp_dir, "Q3_Report.docx")
        with open(resume_file, "w") as f:
            f.write("resume content")
        with open(report_file, "w") as f:
            f.write("report content")

        found_resume = locate_requested_file("resume", base_dirs=[self.temp_dir])
        self.assertIsNotNone(found_resume)
        self.assertTrue(found_resume.endswith("My_Resume.pdf"))

        found_report = locate_requested_file("the latest report", base_dirs=[self.temp_dir])
        self.assertIsNotNone(found_report)
        self.assertTrue(found_report.endswith("Q3_Report.docx"))

    def test_generate_email_subject(self):
        """Test intelligent subject generation across contexts."""
        self.assertEqual(generate_email_subject(body="I'll submit the assignment tomorrow"), "Assignment Submission")
        self.assertEqual(generate_email_subject(body="I'll be late for the meeting"), "Running Late")
        self.assertEqual(generate_email_subject(command="send my resume to hr"), "Resume Submission")
        self.assertEqual(generate_email_subject(command="send the latest report to my professor"), "Latest Report")
        self.assertEqual(generate_email_subject(body="Here is the invoice for recent work"), "Invoice Details")


class TestEmailNaturalLanguagePlanner(unittest.TestCase):
    """Tests for ActionPlanner email command parsing."""

    def setUp(self):
        self.planner = ActionPlanner()

    def test_command_email_professor_sharma(self):
        """Test 'Jarvis, email Professor Sharma that I'll submit the assignment tomorrow.'"""
        plan = self.planner.plan("Jarvis, email Professor Sharma that I'll submit the assignment tomorrow.")
        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.platform, "gmail")
        self.assertEqual(plan.recipient, "Professor Sharma")
        self.assertEqual(plan.subject, "Assignment Submission")
        self.assertIn("submit the assignment tomorrow", plan.body)
        self.assertTrue(plan.requires_confirmation)

    def test_command_send_email_to_john(self):
        """Test 'Send an email to John saying I'll be late.'"""
        plan = self.planner.plan("Send an email to John saying I'll be late.")
        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.recipient, "John")
        self.assertEqual(plan.subject, "Running Late")
        self.assertEqual(plan.body, "I'll be late")
        self.assertTrue(plan.requires_confirmation)

    def test_command_open_gmail(self):
        """Test 'Open Gmail.'"""
        plan = self.planner.plan("Open Gmail.")
        self.assertEqual(plan.intent, "open_application")
        self.assertEqual(plan.application, "Gmail")
        self.assertFalse(plan.requires_confirmation)

    def test_command_draft_email_to_hr(self):
        """Test 'Draft an email to HR.'"""
        plan = self.planner.plan("Draft an email to HR.")
        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.recipient, "HR")
        self.assertTrue(plan.metadata.get("incomplete"))

    def test_command_send_latest_report(self):
        """Test 'Send the latest report to my professor.'"""
        plan = self.planner.plan("Send the latest report to my professor.")
        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.recipient, "My Professor")
        self.assertEqual(plan.subject, "Latest Report")
        self.assertTrue(len(plan.attachments) > 0)
        self.assertTrue(plan.requires_confirmation)

    def test_command_send_resume_to_hr(self):
        """Test 'Send my resume to HR.'"""
        plan = self.planner.plan("Send my resume to HR.")
        self.assertEqual(plan.intent, "send_email")
        self.assertEqual(plan.recipient, "HR")
        self.assertEqual(plan.subject, "Resume Submission")
        self.assertTrue(len(plan.attachments) > 0)
        self.assertTrue(plan.requires_confirmation)


class TestEmailConversationAndConfirmationFlow(unittest.TestCase):
    """Tests for multi-turn email dialogues, confirmation, sending, and cancellation."""

    def setUp(self):
        self.mock_adapter = MockGmailAdapter()
        set_gmail_adapter(self.mock_adapter)
        self.manager = ConversationManager()

    def tearDown(self):
        reset_gmail_adapter()

    def test_complete_email_flow_with_confirmation(self):
        """
        User: 'Jarvis, email Professor Sharma that I'll submit the assignment tomorrow.'
        JARVIS: Prepares email and asks confirmation.
        User: 'Yes.'
        JARVIS: Sends email and reports completion.
        """
        resp = self.manager.process_turn("Jarvis, email Professor Sharma that I'll submit the assignment tomorrow.")
        self.assertEqual(resp.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("Assignment Submission", resp.status_text)
        self.assertIn("Should I send it?", resp.status_text)

        # Confirm send
        confirm_resp = self.manager.process_turn("Yes")
        self.assertTrue(confirm_resp.is_complete)
        self.assertEqual(confirm_resp.state, DialogState.IDLE)
        self.assertIn("email was sent to professor sharma", confirm_resp.spoken_text.lower())
        self.assertEqual(len(self.mock_adapter.sent_history), 1)
        self.assertEqual(self.mock_adapter.sent_history[0]["to"], "prof.sharma@university.edu")

    def test_email_cancellation(self):
        """
        User: 'Send an email to John saying I'll be late.'
        JARVIS: Asks confirmation.
        User: 'No, cancel.'
        JARVIS: Cancels without sending.
        """
        resp = self.manager.process_turn("Send an email to John saying I'll be late.")
        self.assertEqual(resp.state, DialogState.AWAITING_CONFIRMATION)

        cancel_resp = self.manager.process_turn("Cancel")
        self.assertTrue(cancel_resp.cancelled)
        self.assertEqual(cancel_resp.state, DialogState.IDLE)
        self.assertIn("cancelled", cancel_resp.spoken_text.lower())
        self.assertEqual(len(self.mock_adapter.sent_history), 0)

    def test_draft_email_multi_turn_flow(self):
        """
        User: 'Draft an email to HR.'
        JARVIS: 'What should the email to HR say?'
        User: 'I would like to apply for the position.'
        JARVIS: Formats email, generates subject, asks confirmation.
        User: 'Send it.'
        JARVIS: Sends email.
        """
        resp1 = self.manager.process_turn("Draft an email to HR.")
        self.assertEqual(resp1.state, DialogState.AWAITING_MESSAGE)
        self.assertIn("What should the email to HR say?", resp1.spoken_text)

        resp2 = self.manager.process_turn("I would like to apply for the position.")
        self.assertEqual(resp2.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("HR", resp2.status_text)
        self.assertIn("Subject:", resp2.status_text)
        self.assertIn("Should I send it?", resp2.status_text)

        resp3 = self.manager.process_turn("Send it")
        self.assertTrue(resp3.is_complete)
        self.assertEqual(len(self.mock_adapter.sent_history), 1)
        self.assertEqual(self.mock_adapter.sent_history[0]["to"], "hr@company.com")

    def test_attachment_confirmation_formatting(self):
        """
        User: 'Send my resume to HR.'
        Confirmation prompt must list the attachment and subject.
        """
        resp = self.manager.process_turn("Send my resume to HR.")
        self.assertEqual(resp.state, DialogState.AWAITING_CONFIRMATION)
        self.assertIn("Attachment:", resp.status_text)
        self.assertIn("Resume Submission", resp.status_text)
        self.assertIn("Should I send it?", resp.status_text)


class TestSecuritySanitization(unittest.TestCase):
    """Test security constraints: masking passwords, tokens, cookies, OTPs."""

    def test_sanitize_secret_output(self):
        raw_error = "Authentication failed with password: my_super_secret_pass! and token=abc123xyz"
        clean = sanitize_secret_output(raw_error)
        self.assertNotIn("my_super_secret_pass!", clean)
        self.assertNotIn("abc123xyz", clean)
        self.assertIn("password=***", clean)
        self.assertIn("token=***", clean)

        otp_str = "Your verification OTP is 482910 for login."
        clean_otp = sanitize_secret_output(otp_str)
        self.assertNotIn("482910", clean_otp)
        self.assertIn("******", clean_otp)


if __name__ == "__main__":
    unittest.main()
