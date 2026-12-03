"""
Jarvis Universal Action Engine — Action Planner
Converts natural-language voice commands into structured ActionPlans.
"""

from __future__ import annotations
import re
from typing import Any, Optional
from .types import ActionPlan, ActionStep, RiskLevel
from .safety import SafetyManager
from .config import DEFAULT_CONFIG, ActionConfig


def _collapse_spelled_letters(text: str) -> str:
    """Collapse spelled-out letter sequences like 'g-a-d-p-e' or 'g a d p e' -> 'gadpe'."""
    def _join(match: re.Match) -> str:
        return re.sub(r"[-\s]+", "", match.group(0))

    return re.sub(r"\b(?:[a-zA-Z][-\s]+){2,}[a-zA-Z]\b", _join, text)


def normalize_command_text(text: str) -> str:
    """
    Normalize speech-to-text typos, messaging shorthand ('msg' -> 'message',
    'whatsaap'/'whats app' -> 'whatsapp'), spelled letters, and polite conversational wrappers.
    """
    cmd = (text or "").lower().strip()
    fillers = (
        "jarvis, ", "jarvis ", "hey jarvis, ", "hey jarvis ",
        "please ", "kindly ", "can you ", "could you ", "would you ",
        "will you ", "i want to ", "i need to ", "help me ", "just ",
        "no ", "no, ", "now ", "actually ",
    )
    for _ in range(4):
        matched = False
        for prefix in fillers:
            if cmd.startswith(prefix):
                cmd = cmd[len(prefix):].strip()
                matched = True
                break
        if not matched:
            break

    cmd = re.sub(r"\b(?:whatsa+p+|watsa+p+|what's\s*app|whats\s*app|whatapp)\b", "whatsapp", cmd)
    cmd = re.sub(r"\b(?:msg|msgs|mesg|mssg)\b", "message", cmd)
    cmd = re.sub(r"\bsending\s+(?:a\s+)?message\b", "send message", cmd)
    cmd = _collapse_spelled_letters(cmd)
    return cmd


class ActionPlanner:
    """
    Action Planner that parses natural language and decomposes user intent
    into an executable sequence of controlled ActionSteps.
    """

    def __init__(self, config: ActionConfig = DEFAULT_CONFIG):
        self.config = config
        self.safety = SafetyManager(config)

    def plan(self, text: str, context: Optional[dict[str, Any]] = None) -> ActionPlan:
        """
        Convert a raw voice command into a structured ActionPlan.
        """
        raw = text.strip()
        cmd = normalize_command_text(raw)

        # 1. Check UNIVERSAL "Open [platform] and [action]" pattern
        universal_plan = self._parse_universal_open_and_action(cmd, raw)
        if universal_plan:
            return universal_plan

        # 2. Check PLAY MUSIC (Spotify / YouTube / Media)
        music_plan = self._parse_play_music(cmd, raw)
        if music_plan:
            return music_plan

        # 3. Check SEND EMAIL (Gmail / Outlook / etc.)
        email_plan = self._parse_send_email(cmd, raw)
        if email_plan:
            return email_plan

        # 4. Check SEND MESSAGE (WhatsApp / Chat / Telegram / Slack / etc.)
        msg_plan = self._parse_send_message(cmd, raw, context=context)
        if msg_plan:
            return msg_plan

        # 5. Check GENERAL BROWSER AUTOMATION (YouTube, GitHub, VIT, Navigation, Registration)
        browser_plan = self._parse_browser_automation(cmd, raw)
        if browser_plan:
            return browser_plan

        # 6. Check WEB SEARCH (Chrome / Edge / Google / generic search)
        search_plan = self._parse_web_search(cmd, raw, context=context)
        if search_plan:
            return search_plan

        # 6b. Check OPEN N-TH BROWSER SEARCH RESULT ("open the second result")
        result_plan = self._parse_open_result(cmd, raw)
        if result_plan:
            return result_plan

        # 7. Check CLOSE APPLICATION
        close_plan = self._parse_close_app(cmd, raw)
        if close_plan:
            return close_plan

        # 5. Check TYPE TEXT
        type_plan = self._parse_type_text(cmd, raw)
        if type_plan:
            return type_plan

        # 6. Check PRESS KEY
        key_plan = self._parse_press_key(cmd, raw)
        if key_plan:
            return key_plan

        # 7. Check SCREEN OBSERVATION (Vision / Inspection / UI Automation)
        screen_plan = self._parse_screen_observation(cmd, raw)
        if screen_plan:
            return screen_plan

        # 8. Check OPEN APPLICATION / URL
        open_plan = self._parse_open_app_or_url(cmd, raw)
        if open_plan:
            return open_plan

        # 6. Fallback / Generic Action Plan
        return self._create_generic_plan(cmd, raw)

    # ── Parsing Helpers ────────────────────────────────────────────────────────

    def _parse_send_message(self, cmd: str, raw: str, context: Optional[dict[str, Any]] = None) -> Optional[ActionPlan]:
        """
        Matches messaging commands like:
        - "open whatsapp and send rahul a message saying i'm not available today"
        - "open whatsapp and message rahul that i'll be late"
        - "search vaibhav gadpe on whatsapp"
        - "send him a message"
        - "tell rahul i'm busy today"
        - "message rahul"
        """
        # Determine platform
        platform = "whatsapp"
        if "telegram" in cmd:
            platform = "telegram"
        elif "slack" in cmd:
            platform = "slack"
        elif "discord" in cmd:
            platform = "discord"

        is_chat_mode = "chat with " in cmd or "chat on whatsapp" in cmd or "and chat " in cmd
        is_message_intent = False
        triggers = [
            "send a message", "send message", "send him a message", "send her a message",
            "send them a message", "send a whatsapp", "send whatsapp",
            "chat with ", "message ", "tell ", "whatsapp ", "text ", "write text to "
        ]
        if (
            any(tr in cmd for tr in triggers)
            or ("open whatsapp and" in cmd)
            or ("whatsapp" in cmd and any(kw in cmd for kw in ("search", "find", "send", "message", "chat", "text", "tell", "msg")))
            or (cmd.startswith("send ") and any(d in cmd for d in [" that ", " saying ", " a message", " text "]))
        ):
            is_message_intent = True

        if not is_message_intent:
            return None

        # Clean command for slot extraction
        working = cmd
        used_explicit_prep = False
        # Handle "search <name> on whatsapp" or "search <name> and send message"
        search_msg_match = re.search(
            r"(?:search|find)\s+(?:for\s+)?(.+?)\s+(?:on\s+whatsapp|and\s+(?:send|message|chat|tell))",
            working,
        )
        if search_msg_match:
            candidate_name = search_msg_match.group(1).strip()
            for noise in ("the ", "contact ", "name ", "his name", "her name"):
                if candidate_name.startswith(noise):
                    candidate_name = candidate_name[len(noise):].strip()
            working = candidate_name
            used_explicit_prep = True
        else:
            # Remove common phrases (longest-first)
            for p in [
                "open whatsapp and send a message to ",
                "open whatsapp and send the message to ",
                "open whatsapp and send message to ",
                "open whatsapp send a message to ",
                "open whatsapp send message to ",
                "open whatsapp and send a message saying ",
                "open whatsapp and send a message that ",
                "open whatsapp and send a message ",
                "open whatsapp and send ",
                "open whatsapp send ",
                "open whatsapp and chat with ",
                "open whatsapp chat with ",
                "open whatsapp and search for ",
                "open whatsapp and search ",
                "open whatsapp and message ",
                "open whatsapp message ",
                "open whatsapp and tell ",
                "open whatsapp and text ",
                "open whatsapp text ",
                "open whatsapp ",
                "send a whatsapp message to ",
                "send whatsapp message to ",
                "send a message on whatsapp to ",
                "send message on whatsapp to ",
                "send a message to ",
                "send message to ",
                "send a whatsapp to ",
                "send whatsapp to ",
                "search whatsapp for ",
                "find on whatsapp ",
                "chat with ",
                "whatsapp ",
                "message to ",
                "message ",
                "tell ",
                "text to ",
                "text ",
                "send ",
            ]:
                if working.startswith(p):
                    working = working[len(p):].strip()
                    if p.endswith((" to ", " with ", " for ")):
                        used_explicit_prep = True
                    break

        # Strip trailing platform qualifier ("... on whatsapp") before extracting recipient/body
        working = re.sub(r"\s+(?:on|in|via)\s+(?:whatsapp|telegram|slack|discord)$", "", working).strip()
        if working in {
            "send a message", "send message", "send a whatsapp", "send whatsapp",
            "a message", "message", "a whatsapp", "whatsapp", "chat",
        }:
            working = ""

        # Remove "a message saying" / "a message that" / "saying" / "that"
        recipient = None
        message = None

        delimiters = [
            " a whatsapp message saying ",
            " a whatsapp message that ",
            " a whatsapp saying ",
            " a whatsapp that ",
            " a whatsapp message ",
            " a whatsapp ",
            " a message saying ",
            " a message that ",
            " a message ",
            " saying that ",
            " saying ",
            " that ",
            " and tell him that ",
            " and tell him ",
            " and tell her that ",
            " and tell her ",
        ]

        for delim in delimiters:
            if delim in working:
                parts = working.split(delim, 1)
                recipient = parts[0].strip()
                message = parts[1].strip()
                break

        if not recipient:
            if used_explicit_prep:
                # e.g. "open whatsapp and send message to Rahul Patil" -> full name as recipient
                recipient = working.strip()
            else:
                # Case: "tell rahul hello" / "message rahul"
                parts = working.split()
                if parts:
                    recipient = parts[0].strip()
                    if len(parts) > 1 and not message:
                        message = " ".join(parts[1:]).strip()

        # Clean recipient
        if recipient:
            for noise in ["send ", "to ", "with ", "contact ", "friend "]:
                if recipient.lower().startswith(noise):
                    recipient = recipient[len(noise):].strip()
            # Clean trailing noise suffixes
            for noise_suffix in [" a whatsapp", " a message", " a text", " on whatsapp", " on telegram", " on slack"]:
                if recipient.lower().endswith(noise_suffix):
                    recipient = recipient[:-len(noise_suffix)].strip()
            # Clean trailing punctuation
            recipient = recipient.rstrip(".?!,")
            # Generic pronoun/noun placeholders ("someone", "anyone", "message") -> check context or ask user
            if recipient.lower() in {
                "him", "her", "them", "his", "his name", "her name",
            } and context and context.get("last_recipient"):
                recipient = str(context["last_recipient"]).strip()
            elif recipient.lower() in {
                "someone", "somebody", "anyone", "anybody",
                "a person", "person", "friend", "him", "her", "them", "his",
                "unknown", "message", "a message", "msg", "whatsapp", "on whatsapp", "chat", "text",
                "the search", "search", "now", "him now",
            }:
                recipient = None

        # Clean message
        if message:
            message = message.rstrip(".?!")
            # Preserve capitalization from raw command if possible
            lower_msg = message.lower()
            idx = raw.lower().find(lower_msg)
            if idx != -1:
                message = raw[idx:idx + len(lower_msg)]

        # Check if incomplete
        steps: list[ActionStep] = [
            ActionStep(
                tool_name="open_application",
                parameters={"application": platform.title()},
                description=f"Open {platform.title()} desktop application",
                risk_level=RiskLevel.LOW,
            ),
            ActionStep(
                tool_name="find_contact",
                parameters={"platform": platform, "name": recipient or "unknown"},
                description=f"Resolve contact '{recipient}' on {platform.title()}",
                risk_level=RiskLevel.LOW,
            ),
            ActionStep(
                tool_name="open_chat",
                parameters={"platform": platform, "recipient": recipient or "unknown"},
                description=f"Open conversation with {recipient}",
                risk_level=RiskLevel.LOW,
            ),
        ]

        if message:
            steps.append(
                ActionStep(
                    tool_name="prepare_message",
                    parameters={"platform": platform, "message": message},
                    description=f"Type message: '{message}'",
                    risk_level=RiskLevel.MEDIUM,
                )
            )
            steps.append(
                ActionStep(
                    tool_name="send_message",
                    parameters={"platform": platform, "recipient": recipient or "unknown", "message": message},
                    description=f"Dispatch message to {recipient}",
                    risk_level=RiskLevel.HIGH,
                )
            )
            steps.append(
                ActionStep(
                    tool_name="verify_action",
                    parameters={"expected_outcome": "message_delivered"},
                    description="Verify message appeared in chat history",
                    risk_level=RiskLevel.LOW,
                )
            )

        plan = ActionPlan(
            intent="send_message",
            platform=platform,
            recipient=recipient.title() if recipient else None,
            message=message,
            requires_confirmation=True,  # HIGH RISK action
            raw_command=raw,
            steps=steps,
            metadata={
                "incomplete": message is None or recipient is None,
                "chat_mode": is_chat_mode,
            },
        )
        return plan

    def _parse_send_email(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """
        Matches email commands like:
        - "email professor sharma that i'll submit the assignment tomorrow"
        - "send an email to john saying i'll be late"
        - "draft an email to hr"
        - "send the latest report to my professor"
        - "send my resume to hr"
        - "send email to john with subject report saying hello"
        """
        from ..platforms.gmail import generate_email_subject, locate_requested_file

        email_triggers = [
            "send an email", "send email", "send mail", "email ",
            "draft an email", "draft email", "draft mail", "draft a mail",
        ]
        is_email_command = any(tr in cmd for tr in email_triggers)

        file_send_keywords = ["resume", "cv", "report", "invoice", "assignment", "attachment", "document", "file", "presentation"]
        is_file_send = (
            not is_email_command
            and (cmd.startswith("send ") or cmd.startswith("mail "))
            and any(kw in cmd for kw in file_send_keywords)
            and (" to " in cmd)
            and not any(d in cmd for d in [" saying ", " that "])
        )

        if not is_email_command and not is_file_send:
            return None

        platform = "gmail"
        if "outlook" in cmd:
            platform = "outlook"

        recipient = None
        subject = None
        body = None
        attachments: list[str] = []

        if is_file_send:
            # Format: "send [my resume/the latest report] to [hr/my professor]"
            prefix_stripped = cmd.removeprefix("send ").removeprefix("mail ").strip()
            if " to " in prefix_stripped:
                file_query, rec_query = prefix_stripped.split(" to ", 1)
                file_query = file_query.strip()
                recipient = rec_query.strip()

                # Locate the requested file
                found_path = locate_requested_file(file_query)
                if found_path:
                    attachments.append(found_path)
                else:
                    # Provide virtual attachment path so confirmation and validation can trace it
                    clean_att_name = file_query.replace("my ", "").replace("the ", "").replace("latest ", "").strip().replace(" ", "_")
                    attachments.append(f"{clean_att_name}.pdf")

                clean_kw = file_query.replace("the ", "").strip()
                body = f"Please find attached {clean_kw}."
                subject = generate_email_subject(body=body, command=cmd, attachment=attachments[0] if attachments else None)

        else:
            working = cmd
            for p in [
                "open gmail and email to ", "open gmail and email ",
                "open outlook and email to ", "open outlook and email ",
                "open mail and email to ", "open mail and email ",
                "draft an email to ", "draft email to ", "draft a mail to ", "draft mail to ",
                "send an email to ", "send email to ", "send mail to ", "email to ", "email "
            ]:
                if working.startswith(p):
                    working = working[len(p):].strip()
                    break

            if "with subject " in working:
                rec_part, rest = working.split("with subject ", 1)
                recipient = rec_part.strip()
                if " saying " in rest:
                    subject, body = rest.split(" saying ", 1)
                elif " that " in rest:
                    subject, body = rest.split(" that ", 1)
                else:
                    subject = rest.strip()
            elif " saying " in working:
                recipient, body = working.split(" saying ", 1)
            elif " that " in working:
                recipient, body = working.split(" that ", 1)
            elif " about " in working:
                recipient, rest = working.split(" about ", 1)
                if " saying " in rest:
                    subject, body = rest.split(" saying ", 1)
                else:
                    subject = rest
                    body = f"Regarding {subject}."
            else:
                recipient = working.strip()

        # Clean recipient
        if recipient:
            recipient = recipient.rstrip(".?!,")
            for noise in ["to ", "contact ", "friend "]:
                if recipient.lower().startswith(noise):
                    recipient = recipient[len(noise):].strip()
            if recipient.lower() == "hr":
                recipient = "HR"
            else:
                recipient = recipient.title()

        # Clean body and restore original casing
        if body:
            body = body.rstrip(".?!")
            lower_body = body.lower()
            idx = raw.lower().find(lower_body)
            if idx != -1:
                body = raw[idx:idx + len(lower_body)].strip()

        # Generate intelligent subject if not explicitly specified
        if not subject:
            subject = generate_email_subject(body=body, command=cmd, attachment=attachments[0] if attachments else None)

        # Build steps
        steps: list[ActionStep] = [
            ActionStep(
                tool_name="open_application",
                parameters={"application": "Gmail" if platform == "gmail" else "Outlook"},
                description=f"Launch email client ({'Gmail' if platform == 'gmail' else platform.title()})",
                risk_level=RiskLevel.LOW,
            )
        ]

        for att in attachments:
            steps.append(
                ActionStep(
                    tool_name="attach_file",
                    parameters={"file_path": att},
                    description=f"Attach file {att.split('/')[-1].split(chr(92))[-1]}",
                    risk_level=RiskLevel.LOW,
                )
            )

        steps.append(
            ActionStep(
                tool_name="send_email",
                parameters={
                    "provider": platform,
                    "recipient": recipient or "unknown",
                    "subject": subject,
                    "body": body or "",
                    "attachments": attachments,
                },
                description=f"Send email to {recipient} with subject '{subject}'",
                risk_level=RiskLevel.HIGH,
            )
        )

        steps.append(
            ActionStep(
                tool_name="verify_action",
                parameters={"expected_outcome": "email_sent_confirmation"},
                description="Verify email draft was sent successfully",
                risk_level=RiskLevel.LOW,
            )
        )

        return ActionPlan(
            intent="send_email",
            platform=platform,
            recipient=recipient,
            subject=subject,
            body=body,
            attachments=attachments,
            requires_confirmation=True,  # HIGH RISK action
            raw_command=raw,
            steps=steps,
            metadata={"incomplete": body is None or recipient is None},
        )

    def _parse_web_search(self, cmd: str, raw: str, context: Optional[dict[str, Any]] = None) -> Optional[ActionPlan]:
        """
        Matches web searches like:
        - "open chrome and search for hackathons in pune"
        - "open brave and search for hackathons in pune"
        - "search for hackathons in pune"
        - "google weather in pune"
        - "search youtube for python tutorials"
        """
        query = None
        browser = (context or {}).get("last_browser") or "chrome"

        # Detect browser from command
        if "brave" in cmd:
            browser = "brave"
        elif "edge" in cmd:
            browser = "edge"

        is_search = False
        if "search chrome for " in cmd:
            query = cmd.split("search chrome for ", 1)[1].strip()
            browser = "chrome"
            is_search = True
        elif "search on chrome for " in cmd:
            query = cmd.split("search on chrome for ", 1)[1].strip()
            browser = "chrome"
            is_search = True
        elif "search edge for " in cmd:
            query = cmd.split("search edge for ", 1)[1].strip()
            browser = "edge"
            is_search = True
        elif "search brave for " in cmd:
            query = cmd.split("search brave for ", 1)[1].strip()
            browser = "brave"
            is_search = True
        elif "open chrome and search for " in cmd:
            query = cmd.split("open chrome and search for ", 1)[1].strip()
            browser = "chrome"
            is_search = True
        elif "open chrome and search " in cmd:
            query = cmd.split("open chrome and search ", 1)[1].strip()
            browser = "chrome"
            is_search = True
        elif "open brave and search for " in cmd:
            query = cmd.split("open brave and search for ", 1)[1].strip()
            browser = "brave"
            is_search = True
        elif "open brave and search " in cmd:
            query = cmd.split("open brave and search ", 1)[1].strip()
            browser = "brave"
            is_search = True
        elif "open edge and search for " in cmd:
            query = cmd.split("open edge and search for ", 1)[1].strip()
            browser = "edge"
            is_search = True
        elif "open edge and search " in cmd:
            query = cmd.split("open edge and search ", 1)[1].strip()
            browser = "edge"
            is_search = True
        elif "search for " in cmd:
            query = cmd.split("search for ", 1)[1].strip()
            is_search = True
        elif "search " in cmd:
            query = cmd.split("search ", 1)[1].strip()
            is_search = True
        elif "google " in cmd:
            query = cmd.split("google ", 1)[1].strip()
            is_search = True
        elif "look up " in cmd:
            query = cmd.split("look up ", 1)[1].strip()
            is_search = True

        if not is_search or not query:
            return None

        for prefix in ["chrome for ", "edge for ", "brave for ", "google for ", "for "]:
            if query.lower().startswith(prefix):
                query = query[len(prefix):].strip()

        # Clean query and preserve casing from raw command
        query = query.rstrip(".?!")
        lower_q = query.lower()
        idx = raw.lower().find(lower_q)
        if idx != -1:
            query = raw[idx:idx + len(lower_q)].rstrip(".?!")

        # Map browser name to display name for the open_application step
        browser_app_names = {
            "chrome": "Google Chrome",
            "brave": "Brave Browser",
            "edge": "Microsoft Edge",
        }
        app_name = browser_app_names.get(browser, "Google Chrome")

        steps = [
            ActionStep(
                tool_name="open_application",
                parameters={"application": app_name},
                description=f"Launch {browser.title()} browser",
                risk_level=RiskLevel.LOW,
            ),
            ActionStep(
                tool_name="search_web",
                parameters={"query": query, "browser": browser},
                description=f"Search web for '{query}'",
                risk_level=RiskLevel.LOW,
            ),
        ]

        return ActionPlan(
            intent="web_search",
            platform=browser,
            query=query,
            requires_confirmation=False,  # LOW RISK action
            raw_command=raw,
            steps=steps,
        )

    def _parse_open_result(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """
        Matches contextual browser search-result selection:
        - "open the first result"
        - "open the second result"
        - "open third link"
        - "open result 2"
        """
        ordinals = {
            "first": 1, "1st": 1, "one": 1,
            "second": 2, "2nd": 2, "two": 2,
            "third": 3, "3rd": 3, "three": 3,
            "fourth": 4, "4th": 4, "four": 4,
            "fifth": 5, "5th": 5, "five": 5,
            "sixth": 6, "6th": 6,
            "seventh": 7, "7th": 7,
            "eighth": 8, "8th": 8,
            "ninth": 9, "9th": 9,
            "tenth": 10, "10th": 10,
        }
        m = re.search(
            r"\b(?:open|click|select|choose)\s+(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|sixth|6th|seventh|7th|eighth|8th|ninth|9th|tenth|10th|\d+)\s+(?:result|link|item|option)\b"
            r"|\b(?:open|click|select)\s+(?:result|link)\s+(?:#|number\s+)?(\d+|first|second|third|fourth|fifth)\b",
            cmd,
        )
        if not m:
            return None
        tok = (m.group(1) or m.group(2) or "1").lower().strip()
        idx = ordinals.get(tok)
        if idx is None:
            try:
                idx = max(1, int(tok))
            except ValueError:
                idx = 1

        steps = [
            ActionStep(
                tool_name="open_result",
                parameters={"index": idx},
                description=f"Opening result #{idx}",
                risk_level=RiskLevel.LOW,
            )
        ]
        return ActionPlan(
            intent="browser_result",
            platform="chrome",
            query=str(idx),
            requires_confirmation=False,
            raw_command=raw,
            steps=steps,
        )

    def _parse_play_music(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """
        Matches music playback commands:
        - "open spotify and play arijit singh"
        - "play music on spotify"
        - "play arijit singh on spotify"
        - "play music"
        """
        triggers = ["play music", "play songs", "play a song", "play track"]
        is_music = (
            any(tr in cmd for tr in triggers)
            or ("play " in cmd and any(p in cmd for p in ["spotify", "youtube", "music", "song"]))
            or cmd.startswith("open spotify and play")
        )
        if not is_music:
            return None

        platform = "spotify"
        if "youtube" in cmd:
            platform = "youtube"

        working = cmd
        for p in [
            "open spotify and play ",
            "open youtube and play ",
            "play music on spotify",
            "play music on youtube",
            "play songs on spotify",
            "play songs on youtube",
            "play a song on spotify",
            "play a song on youtube",
            "play music",
            "play songs",
            "play a song",
        ]:
            if working.startswith(p):
                working = working[len(p):].strip()
                break

        query = "music"
        clean_working = working.strip(".?! ")
        if clean_working:
            for noise in ["on spotify", "on youtube", "in spotify", "in youtube"]:
                if clean_working.endswith(noise):
                    clean_working = clean_working[:-len(noise)].strip()
            if clean_working.startswith("play "):
                clean_working = clean_working[5:].strip()
            clean_working = clean_working.strip(".?! ")
            if clean_working and clean_working not in ("music", "songs", "a song", "track"):
                query = clean_working
            else:
                query = "music"

        # Restore original casing
        lower_q = query.lower()
        idx = raw.lower().find(lower_q)
        if idx != -1:
            query = raw[idx:idx + len(lower_q)].strip(".?! ")

        app_name = "Spotify" if platform == "spotify" else "Google Chrome"
        steps = [
            ActionStep(
                tool_name="open_application",
                parameters={"application": app_name},
                description=f"Open {app_name}",
                risk_level=RiskLevel.LOW,
            ),
            ActionStep(
                tool_name="play_music",
                parameters={"platform": platform, "query": query, "action": "play"},
                description=f"Play '{query}' on {platform.title()}",
                risk_level=RiskLevel.LOW,
            ),
            ActionStep(
                tool_name="verify_action",
                parameters={"expected_outcome": "music_playing"},
                description="Verify music playback",
                risk_level=RiskLevel.LOW,
            ),
        ]

        return ActionPlan(
            intent="play_music",
            platform=platform,
            query=query,
            requires_confirmation=False,
            raw_command=raw,
            steps=steps,
        )

    def _parse_universal_open_and_action(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """
        Matches universal 'Open [platform] and [action]' pattern:
        - "open whatsapp and message rahul"
        - "open gmail and email professor sharma"
        - "open chrome and search for hackathons"
        - "open spotify and play arijit singh"
        - "open github and show my repositories"
        """
        if not (cmd.startswith("open ") and " and " in cmd):
            return None

        body = cmd[5:].strip()
        parts = body.split(" and ", 1)
        if len(parts) != 2:
            return None

        platform_str, action_str = parts[0].strip(), parts[1].strip()

        # Delegate according to platform and action
        if platform_str in ("whatsapp", "telegram", "discord", "slack"):
            return self._parse_send_message(cmd, raw)

        if platform_str in ("gmail", "outlook", "mail"):
            return self._parse_send_email(cmd, raw)

        if platform_str in ("chrome", "edge", "brave") and ("search" in action_str or "find" in action_str):
            return self._parse_web_search(cmd, raw)

        if platform_str in ("spotify", "youtube") and ("play" in action_str or "listen" in action_str):
            return self._parse_play_music(cmd, raw)

        if platform_str == "github":
            steps = [
                ActionStep(
                    tool_name="open_application",
                    parameters={"application": "Google Chrome"},
                    description="Open Browser",
                    risk_level=RiskLevel.LOW,
                ),
                ActionStep(
                    tool_name="open_repository",
                    parameters={"platform": "github", "repo_name": action_str},
                    description=f"GitHub action: {action_str}",
                    risk_level=RiskLevel.LOW,
                ),
                ActionStep(
                    tool_name="verify_action",
                    parameters={"expected_outcome": "github_repositories_opened"},
                    description="Verify GitHub repositories",
                    risk_level=RiskLevel.LOW,
                ),
            ]
            return ActionPlan(
                intent="browser_automation",
                platform="browser",
                query=action_str,
                requires_confirmation=False,
                raw_command=raw,
                steps=steps,
            )

        if platform_str in ("file explorer", "explorer"):
            folder_target = action_str.replace("show ", "").replace("open ", "").strip()
            steps = [
                ActionStep(
                    tool_name="open_folder",
                    parameters={"folder": folder_target},
                    description=f"Open {folder_target} in File Explorer",
                    risk_level=RiskLevel.LOW,
                ),
                ActionStep(
                    tool_name="verify_action",
                    parameters={"expected_outcome": f"folder_{folder_target}_opened"},
                    description=f"Verify {folder_target} opened in Explorer",
                    risk_level=RiskLevel.LOW,
                ),
            ]
            return ActionPlan(
                intent="open_folder",
                platform="explorer",
                query=folder_target,
                requires_confirmation=False,
                raw_command=raw,
                steps=steps,
            )

        return None

    def _parse_browser_automation(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """
        Matches general browser automation requests like:
        - "open github and open my repository"
        - "go to youtube and search for java tutorials"
        - "search youtube for java dsa"
        - "open the vit website"
        - "find the registration page for this hackathon"
        - "purchase the item on amazon"
        - "submit application for the hackathon"
        - "delete repository on github"
        """
        # Standard web search commands take precedence in web_search
        if (
            cmd.startswith("open chrome and search")
            or cmd.startswith("open edge and search")
            or cmd.startswith("open brave and search")
            or cmd.startswith("search chrome for")
            or cmd.startswith("search edge for")
            or cmd.startswith("search brave for")
            or cmd.startswith("search on chrome for")
            or cmd.startswith("search on edge for")
            or cmd.startswith("search on brave for")
        ):
            return None
        if (cmd.startswith("search for ") or cmd.startswith("google ") or cmd.startswith("look up ")) and not any(
            p in cmd for p in ["youtube", "github", "vit", "website", "repo", "registration"]
        ):
            return None

        browser_keywords = [
            "youtube", "github", "website", "web page", "webpage",
            "registration page", "register for", "login to", "navigate to",
            "go to ", "browser", "repository", "repo", "hackathon",
        ]
        sensitive_keywords = [
            "purchase", "checkout", "buy now", "submit application",
            "apply now", "publish post", "delete repository", "delete content",
        ]

        is_browser = any(kw in cmd for kw in browser_keywords) or any(kw in cmd for kw in sensitive_keywords)
        if not is_browser:
            return None

        from ..browser.safety import BrowserSafetyManager
        requires_confirm, category, warning = BrowserSafetyManager.check_action(
            action_type="browser_action",
            target_label=cmd,
        )

        steps = [
            ActionStep(
                tool_name="open_application",
                parameters={"application": "Google Chrome"},
                description="Launch Chrome browser",
                risk_level=RiskLevel.LOW,
            ),
            ActionStep(
                tool_name="browser_agent",
                parameters={"goal": raw},
                description=f"Execute browser automation goal: '{raw}'",
                risk_level=RiskLevel.HIGH if requires_confirm else RiskLevel.LOW,
            ),
        ]

        return ActionPlan(
            intent="browser_automation",
            platform="browser",
            query=raw,
            requires_confirmation=requires_confirm,
            raw_command=raw,
            steps=steps,
            metadata={"category": category, "warning": warning} if requires_confirm else {},
        )

    def _parse_close_app(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """Matches close application commands: 'close chrome', 'exit vs code', 'close spotify'."""
        triggers = ["close ", "exit ", "quit ", "terminate ", "kill "]
        matched_p = None
        for p in triggers:
            if cmd.startswith(p):
                matched_p = p
                break
        if not matched_p:
            return None

        target = cmd.removeprefix(matched_p).strip().rstrip(".?!")
        if not target or target in ("window", "app", "application"):
            target = "active window"

        app_name = target.title()
        if target in ["vs code", "vscode"]:
            app_name = "Visual Studio Code"
        elif target in ["chrome", "google chrome"]:
            app_name = "Google Chrome"

        steps = [
            ActionStep(
                tool_name="close_application",
                parameters={"application": app_name},
                description=f"Close {app_name}",
                risk_level=RiskLevel.LOW,
            )
        ]
        return ActionPlan(
            intent="close_application",
            platform="windows",
            application=app_name,
            requires_confirmation=False,
            raw_command=raw,
            steps=steps,
        )

    def _parse_type_text(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """Matches typing commands: 'type hello', 'write test'."""
        if not cmd.startswith("type ") and not cmd.startswith("write "):
            return None
        # Avoid messaging commands like 'write text to alex'
        if any(kw in cmd for kw in [" to ", " saying ", " that ", " a letter", " an email"]):
            return None

        p = "type " if cmd.startswith("type ") else "write "
        idx = raw.lower().find(p)
        text_to_type = raw[idx + len(p):].strip().rstrip(".?!")
        if text_to_type.startswith(('"', "'")) and text_to_type.endswith(('"', "'")):
            text_to_type = text_to_type[1:-1]

        steps = [
            ActionStep(
                tool_name="type_text",
                parameters={"text": text_to_type},
                description=f"Type '{text_to_type}'",
                risk_level=RiskLevel.MEDIUM,
            )
        ]
        return ActionPlan(
            intent="type_text",
            platform="windows",
            message=text_to_type,
            requires_confirmation=False,
            raw_command=raw,
            steps=steps,
        )

    def _parse_press_key(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """Matches keyboard key commands: 'press enter', 'hit enter', 'press tab'."""
        triggers = ["press ", "hit "]
        matched_p = None
        for p in triggers:
            if cmd.startswith(p):
                matched_p = p
                break
        if not matched_p:
            return None

        key = cmd.removeprefix(matched_p).strip().rstrip(".?!")
        if key.startswith("key "):
            key = key.removeprefix("key ").strip()

        steps = [
            ActionStep(
                tool_name="press_key",
                parameters={"key": key},
                description=f"Press key '{key}'",
                risk_level=RiskLevel.MEDIUM,
            )
        ]
        return ActionPlan(
            intent="press_key",
            platform="windows",
            query=key,
            requires_confirmation=False,
            raw_command=raw,
            steps=steps,
        )

    def _parse_screen_observation(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """Matches screen analysis and observation queries."""
        triggers = [
            "observe screen", "inspect screen", "read screen", "read my screen",
            "look at my screen", "what's on my screen", "what is on my screen",
            "analyze screen", "describe my screen", "take screenshot"
        ]
        if any(tr in cmd for tr in triggers):
            tool_name = "observe_screen" if "observe" in cmd or "inspect" in cmd else "read_screen"
            steps = [
                ActionStep(
                    tool_name=tool_name,
                    parameters={"query": "Describe visible screen content"} if tool_name == "read_screen" else {},
                    description="Inspect active window, buttons, and controls",
                    risk_level=RiskLevel.LOW,
                )
            ]
            return ActionPlan(
                intent="observe_screen" if tool_name == "observe_screen" else "read_screen",
                platform="desktop",
                requires_confirmation=False,
                raw_command=raw,
                steps=steps,
            )
        return None

    def _parse_open_app_or_url(self, cmd: str, raw: str) -> Optional[ActionPlan]:
        """
        Matches application launching:
        - "open vs code"
        - "open spotify"
        - "open chrome"
        - "open file explorer"
        """
        if not cmd.startswith("open ") and not cmd.startswith("launch "):
            return None

        target = cmd.removeprefix("open ").removeprefix("launch ").strip().rstrip(".?!")

        # Map friendly name
        app_name = target.title()
        if target in ["vs code", "vscode"]:
            app_name = "Visual Studio Code"
        elif target in ["chrome", "google chrome"]:
            app_name = "Google Chrome"
        elif target in ["edge", "ms edge"]:
            app_name = "Microsoft Edge"

        steps = [
            ActionStep(
                tool_name="open_application",
                parameters={"application": app_name},
                description=f"Open {app_name}",
                risk_level=RiskLevel.LOW,
            )
        ]

        return ActionPlan(
            intent="open_application",
            platform="windows",
            application=app_name,
            requires_confirmation=False,
            raw_command=raw,
            steps=steps,
        )

    def _create_generic_plan(self, cmd: str, raw: str) -> ActionPlan:
        """Generic fallback plan."""
        return ActionPlan(
            intent="unknown",
            raw_command=raw,
            requires_confirmation=False,
            steps=[],
        )
