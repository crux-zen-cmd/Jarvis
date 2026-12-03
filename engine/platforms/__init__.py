"""
Jarvis Platform Adapters
Provides dedicated adapters for all supported applications and services:
WhatsApp, Gmail, Outlook, Telegram, Discord, Slack, Chrome, Edge,
YouTube, GitHub, Spotify, VS Code, File Explorer, Generic websites, Desktop apps.
"""

from typing import Optional
from .base import BasePlatformAdapter

# Messaging & Email
from .whatsapp import WhatsAppAdapter, MockWhatsAppAdapter, get_whatsapp_adapter, set_whatsapp_adapter
from .gmail import (
    GmailAdapter,
    MockGmailAdapter,
    get_gmail_adapter,
    set_gmail_adapter,
    reset_gmail_adapter,
    generate_email_subject,
    locate_requested_file,
    sanitize_secret_output,
)
from .outlook.adapter import (
    OutlookAdapter,
    MockOutlookAdapter,
    get_outlook_adapter,
    set_outlook_adapter,
    reset_outlook_adapter,
)
from .telegram.adapter import (
    TelegramAdapter,
    MockTelegramAdapter,
    get_telegram_adapter,
    set_telegram_adapter,
    reset_telegram_adapter,
)
from .discord.adapter import (
    DiscordAdapter,
    MockDiscordAdapter,
    get_discord_adapter,
    set_discord_adapter,
    reset_discord_adapter,
)
from .slack.adapter import (
    SlackAdapter,
    MockSlackAdapter,
    get_slack_adapter,
    set_slack_adapter,
    reset_slack_adapter,
)

# Media & Music
from .spotify.adapter import (
    SpotifyAdapter,
    MockSpotifyAdapter,
    get_spotify_adapter,
    set_spotify_adapter,
    reset_spotify_adapter,
)
from .youtube.adapter import (
    YouTubeAdapter,
    MockYouTubeAdapter,
    get_youtube_adapter,
    set_youtube_adapter,
    reset_youtube_adapter,
)

# Developer & Shell
from .vscode.adapter import (
    VSCodeAdapter,
    MockVSCodeAdapter,
    get_vscode_adapter,
    set_vscode_adapter,
    reset_vscode_adapter,
)
from .github.adapter import (
    GitHubAdapter,
    MockGitHubAdapter,
    get_github_adapter,
    set_github_adapter,
    reset_github_adapter,
)
from .explorer.adapter import (
    FileExplorerAdapter,
    MockFileExplorerAdapter,
    get_explorer_adapter,
    set_explorer_adapter,
    reset_explorer_adapter,
)

# Browser & Web
from .browser.adapter import (
    ChromeAdapter,
    EdgeAdapter,
    MockChromeAdapter,
    MockEdgeAdapter,
    get_chrome_adapter,
    get_edge_adapter,
)
from .website.adapter import (
    WebsiteAdapter,
    MockWebsiteAdapter,
    get_website_adapter,
)
from .desktop.adapter import (
    DesktopAdapter,
    MockDesktopAdapter,
    get_desktop_adapter,
)


def get_adapter(platform_name: str) -> Optional[BasePlatformAdapter]:
    """Unified platform lookup matching friendly names to their respective adapters."""
    p = platform_name.lower().strip()
    if p in ("whatsapp", "wa"):
        return get_whatsapp_adapter()
    if p in ("gmail", "mail.google.com"):
        return get_gmail_adapter()
    if p in ("outlook", "office365", "ms outlook"):
        return get_outlook_adapter()
    if p in ("telegram", "tg"):
        return get_telegram_adapter()
    if p in ("discord",):
        return get_discord_adapter()
    if p in ("slack",):
        return get_slack_adapter()
    if p in ("spotify", "music"):
        return get_spotify_adapter()
    if p in ("youtube", "yt"):
        return get_youtube_adapter()
    if p in ("github", "git"):
        return get_github_adapter()
    if p in ("vscode", "vs code", "code", "visual studio code"):
        return get_vscode_adapter()
    if p in ("explorer", "file explorer", "files", "folder"):
        return get_explorer_adapter()
    if p in ("chrome", "google chrome"):
        return get_chrome_adapter()
    if p in ("edge", "ms edge", "microsoft edge"):
        return get_edge_adapter()
    if p in ("website", "web", "browser", "internet"):
        return get_website_adapter()
    return get_desktop_adapter()


__all__ = [
    "BasePlatformAdapter",
    "get_adapter",
    "WhatsAppAdapter",
    "MockWhatsAppAdapter",
    "get_whatsapp_adapter",
    "set_whatsapp_adapter",
    "GmailAdapter",
    "MockGmailAdapter",
    "get_gmail_adapter",
    "set_gmail_adapter",
    "reset_gmail_adapter",
    "generate_email_subject",
    "locate_requested_file",
    "sanitize_secret_output",
    "OutlookAdapter",
    "MockOutlookAdapter",
    "get_outlook_adapter",
    "set_outlook_adapter",
    "reset_outlook_adapter",
    "TelegramAdapter",
    "MockTelegramAdapter",
    "get_telegram_adapter",
    "set_telegram_adapter",
    "reset_telegram_adapter",
    "DiscordAdapter",
    "MockDiscordAdapter",
    "get_discord_adapter",
    "set_discord_adapter",
    "reset_discord_adapter",
    "SlackAdapter",
    "MockSlackAdapter",
    "get_slack_adapter",
    "set_slack_adapter",
    "reset_slack_adapter",
    "SpotifyAdapter",
    "MockSpotifyAdapter",
    "get_spotify_adapter",
    "set_spotify_adapter",
    "reset_spotify_adapter",
    "YouTubeAdapter",
    "MockYouTubeAdapter",
    "get_youtube_adapter",
    "set_youtube_adapter",
    "reset_youtube_adapter",
    "VSCodeAdapter",
    "MockVSCodeAdapter",
    "get_vscode_adapter",
    "set_vscode_adapter",
    "reset_vscode_adapter",
    "GitHubAdapter",
    "MockGitHubAdapter",
    "get_github_adapter",
    "set_github_adapter",
    "reset_github_adapter",
    "FileExplorerAdapter",
    "MockFileExplorerAdapter",
    "get_explorer_adapter",
    "set_explorer_adapter",
    "reset_explorer_adapter",
    "ChromeAdapter",
    "EdgeAdapter",
    "MockChromeAdapter",
    "MockEdgeAdapter",
    "get_chrome_adapter",
    "get_edge_adapter",
    "WebsiteAdapter",
    "MockWebsiteAdapter",
    "get_website_adapter",
    "DesktopAdapter",
    "MockDesktopAdapter",
    "get_desktop_adapter",
]
