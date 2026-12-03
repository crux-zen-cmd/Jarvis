"""
Jarvis Continuous Learning & Mistake Avoidance Engine
Extracts rules from user corrections and past mistakes, persists them across sessions,
and injects them into the AI brain and command pipeline so Jarvis never repeats mistakes.
"""

from __future__ import annotations
import os
import json
import re
import datetime
import threading
from typing import Any, Optional, Dict, List


DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DEFAULT_RULES_FILE = os.path.join(DEFAULT_DATA_DIR, "learned_rules.json")


# Common correction trigger patterns
CORRECTION_PATTERNS = [
    r"\b(?:no|wrong|incorrect)\b.*?\b(?:i said|i meant|not that|instead of|don't|do not)\b",
    r"\b(?:you made a mistake|that's a mistake|that was a mistake)\b",
    r"\b(?:don't do that|stop doing that|never do that)\b",
    r"\b(?:from now on|in the future|always remember to|never again)\b",
    r"\b(?:i asked for|i asked you to)\b.*?\b(?:not)\b",
    r"\b(?:you misunderstood|you heard wrong|you always)\b",
    r"\b(?:don't repeat this mistake|don't make that mistake)\b",
]


class LearningEngine:
    """
    Persistent self-learning system for Jarvis.
    Learns from mistakes, user corrections, and negative feedback.
    """

    def __init__(self, rules_file: Optional[str] = None):
        self.rules_file = rules_file or os.getenv("JARVIS_RULES_FILE") or DEFAULT_RULES_FILE
        self.data_dir = os.path.dirname(self.rules_file)
        self._lock = threading.RLock()
        self.rules: List[Dict[str, Any]] = []
        self.phonetic_mappings: Dict[str, str] = {}
        self.load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def load(self) -> bool:
        """Load learned rules from disk (no hardcoded seed data)."""
        with self._lock:
            try:
                os.makedirs(self.data_dir, exist_ok=True)
                if not os.path.exists(self.rules_file):
                    self.rules = []
                    self._update_in_memory_index()
                    self.save()
                    return True

                with open(self.rules_file, "r", encoding="utf-8") as f:
                    data = json.load(f)

                # Filter out any old initial_seed entries if present
                self.rules = [r for r in data.get("rules", []) if r.get("source") != "initial_seed"]
                self._update_in_memory_index()
                return True
            except Exception as e:
                print(f"[Jarvis-Learning] Warning: Failed to load learned rules: {e}")
                self.rules = []
                return False

    def save(self) -> bool:
        """Safely write learned rules to disk atomically."""
        with self._lock:
            try:
                os.makedirs(self.data_dir, exist_ok=True)
                payload = {
                    "version": "1.0",
                    "last_updated": datetime.datetime.now().isoformat(),
                    "total_rules": len(self.rules),
                    "rules": self.rules,
                }
                temp_file = f"{self.rules_file}.tmp_{os.getpid()}"
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)

                if os.path.exists(self.rules_file):
                    os.replace(temp_file, self.rules_file)
                else:
                    os.rename(temp_file, self.rules_file)
                return True
            except Exception as e:
                print(f"[Jarvis-Learning] Error saving learned rules: {e}")
                return False

    def _update_in_memory_index(self):
        """Build fast lookup tables for phonetic mappings and triggers."""
        self.phonetic_mappings = {}
        for r in self.rules:
            if r.get("category") == "phonetic_mapping":
                trig = r.get("trigger", "").lower()
                for t in trig.split("/"):
                    clean = t.strip()
                    if clean:
                        self.phonetic_mappings[clean] = r.get("target", "")

    # ── Rule Addition & Management ────────────────────────────────────────────

    def add_rule(
        self,
        trigger: str,
        lesson: str,
        category: str = "correction",
        source: str = "user_conversation",
        target: str = "",
    ) -> Dict[str, Any]:
        """Record a new learned rule to prevent repeating a mistake."""
        clean_trigger = trigger.strip()
        clean_lesson = lesson.strip()

        with self._lock:
            # Check for existing duplicate
            for r in self.rules:
                if r.get("trigger", "").lower() == clean_trigger.lower() and r.get("lesson", "").lower() == clean_lesson.lower():
                    r["updated_at"] = datetime.datetime.now().isoformat()
                    self.save()
                    return r

            rule_id = f"rule_{len(self.rules) + 1:03d}_{int(datetime.datetime.now().timestamp())}"
            rule = {
                "id": rule_id,
                "trigger": clean_trigger,
                "category": category,
                "lesson": clean_lesson,
                "target": target.strip(),
                "source": source,
                "created_at": datetime.datetime.now().isoformat(),
            }
            self.rules.append(rule)
            self._update_in_memory_index()
            self.save()
            print(f"[Jarvis-Learning] New rule recorded: '{clean_lesson}' (trigger: '{clean_trigger}')")
            return rule

    # ── Automated Detection of Corrections in Dialogue ───────────────────────

    def detect_and_learn_from_dialogue(
        self,
        current_user_text: str,
        previous_assistant_text: str = "",
        ai_analyzer: Any = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Analyze current user speech for explicit corrections or complaints about a previous mistake.
        Extracts the lesson and saves it permanently.
        """
        text = current_user_text.strip()
        if not text:
            return None

        lower = text.lower()

        # Quick regex match for correction patterns
        is_correction = any(re.search(pat, lower) for pat in CORRECTION_PATTERNS)
        if not is_correction:
            # Check for direct "remember to / never do" commands
            if lower.startswith("don't ") or lower.startswith("never ") or "don't repeat" in lower:
                is_correction = True

        if not is_correction:
            return None

        # Extract lesson using simple heuristic or AI analyzer
        lesson = ""
        trigger = ""
        category = "user_correction"

        # Heuristic extractions:
        # e.g. "i said [X] not [Y]"
        m_not = re.search(r"i said (.+?) not (.+)", lower)
        if m_not:
            correct_val = m_not.group(1).strip()
            wrong_val = m_not.group(2).strip()
            trigger = wrong_val
            lesson = f"When the user mentions or speech sounds like '{wrong_val}', interpret it as '{correct_val}'."
            category = "phonetic_mapping"
            return self.add_rule(trigger=trigger, lesson=lesson, category=category, target=correct_val)

        # e.g. "don't [do X], [do Y instead]"
        m_dont = re.search(r"don't\s+([^\,\.]+?)(?:,\s*|\s+instead\s+)(.+)", lower)
        if m_dont:
            mistake = m_dont.group(1).strip()
            correction = m_dont.group(2).strip()
            trigger = mistake
            lesson = f"Do NOT {mistake}. Always {correction}."
            return self.add_rule(trigger=trigger, lesson=lesson, category="user_correction")

        # Fallback to recording the raw correction sentence
        lesson = f"User explicitly directed: '{text}'."
        if previous_assistant_text:
            lesson += f" (In response to previous assistant output: '{previous_assistant_text[:120]}...')"
        trigger = text[:50]
        return self.add_rule(trigger=trigger, lesson=lesson, category="user_correction")

    # ── Injection into Brain Prompt ───────────────────────────────────────────

    def get_learning_system_prompt(self, limit: int = 15) -> str:
        """
        Generate a concise prompt block with all active learned rules and mistakes to avoid.
        This is injected into the AI Brain system instruction.
        """
        with self._lock:
            if not self.rules:
                return ""

            lines = [
                "### PERMANENT LEARNED LESSONS & PAST MISTAKES (CRITICAL: DO NOT REPEAT THESE):"
            ]
            for r in self.rules[-limit:]:
                lesson = r.get("lesson", "")
                cat = r.get("category", "rule").replace("_", " ").upper()
                if lesson:
                    lines.append(f"• [{cat}] {lesson}")

            lines.append("### END OF LEARNED LESSONS")
            return "\n".join(lines)

    # ── Text Transformation from Learned Phonetics ───────────────────────────

    def apply_learned_transforms(self, text: str) -> str:
        """Apply all learned phonetic mappings and alias replacements to spoken user input."""
        res = text
        with self._lock:
            for mistake, correction in self.phonetic_mappings.items():
                if mistake and correction:
                    pattern = rf"\b{re.escape(mistake)}\b"
                    res = re.sub(pattern, correction, res, flags=re.IGNORECASE)
        return res

    def get_all_rules(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.rules)

    def clear_rules(self) -> None:
        """Reset learned rules back to initial seed."""
        with self._lock:
            self.rules = []
            self.save()
            self.load()


# Global singleton
learning_engine = LearningEngine()

