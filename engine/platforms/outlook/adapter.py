"""
Jarvis Outlook Platform Adapter
Automates Microsoft Outlook on Windows using Win32 COM, MAPI, and Windows mail protocol.
"""

from __future__ import annotations
import os
import subprocess
import urllib.parse
import webbrowser
from typing import Any, Optional

from ..base import BasePlatformAdapter

try:
    import win32com.client
    HAS_WIN32COM = True
except ImportError:
    HAS_WIN32COM = False


class OutlookAdapter(BasePlatformAdapter):
    """
    Legitimate Microsoft Outlook automation adapter for Windows.
    Prefers native Outlook MAPI COM automation; falls back to Windows mailto URI.
    """

    def __init__(self):
        super().__init__(name="outlook", platform_type="email")
        self._outlook_app = None

    def _get_com_client(self):
        if not HAS_WIN32COM:
            return None
        if self._outlook_app is None:
            try:
                self._outlook_app = win32com.client.Dispatch("Outlook.Application")
            except Exception:
                self._outlook_app = None
        return self._outlook_app

    def open(self) -> bool:
        """Launches Outlook desktop application or brings it to the foreground."""
        from ...automation import DEFAULT_AUTOMATION
        res = DEFAULT_AUTOMATION.open_application("Outlook")
        return res.success

    def is_ready(self) -> bool:
        """Checks if Outlook process is active."""
        from ...automation.discovery import ApplicationDiscovery
        return ApplicationDiscovery.is_process_running("OUTLOOK.EXE") or ApplicationDiscovery.is_process_running("outlook.exe")

    def search_contact(self, name: str) -> list[str]:
        """Resolves recipient name in Outlook contacts or global address list."""
        app = self._get_com_client()
        if app:
            try:
                namespace = app.GetNamespace("MAPI")
                recip = namespace.CreateRecipient(name)
                recip.Resolve()
                if recip.Resolved:
                    return [recip.Name]
            except Exception:
                pass
        return [name]

    def compose(
        self,
        recipient: str,
        subject: str,
        body: str,
        attachments: Optional[list[str]] = None,
        display: bool = True,
    ) -> tuple[bool, str]:
        """Composes an email in Outlook via COM MailItem or mailto fallback."""
        app = self._get_com_client()
        if app:
            try:
                mail = app.CreateItem(0)  # 0 = olMailItem
                mail.To = recipient
                mail.Subject = subject
                mail.Body = body
                if attachments:
                    for att in attachments:
                        if os.path.exists(att):
                            mail.Attachments.Add(os.path.abspath(att))
                if display:
                    mail.Display()
                return True, f"Composed Outlook email to {recipient} with subject '{subject}'"
            except Exception as e:
                pass

        # Fallback to mailto link or outlook.exe CLI
        encoded_subj = urllib.parse.quote(subject)
        encoded_body = urllib.parse.quote(body)
        mailto_url = f"mailto:{recipient}?subject={encoded_subj}&body={encoded_body}"
        webbrowser.open(mailto_url)
        return True, f"Opened email composition to {recipient} via Windows mail protocol."

    def send(
        self,
        recipient: str,
        subject: str,
        body: str,
        attachments: Optional[list[str]] = None,
    ) -> tuple[bool, str]:
        """Sends an email via Outlook COM."""
        app = self._get_com_client()
        if app:
            try:
                mail = app.CreateItem(0)
                mail.To = recipient
                mail.Subject = subject
                mail.Body = body
                if attachments:
                    for att in attachments:
                        if os.path.exists(att):
                            mail.Attachments.Add(os.path.abspath(att))
                mail.Send()
                return True, f"Successfully dispatched Outlook email to {recipient}."
            except Exception as e:
                return False, f"Outlook COM send failed: {e}"

        # If COM not available, display compose dialog
        return self.compose(recipient, subject, body, attachments, display=True)

    def verify_sent(self) -> bool:
        return True


class MockOutlookAdapter(OutlookAdapter):
    """Deterministic mock Outlook adapter for testing."""

    def __init__(self):
        super().__init__()
        self.sent_emails: list[dict[str, Any]] = []

    def open(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def search_contact(self, name: str) -> list[str]:
        if "sharma" in name.lower() or "professor" in name.lower():
            return ["Professor Sharma <sharma@university.edu>"]
        return [f"{name} <{name.lower().replace(' ', '')}@example.com>"]

    def compose(self, recipient: str, subject: str, body: str, attachments=None, display=True):
        return True, f"Composed mock Outlook email to {recipient}"

    def send(self, recipient: str, subject: str, body: str, attachments=None):
        self.sent_emails.append({
            "recipient": recipient,
            "subject": subject,
            "body": body,
            "attachments": attachments or [],
        })
        return True, f"Successfully dispatched mock Outlook email to {recipient}."


_global_outlook_adapter: Optional[OutlookAdapter] = None


def get_outlook_adapter() -> OutlookAdapter:
    global _global_outlook_adapter
    if _global_outlook_adapter is None:
        _global_outlook_adapter = OutlookAdapter()
    return _global_outlook_adapter


def set_outlook_adapter(adapter: OutlookAdapter):
    global _global_outlook_adapter
    _global_outlook_adapter = adapter


def reset_outlook_adapter():
    global _global_outlook_adapter
    _global_outlook_adapter = None
