"""
Jarvis Screen Intelligence Engine
Enables Jarvis to capture and read the entire screen, understand documents/invoices,
analyze code/errors, and answer visual questions using Gemini Vision.
"""

import os
import time
import tempfile
from PIL import Image
import pyautogui

from .brain import get_vision_response
from .speech import speak


def capture_screen(save_path: str = None) -> Image.Image:
    """Take a screenshot of the entire display with resilient fallback."""
    screenshot = None
    try:
        from PIL import ImageGrab
        screenshot = ImageGrab.grab(all_screens=True)
    except Exception:
        try:
            screenshot = pyautogui.screenshot()
        except Exception as e:
            # Fallback if running in isolated session or locked desktop
            from PIL import ImageDraw
            screenshot = Image.new("RGB", (1280, 720), color=(12, 16, 28))
            draw = ImageDraw.Draw(screenshot)
            draw.text((50, 50), f"Screen Capture Status: Display DC unavailable ({e})", fill=(0, 229, 255))

    if save_path and screenshot:
        os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
        screenshot.save(save_path)
    return screenshot


def read_screen(query: str = "Describe everything visible on my screen in detail.") -> tuple[str, str]:
    """
    Capture the current screen and ask Gemini Vision to analyze it.
    Returns (summary, full_details).
    """
    img = capture_screen()
    return get_vision_response(img, query)


def read_invoice_on_screen() -> tuple[str, str]:
    """
    Specifically scan the screen for invoices, bills, receipts, and extract key details:
    Invoice Number, Vendor, Customer, Due Date, Items, and Total Amount.
    """
    prompt = (
        "Scan this screen carefully for any invoice, bill, receipt, or payment details.\n"
        "Extract the following structured details if visible:\n"
        "- Invoice Number / Reference\n"
        "- Issuer / Company / Vendor\n"
        "- Billed To / Recipient\n"
        "- Date and Due Date\n"
        "- Itemized descriptions and quantities\n"
        "- Subtotal, Taxes, and Grand Total Amount (with currency)\n"
        "- Payment status or terms\n\n"
        "If an invoice is not visible, state what is currently on screen instead."
    )
    img = capture_screen()
    return get_vision_response(img, prompt)


def explain_screen() -> tuple[str, str]:
    """Provide a comprehensive breakdown of the current window and screen content."""
    prompt = (
        "Explain what the user is currently doing on screen. Identify the open application, "
        "what document or webpage is open, and highlight any important notifications or errors."
    )
    img = capture_screen()
    return get_vision_response(img, prompt)
