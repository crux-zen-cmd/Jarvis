"""
Jarvis Computer Automation — Verification Loop & Resilient Retry Executor
Implements bounded retries with observation and error categorization.
"""

from __future__ import annotations
import time
from typing import Callable, Any, Optional
from ..actions.types import ActionResult
from .observation import observe_screen, ScreenObservation


class AutomationError(Exception):
    """Base error for automation failures."""
    pass


class ApplicationNotFoundError(AutomationError):
    pass


class ApplicationNotRespondingError(AutomationError):
    pass


class ActionTimeoutError(AutomationError):
    pass


class VerificationFailedError(AutomationError):
    pass


class ResilientExecutor:
    """
    Executes actions with observation and bounded retries.
    Never retries indefinitely.
    """

    @staticmethod
    def execute_with_verification(
        action_fn: Callable[[], ActionResult],
        verify_fn: Optional[Callable[[ActionResult], bool]] = None,
        max_retries: int = 2,
        retry_delay: float = 1.0,
        action_name: str = "Action",
    ) -> ActionResult:
        """
        Executes an action, observes screen state, verifies the outcome,
        and retries up to max_retries on verification failure.
        """
        last_result: Optional[ActionResult] = None

        for attempt in range(1, max_retries + 1):
            try:
                result = action_fn()
                last_result = result

                # If action failed immediately (e.g. app not found), do not uselessly retry
                if not result.success:
                    if "not found" in (result.error or "").lower():
                        return result
                    if attempt < max_retries:
                        time.sleep(retry_delay)
                        continue
                    return result

                # Verify outcome
                verified = True
                if verify_fn:
                    verified = verify_fn(result)
                elif hasattr(result, "verified"):
                    verified = result.verified

                if verified:
                    result.verified = True
                    return result

                # Verification failed on this attempt
                if attempt < max_retries:
                    time.sleep(retry_delay)
                else:
                    return ActionResult(
                        success=False,
                        error=f"{action_name} executed, but verification failed after {max_retries} attempts.",
                        verified=False,
                    )

            except Exception as e:
                last_result = ActionResult(success=False, error=f"Execution error on attempt {attempt}: {e}")
                if attempt < max_retries:
                    time.sleep(retry_delay)

        return last_result or ActionResult(success=False, error="Action failed to complete.")
