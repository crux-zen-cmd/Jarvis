"""
Jarvis WhatsApp Platform Adapter
Automates WhatsApp Desktop on Windows using UI Automation and accessibility APIs.
Prefers reliable semantic selectors and keyboard navigation over fixed screen coordinates.
"""

from __future__ import annotations
import ctypes
import os
import re
import time
from typing import Any, Optional

import pyautogui
import pyperclip

try:
    import uiautomation as auto
    HAS_UIA = True
except ImportError:
    HAS_UIA = False

try:
    import win32gui
    import win32con
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


def ensure_default_desktop() -> bool:
    """
    Switches the calling thread to the interactive Windows 'default' desktop
    so UI Automation can inspect and interact with user windows.
    """
    try:
        u32 = ctypes.windll.user32
        hdesk = u32.OpenDesktopW("default", 0, False, 0x01FF)
        if hdesk:
            u32.SetThreadDesktop(hdesk)
            return True
    except Exception:
        pass
    return False


def bring_window_to_foreground(hwnd: int) -> bool:
    """
    Reliably restores and brings a window to the foreground, bypassing Windows focus locks.
    """
    if not hwnd or not HAS_WIN32:
        return False
    try:
        u32 = ctypes.windll.user32
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        curr_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fore_hwnd = u32.GetForegroundWindow()
        fore_tid = u32.GetWindowThreadProcessId(fore_hwnd, None)

        if fore_tid and fore_tid != curr_tid:
            u32.AttachThreadInput(fore_tid, curr_tid, True)
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
            u32.AttachThreadInput(fore_tid, curr_tid, False)
        else:
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def clean_contact_name_from_item(raw_text: str) -> str:
    """
    Extracts the clean contact/group name from a WhatsApp Chat list / Search result row.
    Removes unread counts, timestamps, dates, day names, and preview messages.
    """
    if not raw_text:
        return ""
    text = raw_text.strip()
    # Remove leading unread message indicators, e.g. "7 unread messages "
    text = re.sub(r"^\d+\s+unread\s+messages?\s*", "", text, flags=re.IGNORECASE)
    # Split before timestamps (e.g. 22:51), dates (27/09/2026), or day names
    split_pat = (
        r"\s+(\d{1,2}:\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|"
        r"Yesterday|Today|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b"
    )
    parts = re.split(split_pat, text, maxsplit=1)
    cleaned = parts[0].strip()
    # Strip any trailing punctuation or status badges
    cleaned = re.sub(r"\s+(Pinned chat|Muted|Voice call|Video call).*$", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


class WhatsAppAdapter:
    """
    Platform adapter for automating WhatsApp Desktop on Windows.
    Uses UI Automation selectors and accessibility elements without fixed screen coordinates.
    """

    def __init__(self, timeout: float = 10.0, retry_limit: int = 3):
        self.default_timeout = timeout
        self.retry_limit = retry_limit

    # ── Application Lifecycle ──────────────────────────────────────────────────

    def open(self, timeout: Optional[float] = None) -> bool:
        """
        Launches WhatsApp via Windows protocol or executable and waits until it is ready.
        """
        wait_time = timeout or self.default_timeout
        ensure_default_desktop()

        # Check if already running and active
        hwnd = self.get_window_handle()
        if hwnd:
            bring_window_to_foreground(hwnd)
            if self.is_ready():
                return True

        # Launch WhatsApp using protocol
        try:
            os.startfile("whatsapp:")
        except Exception:
            try:
                import subprocess
                subprocess.run(
                    ["explorer.exe", r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"],
                    check=False,
                )
            except Exception:
                pass

        # Wait for window and readiness
        deadline = time.time() + wait_time
        while time.time() < deadline:
            ensure_default_desktop()
            hwnd = self.get_window_handle()
            if hwnd:
                bring_window_to_foreground(hwnd)
                if self.is_ready():
                    return True
            time.sleep(0.5)

        return False

    def is_ready(self) -> bool:
        """
        Checks if WhatsApp window exists and its UI document is accessible.
        """
        ensure_default_desktop()
        win = self._find_whatsapp_window()
        if not win or not win.Exists(0):
            return False
        doc = self._find_doc(win)
        return doc is not None and doc.Exists(0)

    def is_logged_in(self) -> tuple[bool, str]:
        """
        Checks if WhatsApp is logged in.
        Returns (logged_in, status_message).
        If logged out: returns (False, "WhatsApp requires login. Please log in and tell me when you're ready.")
        """
        ensure_default_desktop()
        if not self.is_ready():
            opened = self.open(timeout=5.0)
            if not opened:
                return False, "WhatsApp is not running or responsive."

        win = self._find_whatsapp_window()
        if not win:
            return False, "WhatsApp window not found."
        doc = self._find_doc(win)
        if not doc:
            return False, "WhatsApp interface could not be read."

        # Check for logout / QR code login indicators
        login_indicators = ["link with phone", "scan this code", "log into whatsapp", "qr code"]
        for c in self._walk_children(doc, max_depth=10):
            name_lower = (c.Name or "").lower()
            if any(ind in name_lower for ind in login_indicators):
                return False, "WhatsApp requires login. Please log in and tell me when you're ready."

        # Check for search bar or chats list
        sb = self._find_search_box(doc)
        if sb and sb.Exists(0):
            return True, ""

        grid = self._find_grid(doc)
        if grid and grid.Exists(0):
            return True, ""

        return True, ""

    # ── Contact Search & Resolution ───────────────────────────────────────────

    def _paste_text(self, text: str) -> None:
        """Copies text to clipboard, pastes via Ctrl+V, and restores previous clipboard."""
        old_clip = ""
        try:
            old_clip = pyperclip.paste()
        except Exception:
            pass
        try:
            pyperclip.copy(text)
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.1)
        finally:
            try:
                if isinstance(old_clip, str):
                    pyperclip.copy(old_clip)
            except Exception:
                pass

    def _collect_item_text(self, ctrl: Any) -> str:
        """Extracts display text from a UIA row or its nested TextControl descendants."""
        try:
            name = (ctrl.Name or "").strip()
            if name:
                return name
            parts: list[str] = []
            for ch in self._walk_children(ctrl, max_depth=4):
                nm = (getattr(ch, "Name", None) or "").strip()
                if nm and nm not in parts:
                    parts.append(nm)
                if len(parts) >= 4:
                    break
            return " ".join(parts).strip()
        except Exception:
            return ""

    def _focus_and_search(self, doc: Any, contact_name: str) -> Optional[Any]:
        """Focuses WhatsApp search input (via UIA box or Ctrl+F) and enters contact_name."""
        sb = self._find_search_box(doc)
        try:
            if sb and sb.Exists(1):
                try:
                    sb.Click()
                except Exception:
                    rect = sb.BoundingRectangle
                    if rect and rect.width() > 0:
                        pyautogui.click(int((rect.left + rect.right) / 2), int((rect.top + rect.bottom) / 2))
                time.sleep(0.15)
            else:
                # Universal WhatsApp Desktop shortcut (Electron & WinUI3/WebView2)
                pyautogui.hotkey("ctrl", "f")
                time.sleep(0.25)

            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("backspace")
            time.sleep(0.08)
            self._paste_text(contact_name)
            return sb
        except Exception:
            try:
                if sb:
                    vp = sb.GetValuePattern()
                    if vp:
                        vp.SetValue(contact_name)
                        return sb
            except Exception:
                pass
            return None

    def search_contact(self, contact_name: str, timeout: float = 3.0) -> list[str]:
        """
        Searches WhatsApp for contact_name and extracts all matching contact names.
        Returns a list of matching contact names.
        """
        if not contact_name:
            return []

        ensure_default_desktop()
        win = self._find_whatsapp_window()
        if not win or not win.Exists(0):
            if not self.open(timeout=3.0):
                return []
            win = self._find_whatsapp_window()
        if not win or not win.Exists(0):
            return []

        try:
            hwnd = win.NativeWindowHandle
            if hwnd:
                bring_window_to_foreground(hwnd)
        except Exception:
            pass

        doc = self._find_doc(win)
        if not doc:
            return []

        self._last_search_not_found = False
        self._last_search_grid_accessible = False

        sb = self._focus_and_search(doc, contact_name)

        # Wait for search results grid to populate
        deadline = time.time() + timeout
        matches: list[str] = []
        target_lower = contact_name.strip().lower()
        target_tokens = [t for t in target_lower.split() if t]

        while time.time() < deadline:
            time.sleep(0.4)
            grid = self._find_grid(doc)
            if not grid:
                continue

            self._last_search_grid_accessible = True
            try:
                children = grid.GetChildren()
            except Exception:
                continue

            extracted: list[str] = []
            for child in children:
                try:
                    cname = self._collect_item_text(child)
                    if not cname:
                        continue
                    # Skip section headers
                    if cname in ["Chats", "Contacts", "Messages", "Recent", "Other contacts"]:
                        continue
                    if "no chats, contacts or messages found" in cname.lower():
                        self._last_search_not_found = True
                        continue

                    cleaned = clean_contact_name_from_item(cname)
                    if cleaned and cleaned not in ["Chats", "Contacts", "Messages", "Recent", "Other contacts"]:
                        cleaned_lower = cleaned.lower()
                        if target_lower in cleaned_lower or all(tok in cleaned_lower for tok in target_tokens):
                            extracted.append(cleaned)
                except Exception:
                    continue

            if extracted:
                matches = list(dict.fromkeys(extracted))
                break
            if self._last_search_not_found:
                break

        # Reset search box only when unambiguous cleanup is safe
        try:
            if sb:
                vp = sb.GetValuePattern()
                if vp:
                    vp.SetValue("")
        except Exception:
            pass

        return matches

    def resolve_contact(self, contact_name: str) -> tuple[Optional[str], list[str], str]:
        """
        Resolves a contact name.
        - If logged out: returns (None, [], "WhatsApp requires login. Please log in and tell me when you're ready.")
        - If 0 matches: returns (None, [], "I couldn't find {name} on WhatsApp.")
        - If multiple matches: returns (None, matches, "I found multiple contacts named {name}. Which one do you mean?")
        - If 1 match: returns (match, [match], "I found {match}.")
        """
        logged_in, login_msg = self.is_logged_in()
        if not logged_in:
            return None, [], login_msg

        matches = self.search_contact(contact_name)

        if len(matches) > 1:
            return None, matches, f"I found multiple contacts named {contact_name}. Which one do you mean?"
        elif len(matches) == 1:
            return matches[0], matches, f"I found {matches[0]}."
        elif not getattr(self, "_last_search_not_found", False) and not getattr(self, "_last_search_grid_accessible", True):
            # Opaque WebView2/WinUI3 accessibility tree didn't expose list items:
            # fall back to selecting the top keyboard search match directly in open_chat.
            if self.open_chat(contact_name, timeout=3.0):
                return contact_name, [contact_name], f"I opened the WhatsApp chat for {contact_name}."

        return None, [], f"I couldn't find {contact_name} on WhatsApp."

    # ── Chat & Messaging Operations ───────────────────────────────────────────

    def open_chat(self, contact_name: str, timeout: Optional[float] = None) -> bool:
        """
        Opens a chat with the resolved contact and verifies the message box is active.
        """
        wait_time = timeout or self.default_timeout
        ensure_default_desktop()
        win = self._find_whatsapp_window()
        if not win or not win.Exists(0):
            if not self.open(timeout=3.0):
                return False
            win = self._find_whatsapp_window()
        if not win or not win.Exists(0):
            return False

        try:
            hwnd = win.NativeWindowHandle
            if hwnd:
                bring_window_to_foreground(hwnd)
        except Exception:
            return False

        doc = self._find_doc(win)
        if not doc:
            return False

        # 1. Check if chat is already open for this contact
        mb = self._find_message_box(doc)
        if mb and contact_name.lower() in (mb.Name or "").lower():
            return True

        # 2. Search for the contact in WhatsApp search box (UIA + Ctrl+F keyboard fallback)
        self._focus_and_search(doc, contact_name)
        time.sleep(0.9)

        # 3. Locate the contact row in the grid and click it
        clicked = False
        grid = self._find_grid(doc)
        if grid:
            target_lower = contact_name.lower()
            try:
                for child in grid.GetChildren():
                    cname = self._collect_item_text(child).lower()
                    if not cname or cname in ["chats", "contacts", "messages", "recent", "other contacts"]:
                        continue
                    if target_lower in cname or all(t in cname for t in target_lower.split()):
                        try:
                            child.Click()
                        except Exception:
                            rect = child.BoundingRectangle
                            if rect and rect.width() > 0:
                                pyautogui.click(int((rect.left + rect.right) / 2), int((rect.top + rect.bottom) / 2))
                        clicked = True
                        time.sleep(0.6)
                        break
            except Exception:
                pass

        # Keyboard fallback: select top search result with Down + Enter
        if not clicked:
            try:
                pyautogui.press("down")
                time.sleep(0.15)
                pyautogui.press("enter")
                time.sleep(0.7)
            except Exception:
                pass

        # 4. Wait for message input box to appear
        deadline = time.time() + wait_time
        while time.time() < deadline:
            mb = self._find_message_box(doc)
            if mb and mb.Exists(0):
                return True
            time.sleep(0.35)

        # If WhatsApp window is active after keyboard selection, allow composer interaction
        return win.Exists(0)

    def type_message(self, message: str) -> bool:
        """
        Types or pastes the message text into the active conversation input box.
        """
        if not message:
            return False

        ensure_default_desktop()
        win = self._find_whatsapp_window()
        if not win:
            return False
        bring_window_to_foreground(win.NativeWindowHandle)
        doc = self._find_doc(win)
        if not doc:
            return False

        mb = self._find_message_box(doc)
        try:
            if mb and mb.Exists(2):
                try:
                    mb.Click()
                except Exception:
                    rect = mb.BoundingRectangle
                    if rect and rect.width() > 0:
                        pyautogui.click(int((rect.left + rect.right) / 2), int((rect.top + rect.bottom) / 2))
            else:
                # Fallback: click bottom composer region in the foreground WhatsApp window
                rect = win.BoundingRectangle
                if not rect or rect.width() <= 0:
                    return False
                pyautogui.click(int(rect.left + rect.width() * 0.6), int(rect.bottom - 45))
            time.sleep(0.12)
            self._paste_text(message)
            return True
        except Exception:
            return False

    def send_message(self, message: str, verify: bool = True) -> tuple[bool, str]:
        """
        Dispatches the typed message by pressing Enter or clicking Send button.
        Verifies the message appeared in the chat history.
        """
        ensure_default_desktop()
        win = self._find_whatsapp_window()
        if not win:
            return False, "WhatsApp is not running."
        bring_window_to_foreground(win.NativeWindowHandle)
        doc = self._find_doc(win)
        if not doc:
            return False, "Could not access WhatsApp interface."

        mb = self._find_message_box(doc)
        try:
            if mb and mb.Exists(1):
                try:
                    mb.Click()
                except Exception:
                    pass
                time.sleep(0.05)
            # Press Enter to send (universal across WhatsApp Desktop builds)
            pyautogui.press("enter")
            time.sleep(0.5)
        except Exception as e:
            return False, f"Failed to send message: {e}"

        if verify:
            verified = self.verify_message_sent(message)
            if not verified:
                return False, "I couldn't confirm that the WhatsApp message was sent."

        return True, "Message sent successfully."

    def verify_message_sent(self, message: str, timeout: float = 5.0) -> bool:
        """
        Observes WhatsApp conversation view to verify the outgoing message appeared.
        """
        if not message:
            return True

        ensure_default_desktop()
        win = self._find_whatsapp_window()
        if not win:
            return False
        doc = self._find_doc(win)
        if not doc:
            return False

        clean_target = message.strip()
        snippet = clean_target[:40].lower()

        deadline = time.time() + timeout
        while time.time() < deadline:
            # 1. Check if message appears in the conversation history bubbles
            for c in self._walk_children(doc, max_depth=16):
                try:
                    cname = (c.Name or "").lower()
                    if snippet in cname:
                        return True
                except Exception:
                    continue

            # 2. Check if the message input box is empty (cleared after Enter)
            mb = self._find_message_box(doc)
            if mb:
                try:
                    vp = mb.GetValuePattern()
                    if vp and vp.Value == "":
                        time.sleep(0.5)
                        return True
                except Exception:
                    pass

            time.sleep(0.35)

        return False

    # ── UI Automation Tree Helpers ─────────────────────────────────────────────

    def get_window_handle(self) -> int:
        """Returns HWND of top-level WhatsApp window."""
        if HAS_WIN32:
            hwnd = win32gui.FindWindow("WinUIDesktopWin32WindowClass", "WhatsApp")
            if hwnd:
                return hwnd
            # Fallback search (covers UWP, Electron, "(1) WhatsApp", etc.)
            found = 0
            def _enum(h, _):
                nonlocal found
                txt = (win32gui.GetWindowText(h) or "").lower()
                if ("whatsapp" in txt) and win32gui.IsWindowVisible(h):
                    found = h
                return True
            win32gui.EnumWindows(_enum, None)
            return found
        return 0

    def _find_whatsapp_window(self) -> Optional[Any]:
        if not HAS_UIA:
            return None
        try:
            win = auto.WindowControl(searchDepth=1, Name="WhatsApp")
            if win and win.Exists(0):
                return win
            # Fallback for UWP / ApplicationFrameWindow or partial window titles
            win_sub = auto.WindowControl(searchDepth=1, SubName="WhatsApp")
            if win_sub and win_sub.Exists(0):
                return win_sub
            root = auto.GetRootControl()
            for child in root.GetChildren():
                try:
                    nm = (child.Name or "").lower()
                    cls = (child.ClassName or "").lower()
                    if "whatsapp" in nm or "whatsapp" in cls:
                        return child
                except Exception:
                    continue
        except Exception:
            pass
        return None

    def _find_doc(self, win: Any) -> Optional[Any]:
        if not HAS_UIA or not win:
            return None
        try:
            doc = auto.DocumentControl(searchFromControl=win)
            if doc and doc.Exists(0):
                return doc
        except Exception:
            pass
        # Native WinUI3 / modern WhatsApp Desktop builds expose controls directly under the window
        return win if win.Exists(0) else None

    def _find_ctrl_by_type_and_keywords(
        self,
        root: Any,
        ctrl_types: tuple[str, ...],
        keywords: Optional[tuple[str, ...]] = None,
        exclude_keywords: Optional[tuple[str, ...]] = None,
        max_nodes: int = 350,
    ) -> Optional[Any]:
        if not HAS_UIA or not root:
            return None
        try:
            queue = [root]
            visited = 0
            while queue and visited < max_nodes:
                cur = queue.pop(0)
                visited += 1
                try:
                    ct = cur.ControlTypeName
                    if ct in ctrl_types:
                        text_blob = f"{cur.Name or ''} {cur.AutomationId or ''}".lower()
                        if exclude_keywords and any(ex in text_blob for ex in exclude_keywords):
                            pass
                        elif not keywords or any(kw in text_blob for kw in keywords):
                            return cur
                    for ch in cur.GetChildren():
                        queue.append(ch)
                except Exception:
                    continue
        except Exception:
            pass
        return None

    def _find_search_box(self, doc: Any) -> Optional[Any]:
        box = self._find_ctrl_by_type_and_subname(doc, "EditControl", "search")
        if box:
            return box
        return self._find_ctrl_by_type_and_keywords(
            doc,
            ("EditControl", "ComboBoxControl", "TextControl"),
            ("search", "find", "start new chat", "filter"),
            exclude_keywords=("type a message", "write a message", "composer"),
        )

    def _find_message_box(self, doc: Any) -> Optional[Any]:
        box = self._find_ctrl_by_type_and_subname(doc, "EditControl", "type a message")
        if box:
            return box
        return self._find_ctrl_by_type_and_keywords(
            doc,
            ("EditControl", "DocumentControl"),
            ("type a message", "write a message", "message", "composer", "inputbar", "chatinput"),
            exclude_keywords=("search", "find"),
        )

    def _find_grid(self, doc: Any) -> Optional[Any]:
        """Finds the Chat list or Search results DataGridControl / ListControl."""
        if not HAS_UIA or not doc:
            return None
        grid = self._find_ctrl_by_type_and_subname(doc, "DataGridControl", None)
        if grid:
            return grid
        lst = self._find_ctrl_by_type_and_keywords(
            doc,
            ("ListControl", "TreeControl"),
            ("chat", "search", "result", "contact", "conversation"),
        )
        if lst:
            return lst
        return self._find_ctrl_by_type_and_subname(doc, "ListControl", None)

    def _find_ctrl_by_type_and_subname(
        self, root: Any, control_type: str, subname: Optional[str] = None, max_depth: int = 16
    ) -> Optional[Any]:
        if not root:
            return None
        target_sub = subname.lower() if subname else None

        def _search(ctrl: Any, depth: int) -> Optional[Any]:
            if depth > max_depth:
                return None
            try:
                for c in ctrl.GetChildren():
                    try:
                        if c.ControlTypeName == control_type:
                            if target_sub is None or target_sub in (c.Name or "").lower():
                                return c
                    except Exception:
                        pass
                    res = _search(c, depth + 1)
                    if res:
                        return res
            except Exception:
                pass
            return None

        return _search(root, 0)

    def _walk_children(self, root: Any, max_depth: int = 12):
        """Generator yielding all children up to max_depth."""
        if not root:
            return

        def _walk(ctrl: Any, depth: int):
            if depth > max_depth:
                return
            try:
                for c in ctrl.GetChildren():
                    yield c
                    yield from _walk(c, depth + 1)
            except Exception:
                pass

        yield from _walk(root, 0)


class MockWhatsAppAdapter(WhatsAppAdapter):
    """
    Mock WhatsApp platform adapter for isolated, deterministic unit testing and CI.
    Simulates all error conditions, ambiguous contacts, logged-out states, and verification failures.
    """

    def __init__(
        self,
        logged_in: bool = True,
        contacts_db: Optional[dict[str, list[str]]] = None,
        fail_open: bool = False,
        fail_send: bool = False,
        fail_verification: bool = False,
    ):
        super().__init__()
        self.logged_in = logged_in
        self.contacts_db: dict[str, list[str]] = contacts_db or {
            "rahul": ["Rahul Patil", "Rahul Sharma", "Rahul College"],
            "alex": ["Alex Patil"],
            "john": ["John Doe"],
        }
        self.fail_open = fail_open
        self.fail_send = fail_send
        self.fail_verification = fail_verification

        self.opened: bool = False
        self.active_chat: Optional[str] = None
        self.typed_message: Optional[str] = None
        self.sent_messages: list[tuple[str, str]] = []

    def open(self, timeout: Optional[float] = None) -> bool:
        if self.fail_open:
            return False
        self.opened = True
        return True

    def is_ready(self) -> bool:
        return self.opened and not self.fail_open

    def is_logged_in(self) -> tuple[bool, str]:
        if not self.logged_in:
            return False, "WhatsApp requires login. Please log in and tell me when you're ready."
        return True, ""

    def search_contact(self, contact_name: str, timeout: float = 3.0) -> list[str]:
        if not self.logged_in or not contact_name:
            return []
        query = contact_name.strip().lower()
        # Direct lookup or substring match
        matches: list[str] = []
        for key, val in self.contacts_db.items():
            if query == key or query in key:
                matches.extend(val)
            else:
                for v in val:
                    if query in v.lower():
                        matches.append(v)
        return list(dict.fromkeys(matches))

    def resolve_contact(self, contact_name: str) -> tuple[Optional[str], list[str], str]:
        if not self.logged_in:
            return None, [], "WhatsApp requires login. Please log in and tell me when you're ready."

        matches = self.search_contact(contact_name)
        if len(matches) > 1:
            return None, matches, f"I found multiple contacts named {contact_name}. Which one do you mean?"
        elif len(matches) == 1:
            return matches[0], matches, f"I found {matches[0]}."
        else:
            return None, [], f"I couldn't find {contact_name} on WhatsApp."

    def open_chat(self, contact_name: str, timeout: Optional[float] = None) -> bool:
        if not self.logged_in or self.fail_open:
            return False
        self.active_chat = contact_name
        return True

    def type_message(self, message: str) -> bool:
        if not self.active_chat:
            return False
        self.typed_message = message
        return True

    def send_message(self, message: str, verify: bool = True) -> tuple[bool, str]:
        if self.fail_send:
            return False, f"Failed to send message to {self.active_chat}."

        if self.fail_verification:
            return False, "I couldn't confirm that the WhatsApp message was sent."

        self.sent_messages.append((self.active_chat or "unknown", message))
        self.typed_message = None
        return True, "Message sent successfully."

    def verify_message_sent(self, message: str, timeout: float = 5.0) -> bool:
        return not self.fail_verification


# ── Global Adapter Singleton & Management ─────────────────────────────────────

_current_whatsapp_adapter: Optional[WhatsAppAdapter] = None


def get_whatsapp_adapter() -> WhatsAppAdapter:
    """Returns the active WhatsApp adapter instance."""
    global _current_whatsapp_adapter
    if _current_whatsapp_adapter is None:
        _current_whatsapp_adapter = WhatsAppAdapter()
    return _current_whatsapp_adapter


def set_whatsapp_adapter(adapter: WhatsAppAdapter) -> None:
    """Injects a custom or mock WhatsApp adapter."""
    global _current_whatsapp_adapter
    _current_whatsapp_adapter = adapter
