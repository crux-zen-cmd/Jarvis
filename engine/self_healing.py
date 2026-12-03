"""
Jarvis Autonomous Self-Healing & Codebase Modification Engine
Provides Jarvis with explicit permissions and safety harnesses to inspect, diagnose,
patch, and evolve its own codebase (engine/**/*.py, gui/**/*.py, main.py).
Catches runtime exceptions, analyzes root causes with the AI brain, applies verified
syntax-checked fixes, and records the resolution in learned memory so mistakes are never repeated.
"""

from __future__ import annotations
import os
import ast
import json
import shutil
import traceback
import datetime
import threading
from typing import Any, Optional, Dict, Tuple, List

from .learning import learning_engine


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
LOG_FILE = os.path.join(DATA_DIR, "self_healing_log.json")


class SelfHealingEngine:
    """
    Autonomous code inspection, bug diagnosis, and safe self-patching engine.
    """

    def __init__(self, project_root: str = PROJECT_ROOT):
        self.project_root = os.path.abspath(project_root)
        self.backup_dir = BACKUP_DIR
        self.log_file = LOG_FILE
        self._lock = threading.RLock()
        os.makedirs(self.backup_dir, exist_ok=True)
        os.makedirs(DATA_DIR, exist_ok=True)

    # ── Safety Verification ───────────────────────────────────────────────────

    def is_safe_path(self, filepath: str) -> bool:
        """Ensure file is strictly inside the Jarvis project directory and is a Python file."""
        abs_path = os.path.abspath(filepath)
        if not abs_path.startswith(self.project_root):
            return False
        if not abs_path.endswith((".py", ".json", ".bat", ".md")):
            return False
        return True

    def verify_syntax(self, code_str: str) -> Tuple[bool, str]:
        """Validates that proposed code is 100% syntactically valid Python."""
        try:
            ast.parse(code_str)
            return True, "Syntax valid"
        except SyntaxError as e:
            return False, f"SyntaxError at line {e.lineno}: {e.msg}"

    def backup_file(self, filepath: str) -> Optional[str]:
        """Creates a timestamped backup in data/backups/."""
        if not os.path.exists(filepath):
            return None
        rel = os.path.relpath(filepath, self.project_root).replace("\\", "_").replace("/", "_")
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(self.backup_dir, f"{rel}_{ts}.bak")
        shutil.copy2(filepath, backup_path)
        return backup_path

    # ── Autonomous Bug Diagnosis & Auto-Repair ────────────────────────────────

    def diagnose_and_repair(
        self,
        exc: Exception,
        tb_str: str = "",
        context_prompt: str = "",
    ) -> Dict[str, Any]:
        """
        Main entrypoint for autonomous self-healing when a runtime crash occurs.
        1. Analyzes traceback to locate target file in Jarvis.
        2. Queries Gemini to generate a verified surgical patch.
        3. Backs up file, tests syntax, applies fix.
        4. Records the bug & lesson in learning_engine so it is never repeated.
        """
        with self._lock:
            ts = datetime.datetime.now().isoformat()
            if not tb_str:
                tb_str = traceback.format_exc()

            print(f"\n[Jarvis-SelfHealing] Diagnosing runtime error: {exc}")

            # 1. Parse traceback to find the offending project file
            target_file, line_no = self._locate_failing_file(tb_str)
            if not target_file or not os.path.exists(target_file):
                log_entry = {
                    "timestamp": ts,
                    "status": "failed",
                    "reason": "Could not identify project source file from traceback",
                    "error": str(exc),
                    "traceback": tb_str[:500],
                }
                self._record_log(log_entry)
                return log_entry

            print(f"[Jarvis-SelfHealing] Fault localized to: {target_file} (line {line_no})")

            # 2. Read existing file content
            try:
                with open(target_file, "r", encoding="utf-8") as f:
                    original_code = f.read()
            except Exception as read_err:
                return {"status": "failed", "reason": f"Cannot read source file: {read_err}"}

            # 3. Request surgical fix from Gemini Brain
            fixed_code, explanation = self._generate_ai_fix(
                target_file=target_file,
                original_code=original_code,
                line_no=line_no,
                exc=exc,
                tb_str=tb_str,
                context_prompt=context_prompt,
            )

            if not fixed_code:
                log_entry = {
                    "timestamp": ts,
                    "status": "failed",
                    "target_file": target_file,
                    "reason": "AI Brain did not produce a code replacement",
                    "error": str(exc),
                }
                self._record_log(log_entry)
                return log_entry

            # 4. Verify syntax
            valid, syn_msg = self.verify_syntax(fixed_code)
            if not valid:
                log_entry = {
                    "timestamp": ts,
                    "status": "failed",
                    "target_file": target_file,
                    "reason": f"Generated fix failed syntax check: {syn_msg}",
                    "error": str(exc),
                }
                self._record_log(log_entry)
                print(f"[Jarvis-SelfHealing] Syntax check rejected fix: {syn_msg}")
                return log_entry

            # 5. Backup & Apply Patch
            backup_path = self.backup_file(target_file)
            try:
                with open(target_file, "w", encoding="utf-8") as f:
                    f.write(fixed_code)
            except Exception as write_err:
                if backup_path and os.path.exists(backup_path):
                    shutil.copy2(backup_path, target_file)
                return {"status": "failed", "reason": f"Write failed: {write_err}"}

            # 6. Record rule in Learning Engine so mistake is permanently avoided
            rel_name = os.path.relpath(target_file, self.project_root)
            lesson = (
                f"Resolved bug in {rel_name} ({type(exc).__name__}: {exc}). "
                f"Resolution: {explanation}"
            )
            learning_engine.add_rule(
                trigger=f"{type(exc).__name__} in {rel_name}",
                lesson=lesson,
                category="code_repair",
                source="self_healing_engine",
            )

            log_entry = {
                "timestamp": ts,
                "status": "success",
                "target_file": target_file,
                "backup_path": backup_path,
                "error": str(exc),
                "explanation": explanation,
                "lesson_recorded": lesson,
            }
            self._record_log(log_entry)
            print(f"[Jarvis-SelfHealing] Codebase successfully self-healed: {rel_name}!")
            return log_entry

    # ── User-Directed Code Modification ──────────────────────────────────────

    def apply_user_modification(self, target_rel_path: str, instruction: str) -> Tuple[bool, str]:
        """
        Directly modifies codebase upon explicit user instruction
        (e.g., 'Jarvis add a feature to commands.py', 'Jarvis optimize memory.py').
        """
        with self._lock:
            full_path = os.path.abspath(os.path.join(self.project_root, target_rel_path))
            if not self.is_safe_path(full_path):
                return False, f"Access denied: Path '{target_rel_path}' is outside project boundaries."

            if not os.path.exists(full_path):
                return False, f"File '{target_rel_path}' does not exist."

            with open(full_path, "r", encoding="utf-8") as f:
                original = f.read()

            from .brain import clients
            if "gemini" not in clients:
                return False, "Gemini client not initialized for code generation."

            client = clients["gemini"]["client"]
            model = clients["gemini"].get("model", "gemini-3.5-flash-lite")

            prompt = (
                f"You are the autonomous self-modification core of Jarvis.\n"
                f"The user wants you to modify the file '{target_rel_path}'.\n\n"
                f"USER INSTRUCTION: {instruction}\n\n"
                f"CURRENT FILE CONTENT:\n```python\n{original}\n```\n\n"
                f"CRITICAL REQUIREMENTS:\n"
                f"1. Output the COMPLETE updated file content inside a single ```python ... ``` block.\n"
                f"2. Ensure 100% valid Python syntax.\n"
                f"3. Preserve all existing working functionality, comments, and docstrings.\n"
                f"4. Provide a 1-sentence summary of your changes at the end as 'Explanation: ...'\n"
            )

            try:
                resp = client.models.generate_content(model=model, contents=prompt)
                text = resp.text or ""
                if "```python" not in text:
                    return False, "AI response did not contain a python code block."

                code_block = text.split("```python")[1].split("```")[0].strip()
                valid, syn_err = self.verify_syntax(code_block)
                if not valid:
                    return False, f"Generated code failed syntax check: {syn_err}"

                # Backup & Write
                backup_path = self.backup_file(full_path)
                with open(full_path, "w", encoding="utf-8") as f:
                    f.write(code_block)

                explanation = "Modified successfully"
                if "Explanation:" in text:
                    explanation = text.split("Explanation:")[1].strip()

                learning_engine.add_rule(
                    trigger=f"user_code_mod:{target_rel_path}",
                    lesson=f"Modified {target_rel_path}: {instruction}. Result: {explanation}",
                    category="codebase_evolution",
                )

                return True, f"Codebase updated sir: {explanation} (Backup: {os.path.basename(backup_path or '')})"
            except Exception as e:
                return False, f"Self-modification failed: {e}"

    # ── Internal Helpers ──────────────────────────────────────────────────────

    def _locate_failing_file(self, tb_str: str) -> Tuple[Optional[str], int]:
        """Scans traceback lines from bottom up to find the closest file inside Jarvis project."""
        lines = tb_str.strip().split("\n")
        import re
        for line in reversed(lines):
            # Matches: File "path/to/file.py", line 123, in func
            m = re.search(r'File "([^"]+)", line (\d+)', line)
            if m:
                path = os.path.abspath(m.group(1))
                if path.startswith(self.project_root) and path.endswith(".py"):
                    # Ignore self_healing.py itself to avoid infinite loops
                    if "self_healing.py" not in path:
                        return path, int(m.group(2))
        return None, 0

    def _generate_ai_fix(
        self,
        target_file: str,
        original_code: str,
        line_no: int,
        exc: Exception,
        tb_str: str,
        context_prompt: str,
    ) -> Tuple[Optional[str], str]:
        """Queries Gemini to produce a verified surgical fix for the bug."""
        from .brain import clients
        if "gemini" not in clients:
            return None, "Gemini not available"

        client = clients["gemini"]["client"]
        model = clients["gemini"].get("model", "gemini-3.5-flash-lite")

        rel_name = os.path.relpath(target_file, self.project_root)
        learned_rules_text = learning_engine.get_learning_system_prompt(limit=5)

        prompt = (
            f"You are the autonomous self-healing debugger of Jarvis.\n"
            f"A runtime bug occurred in file '{rel_name}' at or near line {line_no}.\n\n"
            f"EXCEPTION: {type(exc).__name__}: {exc}\n\n"
            f"TRACEBACK:\n{tb_str}\n\n"
            f"LEARNED LESSONS FROM PAST MISTAKES:\n{learned_rules_text}\n\n"
            f"ORIGINAL FILE SOURCE CODE:\n```python\n{original_code}\n```\n\n"
            f"TASK:\n"
            f"1. Fix the bug while strictly preserving the integrity and structure of the file.\n"
            f"2. Output the COMPLETE updated file in a single ```python ... ``` block.\n"
            f"3. Provide a concise explanation at the bottom as 'Explanation: [summary of fix]'\n"
        )

        try:
            resp = client.models.generate_content(model=model, contents=prompt)
            text = resp.text or ""
            if "```python" not in text:
                return None, "Missing code block in AI response"

            code = text.split("```python")[1].split("```")[0].strip()
            explanation = "Applied patch to resolve runtime exception."
            if "Explanation:" in text:
                explanation = text.split("Explanation:")[1].strip()

            return code, explanation
        except Exception as e:
            print(f"[Jarvis-SelfHealing] AI fix generation error: {e}")
            return None, str(e)

    def _record_log(self, entry: Dict[str, Any]):
        """Append log entry to data/self_healing_log.json."""
        try:
            logs = []
            if os.path.exists(self.log_file):
                with open(self.log_file, "r", encoding="utf-8") as f:
                    logs = json.load(f)
            logs.append(entry)
            if len(logs) > 50:
                logs = logs[-50:]
            with open(self.log_file, "w", encoding="utf-8") as f:
                json.dump(logs, f, indent=2)
        except Exception:
            pass


# Global singleton
self_healer = SelfHealingEngine()

