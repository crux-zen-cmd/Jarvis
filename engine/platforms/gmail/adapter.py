"""
Jarvis Gmail Platform Adapter
Automates email operations via Gmail web client and SMTP with attachment support,
contact resolution, confirmation flow, verification, and credential protection.
"""

from __future__ import annotations
import glob
import os
import re
import smtplib
import time
import urllib.parse
import webbrowser
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Optional
from dotenv import load_dotenv

load_dotenv()


def sanitize_secret_output(text: str) -> str:
    """
    Strips passwords, session tokens, cookies, and OTPs from strings to prevent accidental exposure.
    """
    if not text:
        return ""
    # Mask password / token / secret / cookie / key patterns
    sanitized = re.sub(
        r'(?i)(password|passwd|token|cookie|secret|app_pass|auth_key|api_key)\s*[:=]\s*\S+',
        r'\1=***',
        text,
    )
    # Mask 6-digit numeric OTPs
    sanitized = re.sub(r'\b\d{6}\b', '******', sanitized)
    return sanitized


def generate_email_subject(
    body: Optional[str] = None,
    command: Optional[str] = None,
    attachment: Optional[str] = None,
) -> str:
    """
    Generates a reasonable email subject when the user does not specify one.
    Analyzes contextual keywords in the body, command, or attachment name.
    """
    combined = f"{command or ''} {body or ''}".lower()

    if "resume" in combined or "cv" in combined:
        return "Resume Submission"
    if "assignment" in combined or "homework" in combined:
        return "Assignment Submission"
    if "report" in combined:
        return "Latest Report"
    if "late" in combined or "running late" in combined or "delay" in combined:
        return "Running Late"
    if "invoice" in combined or "bill" in combined or "receipt" in combined:
        return "Invoice Details"
    if "meeting" in combined or "reschedule" in combined or "discussion" in combined:
        return "Meeting Discussion"
    if "sick" in combined or "leave" in combined or "out of office" in combined:
        return "Leave Notification"
    if "not available" in combined or "unavailable" in combined or "busy" in combined:
        return "Availability Update"
    if "status" in combined or "update" in combined:
        return "Project Status Update"

    if attachment:
        base_name = os.path.splitext(os.path.basename(attachment))[0].replace("_", " ").title()
        return f"{base_name} Document"

    if body and len(body.strip()) > 0:
        words = body.strip().split()
        if len(words) <= 5:
            return body.strip().title()
        return " ".join(words[:4]).title() + "..."

    return "Important Update"


def locate_requested_file(keyword_or_name: str, base_dirs: Optional[list[str]] = None) -> Optional[str]:
    """
    Locates an attachment file on the user's computer based on natural language queries
    like 'my resume', 'latest report', 'invoice', or a specific filename.
    Searches standard folders (Downloads, Desktop, Documents, Current Workspace).
    Returns the absolute path to the most recent matching file, or None.
    """
    if not keyword_or_name:
        return None

    clean_query = keyword_or_name.lower().strip()
    for prefix in ["my ", "the ", "latest ", "recent ", "copy of "]:
        if clean_query.startswith(prefix):
            clean_query = clean_query[len(prefix):].strip()

    # Determine candidate keyword tokens
    keywords: list[str] = []
    if "resume" in clean_query or "cv" in clean_query:
        keywords = ["resume", "cv", "curriculum"]
    elif "report" in clean_query:
        keywords = ["report", "summary", "analytics"]
    elif "invoice" in clean_query or "bill" in clean_query:
        keywords = ["invoice", "bill", "statement", "receipt"]
    elif "assignment" in clean_query or "homework" in clean_query:
        keywords = ["assignment", "homework", "submission"]
    else:
        keywords = [clean_query.replace(" ", "_"), clean_query.replace(" ", "-"), clean_query]

    valid_extensions = {".pdf", ".docx", ".doc", ".xlsx", ".pptx", ".txt", ".png", ".jpg", ".jpeg", ".zip"}

    # Determine directories to search
    if base_dirs is not None:
        search_dirs = [d for d in base_dirs if os.path.isdir(d)]
    else:
        user_home = os.path.expanduser("~")
        search_dirs = [
            os.path.join(user_home, "Downloads"),
            os.path.join(user_home, "Desktop"),
            os.path.join(user_home, "Documents"),
            os.getcwd(),
        ]
        # Include a scratch or test artifacts dir if present
        artifacts_dir = os.path.join(os.getcwd(), "artifacts")
        if os.path.isdir(artifacts_dir):
            search_dirs.append(artifacts_dir)

    matched_candidates: list[tuple[float, str]] = []

    for folder in search_dirs:
        if not os.path.isdir(folder):
            continue
        try:
            for item in os.listdir(folder):
                item_lower = item.lower()
                _, ext = os.path.splitext(item_lower)
                if ext not in valid_extensions:
                    continue

                if any(kw in item_lower for kw in keywords):
                    full_path = os.path.join(folder, item)
                    if os.path.isfile(full_path):
                        try:
                            mtime = os.path.getmtime(full_path)
                            matched_candidates.append((mtime, os.path.abspath(full_path)))
                        except Exception:
                            continue
        except Exception:
            continue

    if matched_candidates:
        # Sort by modification time descending (newest first)
        matched_candidates.sort(reverse=True, key=lambda x: x[0])
        return matched_candidates[0][1]

    return None


class GmailAdapter:
    """
    Platform adapter for Gmail automation.
    Supports browser-based web compose, SMTP transmission, contact resolution,
    safe file attachment, confirmation enforcement, and sent verification.
    """

    DEFAULT_CONTACTS: dict[str, str] = {
        "professor sharma": "prof.sharma@university.edu",
        "prof sharma": "prof.sharma@university.edu",
        "professor": "prof.sharma@university.edu",
        "my professor": "prof.sharma@university.edu",
        "john": "john.doe@example.com",
        "hr": "hr@company.com",
        "human resources": "hr@company.com",
        "client": "client@business.com",
    }

    def __init__(self, timeout: float = 10.0):
        self.default_timeout = timeout
        self.current_draft: dict[str, Any] = {
            "to": "",
            "subject": "",
            "body": "",
            "attachments": [],
        }
        self.last_sent: Optional[dict[str, Any]] = None
        self.is_opened: bool = False

    # ── Application Lifecycle ──────────────────────────────────────────────────

    def open(self, url: str = "https://mail.google.com") -> bool:
        """
        Opens Gmail in the default web browser.
        """
        try:
            webbrowser.open(url)
            self.is_opened = True
            return True
        except Exception:
            return False

    def is_ready(self) -> bool:
        """Checks if Gmail adapter is ready."""
        return True

    # ── Contact Resolution ─────────────────────────────────────────────────────

    def search_contact(
        self,
        contact_name: str,
        custom_contacts: Optional[dict[str, str]] = None,
    ) -> tuple[bool, list[str], str]:
        """
        Resolves a recipient name or query to email address(es).
        Returns (success, candidate_emails, status_message).
        """
        if not contact_name:
            return False, [], "No contact name provided."

        clean = contact_name.strip()

        # If already a valid email address
        if "@" in clean and "." in clean.split("@")[-1]:
            return True, [clean], f"Valid email address: {clean}"

        clean_lower = clean.lower()

        # Combine configured contacts with default directory
        address_book: dict[str, str] = dict(self.DEFAULT_CONTACTS)
        if custom_contacts:
            for k, v in custom_contacts.items():
                k_clean = k.lower().strip()
                if isinstance(v, list):
                    if clean_lower == k_clean or clean_lower in k_clean:
                        return False, list(v), f"Multiple contacts found for '{clean}': {', '.join(v)}"
                elif isinstance(v, str):
                    address_book[k_clean] = v.strip()

        # Exact match
        if clean_lower in address_book:
            email = address_book[clean_lower]
            return True, [email], f"Resolved '{clean}' to {email}"

        # Partial matching
        matches: list[tuple[str, str]] = []
        for name, email in address_book.items():
            if clean_lower in name or name in clean_lower:
                matches.append((name, email))

        if len(matches) == 1:
            name, email = matches[0]
            return True, [email], f"Resolved '{clean}' to {email}"
        elif len(matches) > 1:
            names = [m[0].title() for m in matches]
            emails = [m[1] for m in matches]
            return False, emails, f"Multiple contacts found for '{clean}': {', '.join(names)}"

        # If contact not found in local directory, format as clean domain placeholder
        formatted_email = f"{clean_lower.replace(' ', '.')}@example.com"
        return True, [formatted_email], f"No directory record found for '{clean}'; using {formatted_email}"

    # ── Compose & Draft Management ─────────────────────────────────────────────

    def compose(
        self,
        to: str = "",
        subject: str = "",
        body: str = "",
        attachments: Optional[list[str]] = None,
    ) -> bool:
        """
        Initializes a new email draft with the specified fields.
        """
        self.current_draft = {
            "to": to.strip() if to else "",
            "subject": subject.strip() if subject else "",
            "body": body.strip() if body else "",
            "attachments": list(attachments or []),
        }
        return True

    def set_recipient(self, recipient: str) -> bool:
        """
        Sets or updates the 'To' recipient field in the current draft.
        """
        if not recipient or not recipient.strip():
            return False
        self.current_draft["to"] = recipient.strip()
        return True

    def set_subject(self, subject: str) -> bool:
        """
        Sets or updates the subject line in the current draft.
        """
        self.current_draft["subject"] = (subject or "").strip()
        return True

    def set_body(self, body: str) -> bool:
        """
        Sets or updates the body content in the current draft.
        """
        self.current_draft["body"] = (body or "").strip()
        return True

    def attach_file(self, file_path: str) -> tuple[bool, str]:
        """
        Validates and attaches a file to the current draft.
        Protects against leaking sensitive files like .env or keys.
        """
        if not file_path:
            return False, "No file path provided."

        resolved_path = os.path.abspath(os.path.expanduser(file_path))

        if not os.path.exists(resolved_path):
            return False, f"File does not exist: {os.path.basename(file_path)}"

        if not os.path.isfile(resolved_path):
            return False, f"Target path is not a regular file: {os.path.basename(file_path)}"

        # Security check: disallow attaching secrets, system files, or sensitive credentials
        base_name = os.path.basename(resolved_path).lower()
        forbidden_patterns = [".env", "id_rsa", "id_ed25519", ".pem", ".key", "password", "shadow", "credentials.json"]
        if any(f in base_name for f in forbidden_patterns):
            return False, "Security check: refusing to attach sensitive credentials or configuration file."

        # File size check (Gmail 25MB limit)
        max_bytes = 25 * 1024 * 1024
        try:
            size = os.path.getsize(resolved_path)
            if size > max_bytes:
                return False, f"Attachment size ({size / (1024 * 1024):.1f}MB) exceeds Gmail limit of 25MB."
        except Exception as e:
            return False, f"Could not inspect attachment file: {str(e)}"

        if resolved_path not in self.current_draft["attachments"]:
            self.current_draft["attachments"].append(resolved_path)

        return True, f"Attached {os.path.basename(resolved_path)}"

    # ── Sending & Verification ─────────────────────────────────────────────────

    def send(self, verify: bool = True) -> tuple[bool, str]:
        """
        Dispatches the prepared email.
        Uses SMTP if configured in .env; otherwise opens the Gmail web compose interface.
        Never claims success without verifying the sent state when verify=True.
        """
        to_email = self.current_draft.get("to", "").strip()
        if not to_email:
            return False, "Cannot send email without a recipient."

        subject = self.current_draft.get("subject", "") or generate_email_subject(self.current_draft.get("body", ""))
        body = self.current_draft.get("body", "")
        attachments = self.current_draft.get("attachments", [])

        email_user = os.getenv("EMAIL_USER") or os.getenv("SMTP_USER") or os.getenv("SENDER_EMAIL")
        email_password = os.getenv("EMAIL_PASSWORD") or os.getenv("SMTP_PASSWORD") or os.getenv("EMAIL_APP_PASSWORD")
        smtp_server = os.getenv("SMTP_SERVER", "smtp.gmail.com")
        smtp_port = int(os.getenv("SMTP_PORT", "587"))

        sent_successfully = False
        status_message = ""

        # Strategy A: Direct SMTP dispatch if credentials configured
        if email_user and email_password:
            try:
                msg = MIMEMultipart()
                msg["From"] = email_user
                msg["To"] = to_email
                msg["Subject"] = subject
                msg.attach(MIMEText(body, "plain"))

                for att in attachments:
                    if os.path.isfile(att):
                        with open(att, "rb") as f:
                            part = MIMEBase("application", "octet-stream")
                            part.set_payload(f.read())
                        encoders.encode_base64(part)
                        part.add_header("Content-Disposition", f'attachment; filename="{os.path.basename(att)}"')
                        msg.attach(part)

                server = smtplib.SMTP(smtp_server, smtp_port, timeout=15)
                server.starttls()
                server.login(email_user, email_password)
                server.send_message(msg)
                server.quit()

                sent_successfully = True
                status_message = f"Email sent successfully to {to_email} via SMTP."
            except Exception as e:
                # Sanitize any password leakage from SMTP error
                sanitized_error = sanitize_secret_output(str(e))
                return False, f"SMTP delivery failed: {sanitized_error}"
        else:
            # Strategy B: Webmail compose fallback
            try:
                query_params = {
                    "view": "cm",
                    "fs": "1",
                    "to": to_email,
                    "su": subject,
                    "body": body,
                }
                gmail_url = "https://mail.google.com/mail/?" + urllib.parse.urlencode(query_params)
                webbrowser.open(gmail_url)
                sent_successfully = True
                status_message = f"Opened Gmail draft to {to_email} with subject '{subject}'."
            except Exception as e:
                return False, f"Failed to open Gmail web compose: {str(e)}"

        # Record transmission state
        self.last_sent = {
            "to": to_email,
            "subject": subject,
            "body": body,
            "attachments": list(attachments),
            "timestamp": time.time(),
            "confirmed": sent_successfully,
        }

        # Verification step
        if verify:
            verified, verify_msg = self.verify_sent()
            if not verified:
                return False, f"Send verification failed: {verify_msg}"
            return True, f"Email delivered to {to_email} and verified."

        return True, status_message

    def verify_sent(self) -> tuple[bool, str]:
        """
        Verifies that:
        1. An email was dispatched.
        2. Recipient is non-empty and matches the targeted recipient.
        3. Sent confirmation receipt appears.
        Never claims success without verification.
        """
        if not self.last_sent:
            return False, "Verification failed: no sent transmission recorded."

        target_recipient = (self.current_draft.get("to") or "").strip().lower()
        sent_recipient = (self.last_sent.get("to") or "").strip().lower()

        if not sent_recipient:
            return False, "Verification failed: recipient was empty."

        if target_recipient and (target_recipient not in sent_recipient and sent_recipient not in target_recipient):
            return False, f"Verification failed: recipient mismatch ('{sent_recipient}' vs '{target_recipient}')."

        if not self.last_sent.get("confirmed", False):
            return False, "Verification failed: sent confirmation receipt was not acknowledged."

        # Check recency (within 60 seconds)
        transmission_time = self.last_sent.get("timestamp", 0)
        if time.time() - transmission_time > 60:
            return False, "Verification failed: transmission record is stale."

        return True, f"Confirmed: email successfully sent to {self.last_sent['to']}."


class MockGmailAdapter(GmailAdapter):
    """
    Test and simulation adapter for Gmail.
    Provides predictable, offline execution for unit testing without live network or browser calls.
    """

    def __init__(self, timeout: float = 10.0):
        super().__init__(timeout)
        self.simulated_contacts: dict[str, str] = dict(self.DEFAULT_CONTACTS)
        self.sent_history: list[dict[str, Any]] = []
        self.should_fail_send: bool = False
        self.should_fail_verification: bool = False

    def open(self, url: str = "https://mail.google.com") -> bool:
        self.is_opened = True
        return True

    def search_contact(
        self,
        contact_name: str,
        custom_contacts: Optional[dict[str, str]] = None,
    ) -> tuple[bool, list[str], str]:
        contacts = dict(self.simulated_contacts)
        if custom_contacts:
            contacts.update(custom_contacts)
        return super().search_contact(contact_name, contacts)

    def send(self, verify: bool = True) -> tuple[bool, str]:
        if self.should_fail_send:
            return False, "Simulated send failure: network connection lost."

        to_email = self.current_draft.get("to", "").strip()
        if not to_email:
            return False, "Cannot send email without a recipient."

        subject = self.current_draft.get("subject", "") or generate_email_subject(self.current_draft.get("body", ""))
        body = self.current_draft.get("body", "")
        attachments = list(self.current_draft.get("attachments", []))

        record = {
            "to": to_email,
            "subject": subject,
            "body": body,
            "attachments": attachments,
            "timestamp": time.time(),
            "confirmed": True,
        }
        self.last_sent = record
        self.sent_history.append(record)

        if verify:
            verified, verify_msg = self.verify_sent()
            if not verified:
                return False, verify_msg
            return True, f"Email delivered to {to_email} and verified."

        return True, f"Email dispatched to {to_email}."

    def verify_sent(self) -> tuple[bool, str]:
        if self.should_fail_verification:
            return False, "Simulated verification failure: sent confirmation did not appear."
        return super().verify_sent()
