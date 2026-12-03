"""
Jarvis Browser Automation — General Browser Automation Agent
Implements the autonomous browser agent loop:
PLAN -> ACT -> OBSERVE -> VERIFY -> NEXT ACTION

Works with common platforms (Google, YouTube, GitHub, VIT) and unfamiliar generic websites.
Enforces safety confirmation for purchases, applications, publishing, and deletions.
"""

from __future__ import annotations
import os
import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Optional

from .dom import DOMElement, DOMParser, PageObservation
from .tools import BrowserTools
from .safety import BrowserSafetyManager


@dataclass
class BrowserStep:
    """A single sub-action inside a multi-step browser plan."""
    action: str  # open_browser, navigate, find_element, type_text, click, scroll, verify, observe
    parameters: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    status: str = "pending"  # pending, executed, verified, failed, blocked_for_confirmation
    result: Optional[str] = None
    observation: Optional[dict[str, Any]] = None


@dataclass
class BrowserAgentResult:
    """Final outcome of executing a browser goal."""
    success: bool
    goal: str
    steps_executed: list[BrowserStep] = field(default_factory=list)
    final_url: str = ""
    page_title: str = ""
    message: str = ""
    requires_confirmation: bool = False
    confirmation_prompt: Optional[str] = None
    sensitive_category: Optional[str] = None


class BrowserAgent:
    """
    General-purpose browser agent that decomposes natural language requests
    into iterative browser actions with observation and verification at each step.
    """

    KNOWN_SITES: dict[str, str] = {
        "youtube": "https://www.youtube.com",
        "github": "https://github.com",
        "google": "https://www.google.com",
        "vit": "https://vit.ac.in",
        "vit website": "https://vit.ac.in",
        "hackathon": "https://devpost.com",
    }

    def __init__(self, tools: Optional[BrowserTools] = None):
        self.tools = tools or BrowserTools()

    # ── AGENT LOOP: PLAN -> ACT -> OBSERVE -> VERIFY -> NEXT ACTION ───────────

    def execute_goal(self, goal: str) -> BrowserAgentResult:
        """
        Executes a high-level user goal through the agent loop:
        PLAN -> ACT -> OBSERVE -> VERIFY -> NEXT ACTION
        """
        clean_goal = goal.strip()

        # 1. PLAN: Decompose natural language goal into structured steps
        steps = self.plan_goal(clean_goal)
        executed_steps: list[BrowserStep] = []

        for step in steps:
            # Check safety confirmation before acting
            target_str = str(step.parameters.get("element", "") or step.parameters.get("query", ""))
            requires_confirm, category, warning = BrowserSafetyManager.check_action(
                action_type=step.action,
                target_label=target_str,
                url=self.tools.current_url,
                input_text=str(step.parameters.get("text", "")),
            )

            if requires_confirm:
                step.status = "blocked_for_confirmation"
                step.result = warning
                executed_steps.append(step)
                return BrowserAgentResult(
                    success=False,
                    goal=clean_goal,
                    steps_executed=executed_steps,
                    final_url=self.tools.current_url,
                    page_title=self.tools.current_observation.title if self.tools.current_observation else "",
                    message=warning or "Action requires confirmation.",
                    requires_confirmation=True,
                    confirmation_prompt=f"This action involves '{category}': {step.description}. Should I proceed?",
                    sensitive_category=category,
                )

            # 2. ACT: Execute the current step
            success, message = self._execute_step(step)
            step.result = message
            step.status = "executed" if success else "failed"

            # 3. OBSERVE: Inspect page state
            obs = self.tools.current_observation
            if obs:
                step.observation = obs.to_dict()

            # 4. VERIFY: Confirm expected outcome of this step
            if success and step.action in ["verify", "navigate", "search", "click", "type_text"]:
                expected = step.parameters.get("expected") or step.parameters.get("query")
                if expected:
                    verified, v_msg = self.tools.verify_page(expected)
                    if verified:
                        step.status = "verified"
                        step.result = f"{message} | {v_msg}"
                    else:
                        # Continue if soft verification, or report
                        step.result = f"{message} | Verification note: {v_msg}"

            executed_steps.append(step)

            # 5. NEXT ACTION: If a critical step fails, stop and report
            if not success and step.action not in ["find_element", "scroll"]:
                return BrowserAgentResult(
                    success=False,
                    goal=clean_goal,
                    steps_executed=executed_steps,
                    final_url=self.tools.current_url,
                    page_title=self.tools.current_observation.title if self.tools.current_observation else "",
                    message=f"Step failed: {step.description} ({message})",
                )

        final_obs = self.tools.current_observation
        final_url = final_obs.url if final_obs else self.tools.current_url
        final_title = final_obs.title if final_obs else ""

        return BrowserAgentResult(
            success=True,
            goal=clean_goal,
            steps_executed=executed_steps,
            final_url=final_url,
            page_title=final_title,
            message=f"Completed browser goal: '{clean_goal}'. Landed on {final_title} ({final_url}).",
        )

    def plan_goal(self, goal: str) -> list[BrowserStep]:
        """Decomposes a user goal into an ordered sequence of browser sub-actions."""
        g = goal.lower().strip()
        steps: list[BrowserStep] = []

        # Always ensure browser is open
        steps.append(
            BrowserStep(
                action="open_browser",
                parameters={"browser": "chrome"},
                description="Open Chrome browser",
            )
        )

        # Pattern 1: YouTube Search, e.g. "Go to YouTube and search for Java tutorials"
        if "youtube" in g and ("search" in g or "find" in g or "look for" in g):
            query = self._extract_search_query(g, platform="youtube")
            steps.append(
                BrowserStep(
                    action="navigate",
                    parameters={"url": "https://www.youtube.com", "expected": "YouTube"},
                    description="Navigate to YouTube",
                )
            )
            steps.append(
                BrowserStep(
                    action="find_element",
                    parameters={"element": "searchbox"},
                    description="Find YouTube search box",
                )
            )
            steps.append(
                BrowserStep(
                    action="type_text",
                    parameters={"element": "searchbox", "text": query, "submit": True},
                    description=f"Type '{query}' and submit search",
                )
            )
            steps.append(
                BrowserStep(
                    action="verify",
                    parameters={"expected": query},
                    description=f"Verify search results for '{query}'",
                )
            )
            return steps

        # Pattern 2: GitHub Repository, e.g. "Open GitHub and open my repository"
        if "github" in g:
            steps.append(
                BrowserStep(
                    action="navigate",
                    parameters={"url": "https://github.com", "expected": "GitHub"},
                    description="Navigate to GitHub",
                )
            )
            if "repository" in g or "repo" in g:
                repo_target = "my-repo" if "my" in g else "Repositories"
                steps.append(
                    BrowserStep(
                        action="click",
                        parameters={"element": repo_target, "expected": "repo"},
                        description=f"Click on {repo_target}",
                    )
                )
            return steps

        # Pattern 3: Specific Website, e.g. "Open the VIT website"
        if "vit" in g:
            steps.append(
                BrowserStep(
                    action="navigate",
                    parameters={"url": "https://vit.ac.in", "expected": "VIT"},
                    description="Navigate to VIT website",
                )
            )
            if "hackathon" in g or "registration" in g:
                steps.append(
                    BrowserStep(
                        action="click",
                        parameters={"element": "registration", "expected": "Registration"},
                        description="Find and click registration link",
                    )
                )
            return steps

        # Pattern 4: Registration page search on unfamiliar/generic page, e.g. "Find the registration page for this hackathon"
        if "registration" in g or "register" in g or "apply" in g:
            steps.append(
                BrowserStep(
                    action="click",
                    parameters={"element": "registration", "expected": "Registration"},
                    description="Find and click registration/apply link on page",
                )
            )
            steps.append(
                BrowserStep(
                    action="verify",
                    parameters={"expected": "Registration"},
                    description="Verify registration page loaded",
                )
            )
            return steps

        # Pattern 5: Web search, e.g. "Open Chrome and search for hackathons in Pune"
        if "search for " in g or "google " in g or "search " in g:
            query = self._extract_search_query(g)
            steps.append(
                BrowserStep(
                    action="search",
                    parameters={"query": query, "expected": query},
                    description=f"Search Google for '{query}'",
                )
            )
            steps.append(
                BrowserStep(
                    action="verify",
                    parameters={"expected": query},
                    description=f"Verify search results for '{query}'",
                )
            )
            return steps

        # Pattern 6: Direct URL or generic navigation
        url_match = re.search(r"https?://\S+|www\.\S+", g)
        if url_match:
            url = url_match.group(0)
            steps.append(
                BrowserStep(
                    action="navigate",
                    parameters={"url": url, "expected": ""},
                    description=f"Navigate to {url}",
                )
            )
            return steps

        # Fallback: Google search the entire goal
        steps.append(
            BrowserStep(
                action="search",
                parameters={"query": goal, "expected": goal},
                description=f"Search web for '{goal}'",
            )
        )
        return steps

    # ── Internal Step Execution ────────────────────────────────────────────────

    def _execute_step(self, step: BrowserStep) -> tuple[bool, str]:
        act = step.action
        params = step.parameters

        if act == "open_browser":
            ok = self.tools.open_browser(params.get("browser", "chrome"))
            return ok, "Browser launched."

        elif act == "navigate":
            ok = self.tools.navigate(params["url"])
            return ok, f"Navigated to {params['url']}"

        elif act == "search":
            ok = self.tools.search(params["query"], engine=params.get("engine", "google"))
            return ok, f"Searched for '{params['query']}'"

        elif act == "click":
            ok, msg = self.tools.click(params["element"])
            return ok, msg

        elif act == "type_text":
            ok, msg = self.tools.type_text(
                element=params["element"],
                text=params["text"],
                submit=params.get("submit", False),
            )
            return ok, msg

        elif act == "scroll":
            ok = self.tools.scroll(params.get("direction", "down"), params.get("amount", 3))
            return ok, "Scrolled page."

        elif act == "verify":
            ok, msg = self.tools.verify_page(params["expected"])
            return ok, msg

        elif act == "find_element":
            el = self.tools.find_element(params["element"])
            if el:
                return True, f"Found element '{el.display_label}' (selector: {el.selector})"
            return False, f"Element '{params['element']}' not found on page."

        return False, f"Unknown action: {act}"

    def _extract_search_query(self, cmd: str, platform: str = "") -> str:
        clean = cmd.rstrip(".?!")
        for kw in [
            "search youtube for ",
            "search google for ",
            "search for ",
            "look up ",
            "search ",
            "google ",
        ]:
            if kw in clean:
                return clean.split(kw, 1)[1].strip()
        return clean.replace("youtube", "").replace("chrome", "").strip()

    def _extract_after_keywords(self, text: str, keywords: list[str]) -> Optional[str]:
        clean = text.rstrip(".?!")
        for kw in keywords:
            if kw in clean:
                parts = clean.split(kw, 1)
                val = parts[1].strip().rstrip(".?!")
                if val:
                    return val
        return None


class MockBrowserAgent(BrowserAgent):
    """
    Test and simulation BrowserAgent with pre-loaded mock DOMs for:
    - Google
    - YouTube
    - GitHub
    - VIT website
    - Generic Hackathon site
    Enables 100% deterministic, offline automated testing.
    """

    MOCK_PAGES: dict[str, str] = {
        "https://www.google.com": """
            <html>
                <head><title>Google</title></head>
                <body>
                    <input id="q" name="q" placeholder="Search Google" type="text" />
                    <button id="btnK" type="submit">Google Search</button>
                </body>
            </html>
        """,
        "https://www.youtube.com": """
            <html>
                <head><title>YouTube</title></head>
                <body>
                    <input id="search" name="search_query" placeholder="Search" type="text" />
                    <button id="search-icon-legacy" aria-label="Search">Search</button>
                    <div id="results">Welcome to YouTube</div>
                </body>
            </html>
        """,
        "https://github.com": """
            <html>
                <head><title>GitHub: Let's build from here</title></head>
                <body>
                    <input name="q" placeholder="Search or jump to..." type="text" />
                    <a id="user-repo" href="/user/my-repo">my-repo</a>
                    <a href="/repositories">Repositories</a>
                </body>
            </html>
        """,
        "https://vit.ac.in": """
            <html>
                <head><title>Vellore Institute of Technology - VIT</title></head>
                <body>
                    <h1>Welcome to VIT</h1>
                    <nav>
                        <a href="/admissions">Admissions</a>
                        <a href="/academics">Academics</a>
                        <a id="hackathon-reg" href="/hackathon/register">Hackathon Registration</a>
                    </nav>
                </body>
            </html>
        """,
        "https://vit.ac.in/hackathon/register": """
            <html>
                <head><title>VIT Hackathon Registration Page</title></head>
                <body>
                    <h1>Register for Hackathon</h1>
                    <form action="/submit">
                        <input name="applicant_name" placeholder="Full Name" type="text" />
                        <button type="submit">Submit Application</button>
                    </form>
                </body>
            </html>
        """,
    }

    def __init__(self):
        tools = BrowserTools(headless=True)
        super().__init__(tools)

    def _execute_step(self, step: BrowserStep) -> tuple[bool, str]:
        act = step.action
        params = step.parameters

        if act == "navigate":
            url = params["url"]
            if "youtube.com/results" in url:
                parsed = urllib.parse.urlparse(url)
                qs = urllib.parse.parse_qs(parsed.query)
                q_val = qs.get("search_query", [""])[0]
                matched_html = f"<html><head><title>{q_val} - YouTube</title></head><body><h1>YouTube Search Results for {q_val}</h1><p>Top video for {q_val}.</p></body></html>"
            elif "google.com/search" in url:
                parsed = urllib.parse.urlparse(url)
                qs = urllib.parse.parse_qs(parsed.query)
                q_val = qs.get("q", [""])[0]
                matched_html = f"<html><head><title>{q_val} - Google Search</title></head><body><h1>Results for {q_val}</h1><p>Top result matching {q_val}.</p></body></html>"
            else:
                matched_html = None
                for mock_url, html in self.MOCK_PAGES.items():
                    if mock_url in url or url in mock_url:
                        matched_html = html
                        break

            if not matched_html:
                # Generic synthetic page
                matched_html = f"<html><head><title>Page at {url}</title></head><body><h1>Content</h1><a href='/rules'>Event Rules</a><a href='/register'>Register</a></body></html>"

            self.tools.current_url = url
            self.tools.current_observation = DOMParser.parse_html(matched_html, url=url)
            return True, f"Navigated to {url}"

        elif act == "search":
            q = params["query"]
            mock_html = f"<html><head><title>{q} - Search Results</title></head><body><h1>Results for {q}</h1><p>Top result matching {q}.</p></body></html>"
            search_url = f"https://www.google.com/search?q={urllib.parse.quote(q)}"
            self.tools.current_url = search_url
            self.tools.current_observation = DOMParser.parse_html(mock_html, url=search_url)
            return True, f"Searched for '{q}'"

        elif act == "type_text":
            text = params["text"]
            submit = params.get("submit", False)
            if submit:
                if "youtube.com" in self.tools.current_url:
                    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(text)}"
                    mock_html = f"<html><head><title>{text} - YouTube</title></head><body><h1>Results for {text}</h1></body></html>"
                    self.tools.current_url = search_url
                    self.tools.current_observation = DOMParser.parse_html(mock_html, url=search_url)
                    return True, f"Typed '{text}' and submitted YouTube search"
                elif "github.com" in self.tools.current_url:
                    search_url = f"https://github.com/search?q={urllib.parse.quote_plus(text)}"
                    mock_html = f"<html><head><title>Search: {text} - GitHub</title></head><body><h1>Results for {text}</h1></body></html>"
                    self.tools.current_url = search_url
                    self.tools.current_observation = DOMParser.parse_html(mock_html, url=search_url)
                    return True, f"Typed '{text}' and submitted GitHub search"
                else:
                    return self._execute_step(BrowserStep(action="search", parameters={"query": text}))
            return super()._execute_step(step)

        elif act == "click":
            target = params["element"]
            # Check safety
            requires_confirm, category, warning = BrowserSafetyManager.check_action(
                action_type="click",
                target_label=str(target),
                url=self.tools.current_url,
            )
            if requires_confirm:
                return False, f"SAFETY_CONFIRMATION_REQUIRED: {warning}"

            # If target is registration on VIT
            if "vit.ac.in" in self.tools.current_url and ("registration" in str(target).lower() or "register" in str(target).lower()):
                reg_url = "https://vit.ac.in/hackathon/register"
                self.tools.current_url = reg_url
                self.tools.current_observation = DOMParser.parse_html(self.MOCK_PAGES[reg_url], url=reg_url)
                return True, f"Navigated to registration page: {reg_url}"

            # If target is github repository
            if "github.com" in self.tools.current_url and ("repo" in str(target).lower() or "my-repo" in str(target).lower()):
                repo_url = "https://github.com/user/my-repo"
                repo_html = "<html><head><title>user/my-repo: My Repository</title></head><body><h1>my-repo</h1><p>Repository contents</p></body></html>"
                self.tools.current_url = repo_url
                self.tools.current_observation = DOMParser.parse_html(repo_html, url=repo_url)
                return True, f"Navigated to repository: {repo_url}"

            return super()._execute_step(step)

        return super()._execute_step(step)
