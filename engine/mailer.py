"""
Jarvis Email & Invoice Dispatch Engine
Supports sending emails via SMTP (Gmail/Outlook/Custom) or instant browser webmail,
with automatic invoice search, AI email drafting, and attachment handling.
"""

import os
import glob
import smtplib
import urllib.parse
import webbrowser
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from dotenv import load_dotenv

from .brain import get_ai_response

load_dotenv()

# SMTP Configuration from .env
EMAIL_USER = os.getenv("EMAIL_USER") or os.getenv("SMTP_USER") or os.getenv("SENDER_EMAIL")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD") or os.getenv("SMTP_PASSWORD") or os.getenv("EMAIL_APP_PASSWORD")
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))


def find_recent_invoice() -> str | None:
    """
    Search typical folders (Downloads, Desktop, Documents) for recent invoice files.
    Returns the path to the most recent invoice file or None.
    """
    user_home = os.path.expanduser("~")
    search_dirs = [
        os.path.join(user_home, "Downloads"),
        os.path.join(user_home, "Desktop"),
        os.path.join(user_home, "Documents"),
        os.getcwd(),
    ]

    candidate_files = []
    keywords = ["invoice", "bill", "receipt", "statement"]
    extensions = [".pdf", ".png", ".jpg", ".jpeg", ".xlsx", ".docx"]

    for folder in search_dirs:
        if not os.path.isdir(folder):
            continue
        try:
            for item in os.listdir(folder):
                lower_name = item.lower()
                if any(k in lower_name for k in keywords) and any(lower_name.endswith(ext) for ext in extensions):
                    full_path = os.path.join(folder, item)
                    if os.path.isfile(full_path):
                        candidate_files.append((os.path.getmtime(full_path), full_path))
        except Exception:
            continue

    if candidate_files:
        candidate_files.sort(reverse=True, key=lambda x: x[0])
        return candidate_files[0][1]
    return None


def draft_invoice_email(recipient: str = "Client", invoice_info: str = None) -> tuple[str, str]:
    """
    Use Gemini AI to craft a professional, polite invoice email.
    Returns (subject, body).
    """
    info_prompt = f" Details: {invoice_info}" if invoice_info else " Requesting payment for recent rendered services/products."
    prompt = (
        f"Compose a formal, polite invoice email to {recipient}.{info_prompt}\n"
        "Return the output in this format:\n"
        "Subject: [Professional subject line]\n"
        "Body: [Complete email body including greeting, payment summary, due date reminder, thank you, and sign-off]\n"
    )

    summary, full_response = get_ai_response(prompt)
    subject = "Invoice for Recent Services - Payment Details"
    body = full_response

    if "Subject:" in full_response and "Body:" in full_response:
        try:
            subject = full_response.split("Subject:")[1].split("Body:")[0].strip()
            body = full_response.split("Body:")[1].strip()
        except Exception:
            pass
    elif "Subject:" in full_response:
        subject = full_response.split("Subject:")[1].split("\n")[0].strip()

    return subject, body


def send_email_smtp(to_email: str, subject: str, body: str, attachment_path: str = None) -> tuple[bool, str]:
    """
    Send email via SMTP using credentials in .env.
    """
    if not EMAIL_USER or not EMAIL_PASSWORD:
        return False, "SMTP credentials (EMAIL_USER / EMAIL_PASSWORD) not configured in .env."

    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_USER
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        if attachment_path and os.path.isfile(attachment_path):
            with open(attachment_path, "rb") as f:
                part = MIMEBase("application", "octet-stream")
                part.set_payload(f.read())
            encoders.encode_base64(part)
            filename = os.path.basename(attachment_path)
            part.add_header("Content-Disposition", f'attachment; filename="{filename}"')
            msg.attach(part)

        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15)
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True, f"Email sent successfully to {to_email} via SMTP."
    except Exception as e:
        return False, f"SMTP delivery failed: {str(e)}"


def open_email_web(to_email: str, subject: str, body: str) -> bool:
    """
    Opens Gmail Compose directly in the user's browser with pre-filled recipient, subject, and body.
    Zero-configuration fallback that works seamlessly.
    """
    try:
        query_params = {
            "view": "cm",
            "fs": "1",
            "to": to_email or "",
            "su": subject or "Invoice Details",
            "body": body or "",
        }
        gmail_url = "https://mail.google.com/mail/?" + urllib.parse.urlencode(query_params)
        webbrowser.open(gmail_url)
        return True
    except Exception:
        # Fallback to mailto protocol
        try:
            mailto = f"mailto:{to_email}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
            webbrowser.open(mailto)
            return True
        except Exception:
            return False


def dispatch_invoice_email(to_email: str, recipient_name: str = "Client", invoice_info: str = None, attachment_path: str = None) -> tuple[bool, str]:
    """
    Drafts and delivers an invoice email. Tries SMTP first; falls back to opening Gmail compose.
    """
    # Look for local invoice attachment if not specified
    if not attachment_path:
        attachment_path = find_recent_invoice()

    subject, body = draft_invoice_email(recipient_name or to_email, invoice_info)

    # If SMTP is configured, attempt direct send
    if EMAIL_USER and EMAIL_PASSWORD:
        success, msg = send_email_smtp(to_email, subject, body, attachment_path)
        if success:
            attach_msg = f" with attached file {os.path.basename(attachment_path)}" if attachment_path else ""
            return True, f"Invoice email sent to {to_email}{attach_msg}."

    # Otherwise open pre-populated Gmail compose window
    opened = open_email_web(to_email, subject, body)
    if opened:
        attach_msg = f" (Invoice found at {attachment_path})" if attachment_path else ""
        return True, f"Opened Gmail draft to {to_email} with invoice subject and body{attach_msg}."

    return False, "Unable to send email or open webmail."
