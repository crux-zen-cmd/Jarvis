"""
Jarvis Universal Action Engine — Central Configuration
"""

from __future__ import annotations
import json
import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DESKTOP_ACCESS_CONFIG_PATH = os.path.join(_PROJECT_ROOT, "config", "desktop_access.json")


def _load_desktop_access_overrides() -> dict:
    """Load backend desktop/system access configuration from config/desktop_access.json."""
    try:
        if os.path.isfile(DESKTOP_ACCESS_CONFIG_PATH):
            with open(DESKTOP_ACCESS_CONFIG_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class ActionConfig:
    """Central configuration for action engine, safety policies, and adapters."""

    # System & Desktop Access Integrations
    system_access_enabled: bool = True
    desktop_automation_enabled: bool = True
    whatsapp_automation_enabled: bool = True
    file_system_access_enabled: bool = True
    browser_automation_enabled: bool = True
    screen_vision_enabled: bool = True
    shell_commands_enabled: bool = True
    allowed_drives: list[str] = field(default_factory=lambda: ["C", "D", "E"])
    desktop_access_config_path: str = DESKTOP_ACCESS_CONFIG_PATH

    # Confirmation & Safety
    confirmation_policy: str = "always_for_high_risk"  # "always_for_high_risk", "never", "prompt_all"
    dry_run: bool = False
    trusted_actions: dict[str, bool] = field(default_factory=lambda: {
        "whatsapp_send": False,
        "email_send": False,
        "delete_file": False,
        "open_application": True,
        "open_folder": True,
        "type_text": True,
        "press_key": True,
        "browser_navigate": True,
        "search_files": True,
        "read_screen": True,
    })

    def __post_init__(self) -> None:
        # Apply backend JSON overrides only when using default construction
        overrides = _load_desktop_access_overrides()
        if overrides:
            for key in (
                "system_access_enabled",
                "desktop_automation_enabled",
                "whatsapp_automation_enabled",
                "file_system_access_enabled",
                "browser_automation_enabled",
                "screen_vision_enabled",
                "shell_commands_enabled",
                "automation_backend",
                "confirmation_policy",
            ):
                if key in overrides:
                    setattr(self, key, overrides[key])
            if isinstance(overrides.get("allowed_drives"), list):
                self.allowed_drives = [str(d).upper() for d in overrides["allowed_drives"]]

        # Explicit .env overrides take highest precedence
        self.system_access_enabled = _env_bool("JARVIS_SYSTEM_ACCESS", self.system_access_enabled)
        self.desktop_automation_enabled = _env_bool("JARVIS_DESKTOP_AUTOMATION", self.desktop_automation_enabled)
        self.whatsapp_automation_enabled = _env_bool("JARVIS_WHATSAPP_AUTOMATION", self.whatsapp_automation_enabled)
        if os.getenv("JARVIS_DRY_RUN") is not None:
            self.dry_run = _env_bool("JARVIS_DRY_RUN", self.dry_run)
        if os.getenv("JARVIS_TRUST_WHATSAPP") is not None:
            self.trusted_actions["whatsapp_send"] = _env_bool("JARVIS_TRUST_WHATSAPP", False)
        if os.getenv("JARVIS_TRUST_EMAIL") is not None:
            self.trusted_actions["email_send"] = _env_bool("JARVIS_TRUST_EMAIL", False)

    # Timeouts & Retries
    timeout_seconds: int = 30
    retry_count: int = 3

    # Defaults
    default_browser: str = "chrome"
    default_email_provider: str = "gmail"
    automation_backend: str = "native"  # "native", "playwright", "pyautogui"

    # Known contacts directory (can be enriched dynamically)
    contacts: dict[str, list[str] | str] = field(default_factory=lambda: {
        "rahul": ["Rahul Patil", "Rahul Sharma"],  # Ambiguous demo test case
        "rahul patil": "+919876543210",
        "rahul sharma": "+919876543211",
        "mom": "+919876543210",
        "alex": "+12345678900",
        "john": "+12345678901",
    })

    emails: dict[str, str] = field(default_factory=lambda: {
        "professor sharma": "sharma@university.edu",
        "boss": "boss@example.com",
        "hr": "hr@company.com",
        "john": "john@example.com",
    })

    # Logging
    enable_structured_logs: bool = True
    mask_sensitive_data: bool = True


# Global default configuration instance
DEFAULT_CONFIG = ActionConfig()
