"""
Jarvis Conversation Memory Engine
Provides persistent multi-session conversation history, long-term user facts,
and conversational context for LLM multi-turn interactions.
"""

from __future__ import annotations
import os
import json
import time
import datetime
import threading
import re
from typing import Any, Optional


DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DEFAULT_MEMORY_FILE = os.path.join(DEFAULT_DATA_DIR, "memory.json")


class ConversationMemory:
    """
    Manages short-term conversation context and persistent long-term memory across sessions.
    Stores data in JSON format for zero external dependencies and maximum reliability.
    """

    def __init__(self, memory_file: Optional[str] = None):
        self.memory_file = memory_file or os.getenv("JARVIS_MEMORY_FILE") or DEFAULT_MEMORY_FILE
        self._lock = threading.RLock()
        self.data_dir = os.path.dirname(self.memory_file)

        # In-memory structures
        self.version = "1.0"
        self.sessions: list[dict[str, Any]] = []
        self.current_session: dict[str, Any] = {}
        self.facts: dict[str, str] = {}
        self.notes: list[str] = []

        # Live cross-turn chat context (paths/contacts resolved in recent tool calls)
        self.last_found_files: list[str] = []
        self.last_found_folders: list[str] = []
        self.last_contact: Optional[str] = None
        self.last_app: Optional[str] = None

        self.load()
        self.start_new_session()

    # ── Persistence ───────────────────────────────────────────────────────────

    def load(self) -> bool:
        """Load conversation history and facts from disk."""
        with self._lock:
            try:
                os.makedirs(self.data_dir, exist_ok=True)
                if not os.path.exists(self.memory_file):
                    self.sessions = []
                    self.facts = {}
                    self.notes = []
                    return True

                with open(self.memory_file, "r", encoding="utf-8") as f:
                    data = json.load(f)

                self.version = data.get("version", "1.0")
                raw_sessions = data.get("sessions", [])
                # Preserve all sessions that have recorded turns, removing clutter
                self.sessions = [s for s in raw_sessions if s.get("turns")]
                self.facts = data.get("facts", {})
                self.notes = data.get("notes", [])
                return True
            except Exception as e:
                print(f"[Jarvis-Memory] Warning: Failed to load memory file ({e}). Starting clean.")
                self.sessions = []
                self.facts = {}
                self.notes = []
                return False

    def save(self) -> bool:
        """Safely write conversation history and facts to disk atomically."""
        with self._lock:
            try:
                os.makedirs(self.data_dir, exist_ok=True)
                payload = {
                    "version": self.version,
                    "last_updated": datetime.datetime.now().isoformat(),
                    "facts": self.facts,
                    "notes": self.notes,
                    "sessions": self.sessions,
                }
                temp_file = f"{self.memory_file}.tmp_{os.getpid()}"
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)

                # Atomic replacement on Windows / POSIX
                if os.path.exists(self.memory_file):
                    os.replace(temp_file, self.memory_file)
                else:
                    os.rename(temp_file, self.memory_file)
                return True
            except Exception as e:
                print(f"[Jarvis-Memory] Error: Failed to save memory: {e}")
                return False

    # ── Session Management ────────────────────────────────────────────────────

    def start_new_session(self) -> str:
        """Start a new session on startup or reuse existing empty session."""
        with self._lock:
            # If the latest session is empty, reuse it rather than creating a ghost session
            if self.sessions and not self.sessions[-1].get("turns"):
                self.current_session = self.sessions[-1]
                return self.current_session["session_id"]

            session_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            self.current_session = {
                "session_id": session_id,
                "started_at": datetime.datetime.now().isoformat(),
                "ended_at": None,
                "turns": [],
            }
            self.sessions.append(self.current_session)

            # Limit total saved sessions with turns to the most recent 50
            if len(self.sessions) > 50:
                self.sessions = self.sessions[-50:]

        self.save()
        return session_id

    # ── Turn Management ───────────────────────────────────────────────────────

    def add_turn(
        self,
        user_message: str,
        assistant_full: str,
        summary: str = "",
        provider: str = "gemini",
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """
        Record a conversation turn between the user and Jarvis.
        Automatically updates end timestamp and auto-saves to disk.
        """
        u = user_message.strip()
        a = assistant_full.strip()
        s = summary.strip() or a[:120]

        turn = {
            "timestamp": datetime.datetime.now().isoformat(),
            "user": u,
            "assistant": a,
            "summary": s,
            "provider": provider,
            "metadata": metadata or {},
        }

        with self._lock:
            self.current_session["turns"].append(turn)
            self.current_session["ended_at"] = datetime.datetime.now().isoformat()
            self._auto_extract_facts(u)

        self.save()
        return turn

    def _auto_extract_facts(self, user_text: str) -> None:
        """Simple heuristic extraction of persistent facts from natural speech."""
        text = user_text.strip()
        lower = text.lower()

        # Name extraction: "my name is [Name]" or "i am called [Name]"
        m_name = re.search(r"\bmy name is ([a-zA-Z]+)\b", lower)
        if m_name:
            self.facts["user_name"] = m_name.group(1).capitalize()

        # Favorite extraction: "my favorite [X] is [Y]"
        m_fav = re.search(r"\bmy favou?rite (\w+) is ([^\.\,\!]+)", lower)
        if m_fav:
            k = m_fav.group(1).strip()
            v = m_fav.group(2).strip()
            self.facts[f"favorite_{k}"] = v

        # Occupation / role: "i am an? [X]" (e.g. software engineer, student)
        m_occ = re.search(r"\bi am an? ([a-zA-Z\s]+?)(?: at | for | and |\.|,|$)", lower)
        if m_occ:
            role = m_occ.group(1).strip()
            if len(role.split()) <= 4 and role not in ("here", "listening", "fine", "ready", "good", "happy"):
                self.facts["occupation"] = role.capitalize()

    # ── History Queries ───────────────────────────────────────────────────────

    def get_recent_turns(self, limit: int = 10, include_previous_sessions: bool = True) -> list[dict[str, Any]]:
        """
        Retrieve up to *limit* turns in chronological order.
        If include_previous_sessions is True and current session has fewer than *limit* turns,
        it automatically walks backwards into earlier sessions to ensure continuity.
        """
        with self._lock:
            all_turns: list[dict[str, Any]] = []

            if not include_previous_sessions:
                all_turns = list(self.current_session.get("turns", []))
            else:
                # Collect from all sessions in order
                for s in self.sessions:
                    all_turns.extend(s.get("turns", []))

            return all_turns[-limit:] if limit > 0 else all_turns

    def get_previous_session(self) -> Optional[dict[str, Any]]:
        """
        Return the most recent completed previous session with recorded turns.
        """
        with self._lock:
            # Look backwards from the second to last session
            for s in reversed(self.sessions[:-1]):
                if s.get("turns"):
                    return s
            return None

    def get_previous_session_summary(self, max_turns: int = 5) -> str:
        """
        Return a natural text recap of what was discussed in the previous session.
        """
        prev = self.get_previous_session()
        if not prev or not prev.get("turns"):
            # Check if there are turns in the current session
            current_turns = self.current_session.get("turns", [])
            if len(current_turns) > 1:
                # Summarize earlier turns of the current session
                turns = current_turns[:-1][-max_turns:]
                lines = []
                for t in turns:
                    lines.append(f"• You asked: \"{t.get('user', '')}\" — Jarvis replied: \"{t.get('summary', '')}\"")
                return "Earlier in our current conversation:\n" + "\n".join(lines)
            return "We have no recorded previous conversations yet sir. This is our first interaction."

        turns = prev.get("turns", [])[-max_turns:]
        started_str = prev.get("started_at", "")
        time_info = ""
        try:
            dt = datetime.datetime.fromisoformat(started_str)
            time_info = dt.strftime("on %B %d at %I:%M %p")
        except Exception:
            time_info = started_str

        lines = [f"In our previous session ({time_info}):"]
        for t in turns:
            lines.append(f"• You asked: \"{t.get('user', '')}\" — Jarvis replied: \"{t.get('summary', '')}\"")

        return "\n".join(lines)

    def get_history_text(self, limit: int = 6) -> str:
        """Return formatted plain-text dialogue history."""
        turns = self.get_recent_turns(limit=limit)
        if not turns:
            return ""

        lines = ["[Previous Conversation History]:"]
        for t in self._clean_turns_for_llm(turns):
            lines.append(f"User: {t.get('user', '')}")
            lines.append(f"Jarvis: {t.get('summary', '') or t.get('assistant', '')[:100]}")
        lines.append("[End of Conversation History]")
        return "\n".join(lines)

    def set_context(
        self,
        files: Optional[list[str]] = None,
        folders: Optional[list[str]] = None,
        contact: Optional[str] = None,
        app: Optional[str] = None,
    ) -> None:
        """Store concrete paths, contacts, or apps resolved in the latest turn."""
        with self._lock:
            if files:
                self.last_found_files = [p for p in files if p]
            if folders:
                self.last_found_folders = [p for p in folders if p]
            if contact:
                self.last_contact = contact
            if app:
                self.last_app = app

    def resolve_last_path(self, prefer_folder: bool = False) -> Optional[str]:
        """Return the most recently referenced existing file or folder path from chat history."""
        with self._lock:
            candidates = (
                list(self.last_found_folders) + list(self.last_found_files)
                if prefer_folder
                else list(self.last_found_files) + list(self.last_found_folders)
            )
            for p in candidates:
                if p and os.path.exists(p):
                    return p
        return None

    @staticmethod
    def _clean_turns_for_llm(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Filter out synthetic boot/briefing turns and consecutive duplicates."""
        cleaned_turns: list[dict[str, Any]] = []
        last_pair: Optional[tuple[str, str]] = None
        for turn in turns:
            if turn.get("provider") == "briefing":
                continue
            u = (turn.get("user") or "").strip()
            a = (turn.get("assistant") or "").strip()
            if not u or u == "[Laptop Opened / System Boot]":
                continue
            pair = (u.lower(), a[:100].lower())
            if pair == last_pair:
                continue
            last_pair = pair
            cleaned_turns.append(turn)
        return cleaned_turns

    # ── LLM Context Providers ─────────────────────────────────────────────────

    def get_gemini_contents(self, current_prompt: str, limit: int = 10) -> list[dict[str, Any]]:
        """
        Format recent conversation history into Google GenAI multi-turn contents list.
        Ensures strictly valid alternating roles (user -> model -> user ...).
        """
        turns = self._clean_turns_for_llm(self.get_recent_turns(limit=limit))
        raw_items: list[dict[str, Any]] = []

        for turn in turns:
            u = turn.get("user", "").strip()
            a = turn.get("assistant", "").strip()
            if u:
                raw_items.append({"role": "user", "parts": [{"text": u}]})
            if a:
                raw_items.append({"role": "model", "parts": [{"text": a}]})

        # Ensure alternation
        cleaned: list[dict[str, Any]] = []
        for item in raw_items:
            if cleaned and cleaned[-1]["role"] == item["role"]:
                cleaned[-1]["parts"].extend(item["parts"])
            else:
                cleaned.append(item)

        # Append current user prompt
        p = current_prompt.strip()
        if cleaned and cleaned[-1]["role"] == "user":
            cleaned[-1]["parts"].append({"text": p})
        else:
            cleaned.append({"role": "user", "parts": [{"text": p}]})

        # Ensure first element is role: user
        while cleaned and cleaned[0]["role"] != "user":
            cleaned.pop(0)

        return cleaned

    def get_openai_messages(self, current_prompt: str, system_prompt: str, limit: int = 10) -> list[dict[str, str]]:
        """
        Format recent conversation history into OpenAI ChatCompletion messages list.
        """
        turns = self._clean_turns_for_llm(self.get_recent_turns(limit=limit))
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]

        for turn in turns:
            u = turn.get("user", "").strip()
            a = turn.get("assistant", "").strip()
            if u:
                messages.append({"role": "user", "content": u})
            if a:
                messages.append({"role": "assistant", "content": a})

        messages.append({"role": "user", "content": current_prompt.strip()})
        return messages

    def get_claude_messages(self, current_prompt: str, limit: int = 10) -> list[dict[str, str]]:
        """
        Format recent conversation history into Anthropic Claude messages list.
        """
        turns = self._clean_turns_for_llm(self.get_recent_turns(limit=limit))
        messages: list[dict[str, str]] = []

        for turn in turns:
            u = turn.get("user", "").strip()
            a = turn.get("assistant", "").strip()
            if u:
                messages.append({"role": "user", "content": u})
            if a:
                messages.append({"role": "assistant", "content": a})

        messages.append({"role": "user", "content": current_prompt.strip()})
        return messages

    # ── Facts & Long-Term Memory ──────────────────────────────────────────────

    def remember_fact(self, key: str, value: str) -> bool:
        """Store a structured fact and report whether it was persisted to disk."""
        clean_key = key.strip().lower().replace(" ", "_")
        clean_val = value.strip()
        with self._lock:
            self.facts[clean_key] = clean_val
        return self.save()

    def remember_note(self, note: str) -> None:
        """Store an arbitrary natural language fact or preference."""
        clean = note.strip()
        if clean:
            with self._lock:
                if clean not in self.notes:
                    self.notes.append(clean)
            self.save()

    def forget_fact(self, key: str) -> bool:
        """Remove a stored fact."""
        clean_key = key.strip().lower().replace(" ", "_")
        with self._lock:
            if clean_key in self.facts:
                del self.facts[clean_key]
                self.save()
                return True
        return False

    def get_facts_prompt(self) -> str:
        """
        Generate a concise prompt block with stored user profile facts and notes
        for LLM injection.
        """
        with self._lock:
            lines = []
            if self.facts:
                lines.append("User Profile & Remembered Facts:")
                for k, v in self.facts.items():
                    title = k.replace("_", " ").title()
                    lines.append(f"• {title}: {v}")

            if self.notes:
                lines.append("User Preferences & Memory Notes:")
                for n in self.notes[-10:]:
                    lines.append(f"• {n}")

            return "\n".join(lines)

    # ── Reset & Maintenance ───────────────────────────────────────────────────

    def clear_history(self, keep_facts: bool = True) -> None:
        """Clear conversation turns while optionally preserving user facts."""
        with self._lock:
            for s in self.sessions:
                s["turns"] = []
            self.current_session["turns"] = []
            if not keep_facts:
                self.facts = {}
                self.notes = []
        self.save()

    def clear_all(self) -> None:
        """Completely wipe all history, facts, and notes."""
        self.clear_history(keep_facts=False)

    def get_stats(self) -> dict[str, Any]:
        """Return statistics about saved memory."""
        with self._lock:
            total_turns = sum(len(s.get("turns", [])) for s in self.sessions)
            return {
                "total_sessions": len(self.sessions),
                "total_turns": total_turns,
                "facts_count": len(self.facts),
                "notes_count": len(self.notes),
                "memory_file": self.memory_file,
            }


# Global memory singleton
memory = ConversationMemory()
