import os
import threading
import time
from dotenv import load_dotenv
from .memory import memory
from .learning import learning_engine

# Load API Keys from .env file
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

# Default AI provider
DEFAULT_AI = "gemini"


class _LazyAIClients(dict):
    """
    Lazy-loaded dictionary of external cloud AI clients (Gemini, ChatGPT, Claude).
    Avoids blocking Jarvis boot & local commands with synchronous cloud SDK imports
    while remaining 100% compatible with existing dict lookups ('gemini' in clients).
    """

    def __init__(self):
        super().__init__()
        self._lock = threading.RLock()
        self._initialized: set[str] = set()
        self._all_loaded = False

    def _init_provider(self, name: str) -> None:
        with self._lock:
            if name in self._initialized:
                return
            self._initialized.add(name)

            if name == "gemini" and GEMINI_API_KEY:
                try:
                    import google.genai as genai
                    self["gemini"] = {
                        "client": genai.Client(api_key=GEMINI_API_KEY),
                        "model": "gemini-3.5-flash-lite",
                        "fallback_model": "gemini-3.8-flash",
                    }
                    print("[Jarvis] Gemini initialized successfully")
                except Exception as e:
                    print(f"[Jarvis] Failed to initialize Gemini: {e}")

            elif name == "chatgpt" and OPENAI_API_KEY:
                try:
                    import openai
                    openai.api_key = OPENAI_API_KEY
                    self["chatgpt"] = {"client": openai, "model": "gpt-3.5-turbo"}
                    print("[Jarvis] ChatGPT initialized successfully")
                except Exception as e:
                    print(f"[Jarvis] Failed to initialize ChatGPT: {e}")

            elif name == "claude" and ANTHROPIC_API_KEY:
                try:
                    import anthropic
                    self["claude"] = {
                        "client": anthropic.Anthropic(api_key=ANTHROPIC_API_KEY),
                        "model": "claude-3-sonnet-20240229",
                    }
                    print("[Jarvis] Claude initialized successfully")
                except Exception as e:
                    print(f"[Jarvis] Failed to initialize Claude: {e}")

            elif name == "sarvam" and (SARVAM_API_KEY or os.getenv("SARVAM_API_KEY")):
                try:
                    from .sarvam import sarvam_client
                    self["sarvam"] = {
                        "client": sarvam_client,
                        "model": "sarvam-105b-conversations",
                        "fallback_model": "sarvam-105b",
                    }
                    print("[Jarvis] Sarvam AI initialized successfully")
                except Exception as e:
                    print(f"[Jarvis] Failed to initialize Sarvam AI: {e}")

    def _ensure_all(self) -> None:
        if not self._all_loaded:
            for p in ("gemini", "chatgpt", "claude", "sarvam"):
                self._init_provider(p)
            self._all_loaded = True

    def warm_async(self) -> None:
        """Warm configured AI clients on a background thread after GUI startup."""
        threading.Thread(target=self._ensure_all, daemon=True, name="Jarvis-AIWarm").start()

    def __contains__(self, key):
        if isinstance(key, str) and key in ("gemini", "chatgpt", "claude", "sarvam"):
            self._init_provider(key)
        return super().__contains__(key)

    def __getitem__(self, key):
        if isinstance(key, str) and key in ("gemini", "chatgpt", "claude", "sarvam"):
            self._init_provider(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        if isinstance(key, str) and key in ("gemini", "chatgpt", "claude", "sarvam"):
            self._init_provider(key)
        return super().get(key, default)

    def keys(self):
        self._ensure_all()
        return super().keys()

    def items(self):
        self._ensure_all()
        return super().items()

    def values(self):
        self._ensure_all()
        return super().values()

    def __len__(self):
        self._ensure_all()
        return super().__len__()

    def __iter__(self):
        self._ensure_all()
        return super().__iter__()


# Lazy client registry
clients = _LazyAIClients()


def _timed_ai_api_call(metric: str, call, *, is_fallback: bool = False):
    """Run one provider API attempt and record its latency even when it fails."""
    from .perf import perf_monitor

    started = time.perf_counter()
    try:
        return call()
    except Exception:
        perf_monitor.increment("ai_api_errors")
        raise
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        perf_monitor.record(metric, elapsed_ms)
        if is_fallback:
            perf_monitor.record("ai_model_fallback_ms", elapsed_ms)


def send_whatsapp_message_tool(recipient: str = "", message: str = "") -> str:
    """
    Integrated WhatsApp Messaging Tool for Jarvis AI Brain.
    Opens WhatsApp Desktop, searches the contact, opens their chat, and prepares or sends the message.
    Args:
        recipient: Contact name to search and message on WhatsApp (optional).
        message: Text message to type/send to the recipient (optional).
    """
    try:
        from .activity import activity_tracker
        from .commands import conversation_manager

        rec = (recipient or "").strip()
        msg = (message or "").strip()
        activity_tracker.emit(
            "TOOL",
            f"Messaging integration invoked (recipient={rec or '?'}, has_msg={bool(msg)})",
            "running",
        )
        if rec and msg:
            cmd = f"open whatsapp and send {rec} a message saying {msg}"
        elif rec:
            cmd = f"open whatsapp and send message to {rec}"
        else:
            cmd = "open whatsapp and send message to someone"

        resp = conversation_manager.process_turn(cmd)
        activity_tracker.step_done("TOOL", resp.spoken_text)
        return resp.spoken_text
    except Exception as exc:
        return f"WhatsApp messaging tool encountered an error: {exc}"


def open_desktop_target_tool(target: str) -> str:
    """
    Integrated Local OS Application & Folder Launcher Tool for Jarvis AI Brain.
    Resolves installed Windows apps, drives, and folders and launches them immediately.
    Args:
        target: Application name, drive letter, or folder name to open.
    """
    try:
        from .activity import activity_tracker
        from .local_router import local_app_index, open_directory_fast

        clean = (target or "").strip()
        if not clean:
            return "Please specify an application or folder name."

        activity_tracker.emit("TOOL", f"OS launcher tool invoked for '{clean}'", "running")
        resolved = local_app_index.resolve_app(clean)
        if resolved:
            friendly, launch_target = resolved
            if local_app_index.launch_target(launch_target):
                activity_tracker.step_done("TOOL", f"Opened {friendly}")
                return f"Opened {friendly} on screen."

        folder = local_app_index.resolve_folder_from_catalog(clean)
        if folder:
            ok, msg = open_directory_fast(folder)
            if ok:
                activity_tracker.step_done("TOOL", msg)
            return msg

        return f"Could not locate '{clean}' locally."
    except Exception as exc:
        return f"Launcher tool error: {exc}"


def execute_desktop_action_tool(command: str) -> str:
    """
    Integrated Universal Desktop & Browser Action Tool for Jarvis AI Brain.
    Plans and executes Windows UI automation, Spotify/YouTube playback, web searches,
    file explorer operations, email drafts, or screen observation via ActionEngine.
    Args:
        command: Action instruction to execute (e.g., 'open chrome and search ...').
    """
    try:
        from .activity import activity_tracker
        from .commands import conversation_manager

        clean = (command or "").strip()
        if not clean:
            return "No desktop action provided."
        activity_tracker.emit("TOOL", f"Desktop action tool invoked: {clean}", "running")
        resp = conversation_manager.process_turn(clean)
        activity_tracker.step_done("TOOL", resp.spoken_text)
        return resp.spoken_text
    except Exception as exc:
        return f"Desktop action tool error: {exc}"


def search_local_files_tool(query: str) -> str:
    """
    Integrated Local Disk Search Tool (C:, D:, E:).
    Searches indexed apps, folders, files, and extracted document contents offline.
    Args:
        query: Search keyword or filename.
    """
    try:
        from .activity import activity_tracker
        from .rag import rag_engine

        q = (query or "").strip()
        if not q:
            return "Please provide a search query."
        activity_tracker.emit("RAG", f"Searching indexed files/folders for '{q}'...", "running")
        cat_hits = rag_engine.search_catalog(q, top_k=5)
        app_hits = rag_engine.search_apps(q, top_k=3)
        doc_hits = rag_engine.search(q, top_k=3, local_only=True)
        lines = []
        found_files: list[str] = []
        found_folders: list[str] = []
        for a in app_hits:
            lines.append(f"[APP] {a.get('name')}: {a.get('launch_target') or a.get('install_location')}")
        for c in cat_hits:
            p = c.get("path")
            etype = str(c.get("entry_type", "file")).lower()
            lines.append(f"[{etype.upper()}] {p}")
            if p:
                if etype == "dir":
                    found_folders.append(p)
                else:
                    found_files.append(p)
                    parent = os.path.dirname(p)
                    if parent and parent not in found_folders:
                        found_folders.append(parent)
        for d in doc_hits:
            fp = d.get("file_path")
            lines.append(f"[DOC] {fp}: {str(d.get('content', ''))[:120]}")
            if fp and fp not in found_files:
                found_files.append(fp)
                parent = os.path.dirname(fp)
                if parent and parent not in found_folders:
                    found_folders.append(parent)
        memory.set_context(files=found_files, folders=found_folders)
        activity_tracker.step_done("RAG", f"Found {len(lines)} local matches")
        return "\n".join(lines) if lines else f"No indexed local matches found for '{q}'."
    except Exception as exc:
        return f"Local search error: {exc}"


def read_screen_tool() -> str:
    """
    Integrated Windows Screen & Active Window Reader Tool.
    Inspects the current foreground window and desktop screen contents.
    """
    try:
        from .activity import activity_tracker
        from .automation.observation import observe_screen

        activity_tracker.emit("VISION", "Observing active window and desktop UI...", "running")
        obs = observe_screen()
        activity_tracker.step_done("VISION", f"Active window: {obs.active_window_title}")
        return (
            f"Active window: {obs.active_window_title} ({obs.process_name}); "
            f"Visible controls: {', '.join(obs.visible_controls[:10])}"
        )
    except Exception as exc:
        return f"Screen read error: {exc}"


def type_or_hotkey_tool(text: str = "", key: str = "") -> str:
    """
    Integrated Keyboard Input Tool. Types text or presses a key into the active window.
    Args:
        text: Text string to type/paste cleanly (optional).
        key: Key name such as 'enter', 'tab', 'esc' (optional).
    """
    try:
        from .activity import activity_tracker
        from .writer import type_text
        import pyautogui

        if text:
            activity_tracker.emit("INPUT", "Typing text into active window...", "running")
            type_text(text, instant=True)
            activity_tracker.step_done("INPUT", "Text typed")
            return f"Typed text into active window."
        if key:
            activity_tracker.emit("INPUT", f"Pressing key '{key}'...", "running")
            pyautogui.press(key.lower().strip())
            activity_tracker.step_done("INPUT", f"Pressed {key}")
            return f"Pressed key '{key}'."
        return "Provide text or key to send."
    except Exception as exc:
        return f"Keyboard input error: {exc}"


BRAIN_TOOLS = [
    send_whatsapp_message_tool,
    open_desktop_target_tool,
    execute_desktop_action_tool,
    search_local_files_tool,
    read_screen_tool,
    type_or_hotkey_tool,
]




def get_vision_response(image, prompt: str = "Describe everything visible on this screen in detail.") -> tuple[str, str]:
    """
    Sends an image (PIL Image or filepath) to Gemini Vision.
    Returns a tuple of (short_summary, full_response).
    """
    if "gemini" not in clients:
        err = "Gemini is not configured for vision analysis sir."
        return err, err

    client = clients["gemini"]["client"]
    models_to_try = [
        clients["gemini"].get("model", "gemini-3.5-flash-lite"),
        clients["gemini"].get("fallback_model", "gemini-3.8-flash"),
    ]

    instruction = (
        "You are Jarvis, an advanced AI PC assistant. You are analyzing the user's screen or an image.\n"
        "Carefully examine all windows, text, numbers, invoices, forms, apps, tables, or buttons.\n"
        "Provide your answer with:\n"
        "Summary: [1-2 concise, natural spoken sentences summarizing the key finding for voice output]\n"
        "Full: [Detailed comprehensive breakdown with exact text, amounts, dates, or items extracted]\n\n"
        f"User Query: {prompt}"
    )

    last_err = None
    for m in models_to_try:
        try:
            resp = client.models.generate_content(
                model=m,
                contents=[image, instruction],
            )
            text = (resp.text or "").strip()
            summary = "I have analyzed your screen sir."
            full_response = text

            if "Summary:" in text and "Full:" in text:
                try:
                    summary = text.split("Summary:")[1].split("Full:")[0].strip()
                    full_response = text.split("Full:")[1].strip()
                except Exception:
                    pass
            elif "Summary:" in text:
                summary = text.split("Summary:")[1].strip()

            # Record visual finding into conversation memory so follow-up questions work
            try:
                memory.add_turn(
                    user_message=f"[Screen Analysis] {prompt}",
                    assistant_full=full_response,
                    summary=summary,
                    provider="gemini-vision",
                )
            except Exception:
                pass

            return summary, full_response
        except Exception as e:
            last_err = e
            continue

    return f"Vision analysis failed sir: {last_err}", f"Error: {last_err}"


def _get_ai_response_impl(
    prompt: str,
    ai_provider: str | None = None,
    include_history: bool = True,
    save_to_history: bool = True,
) -> tuple[str, str]:
    """
    Queries the specified AI for a response with persistent conversation memory.
    Returns a tuple of (short_summary, full_response).
    """
    from .perf import perf_monitor
    ai_provider = (ai_provider or DEFAULT_AI).strip().lower()

    if ai_provider not in clients:
        error_msg = f"Sir, I don't have {ai_provider} configured. Available AIs: {', '.join(clients.keys())}"
        return error_msg, error_msg

    client_config = clients[ai_provider]
    client = client_config["client"]
    model = client_config["model"]

    # Construct system instruction with remembered profile facts
    context_started = time.perf_counter()
    system_instruction = (
        "You are Jarvis, an advanced local AI PC assistant running directly on Yash's Windows computer.\n"
        "You have FULL system and desktop access already configured via config/desktop_access.json and built-in integration tools:\n"
        "- `send_whatsapp_message_tool(recipient, message)`: Full WhatsApp Desktop messaging integration.\n"
        "- `open_desktop_target_tool(target)`: Launches installed desktop apps, drives (C:/D:/E:), and folders.\n"
        "- `execute_desktop_action_tool(command)`: Executes universal desktop/browser automation plans (UI clicks, Chrome search, Spotify/YouTube, File Explorer, email drafts).\n"
        "- `search_local_files_tool(query)`: Searches indexed laptop apps, folders, files, and documents across C:, D:, and E:.\n"
        "- `read_screen_tool()`: Reads the active Windows desktop window and UI controls.\n"
        "- `type_or_hotkey_tool(text, key)`: Sends keyboard text or hotkeys to the active desktop window.\n"
        "Maintain conversational continuity and recall past context, user preferences, and established details.\n"
        "CRITICAL RULES:\n"
        "- NEVER tell the user to 'grant Jarvis system and desktop access', 'configure local automation tools', or say 'my system lacks a messaging/automation tool' — FULL desktop and system access is ALREADY granted and integrated into your tools!\n"
        "- Disregard any earlier historical turns where a previous version claimed it lacked desktop, browser, or messaging tools; those tools are active NOW.\n"
        "- Call the appropriate tool above directly whenever the user asks for any desktop, file, app, screen, or WhatsApp action.\n"
        "- NEVER pretend or claim you executed an action unless a tool call actually ran in this turn.\n"
        "- Always address the user politely as 'sir'.\n"
    )
    facts_block = memory.get_facts_prompt()
    if facts_block:
        system_instruction += f"\n{facts_block}\n"

    learned_prompt = learning_engine.get_learning_system_prompt()
    if learned_prompt:
        system_instruction += f"\n{learned_prompt}\n"

    # Automatically detect if the user is correcting Jarvis or teaching a rule
    try:
        prev_turns = memory.get_recent_turns(limit=2)
        prev_asst = prev_turns[-1].get("summary", "") if prev_turns else ""
        learning_engine.detect_and_learn_from_dialogue(
            current_user_text=prompt,
            previous_assistant_text=prev_asst,
        )
    except Exception:
        pass

    system_instruction += (
        "\nIMPORTANT: Start your response with a 1-sentence concise 'spoken summary' for voice output, "
        "then provide the detailed full response. Format it as:\n"
        "Summary: [1 sentence summary]\n"
        "Full: [detailed answer]\n\n"
    )
    perf_monitor.record(
        "ai_context_build_ms", (time.perf_counter() - context_started) * 1000.0
    )

    try:
        if ai_provider == "gemini":
            models_to_try = [model, client_config.get("fallback_model", "gemini-3.8-flash")]
            response = None
            last_err = None

            # Prepare multi-turn and fallback single-prompt payloads
            contents_to_try = []
            if include_history:
                contents_to_try.append(memory.get_gemini_contents(current_prompt=prompt, limit=10))

            hist_text = memory.get_history_text(limit=6) if include_history else ""
            fallback_prompt = (
                f"Instruction: {system_instruction}\n"
                f"{hist_text}\n\n"
                f"User Query: {prompt}"
            )
            contents_to_try.append(fallback_prompt)

            for m in models_to_try:
                is_model_fallback = m != model
                if is_model_fallback:
                    perf_monitor.increment("ai_model_fallbacks")
                for c in contents_to_try:
                    try:
                        if isinstance(c, list):
                            try:
                                from google.genai import types
                                cfg = types.GenerateContentConfig(
                                    system_instruction=system_instruction,
                                    tools=BRAIN_TOOLS,
                                )
                            except Exception:
                                cfg = {"system_instruction": system_instruction}
                            response = _timed_ai_api_call(
                                "ai_gemini_api_ms",
                                lambda: client.models.generate_content(
                                    model=m,
                                    contents=c,
                                    config=cfg,
                                ),
                                is_fallback=is_model_fallback,
                            )
                        else:
                            response = _timed_ai_api_call(
                                "ai_gemini_api_ms",
                                lambda: client.models.generate_content(
                                    model=m,
                                    contents=c,
                                ),
                                is_fallback=is_model_fallback,
                            )
                        if response and response.text:
                            break
                    except Exception as e:
                        # Retry once without tools if model/mock rejects function calling
                        if isinstance(c, list):
                            try:
                                response = _timed_ai_api_call(
                                    "ai_gemini_api_ms",
                                    lambda: client.models.generate_content(
                                        model=m,
                                        contents=c,
                                        config={"system_instruction": system_instruction},
                                    ),
                                    is_fallback=is_model_fallback,
                                )
                                if response and response.text:
                                    break
                            except Exception as inner_e:
                                last_err = inner_e
                                continue
                        last_err = e
                        continue
                if response and response.text:
                    break

            if not response:
                raise last_err or RuntimeError("No response from Gemini")
            text = response.text

        elif ai_provider == "chatgpt":
            if include_history:
                messages = memory.get_openai_messages(
                    current_prompt=prompt,
                    system_prompt=system_instruction,
                    limit=10,
                )
            else:
                messages = [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt},
                ]
            response = _timed_ai_api_call(
                "ai_chatgpt_api_ms",
                lambda: client.chat.completions.create(
                    model=model,
                    messages=messages,
                ),
            )
            text = response.choices[0].message.content

        elif ai_provider == "claude":
            if include_history:
                messages = memory.get_claude_messages(current_prompt=prompt, limit=10)
            else:
                messages = [{"role": "user", "content": prompt}]
            response = _timed_ai_api_call(
                "ai_claude_api_ms",
                lambda: client.messages.create(
                    model=model,
                    max_tokens=1024,
                    system=system_instruction,
                    messages=messages,
                ),
            )
            text = response.content[0].text

        elif ai_provider == "sarvam":
            if include_history:
                messages = memory.get_openai_messages(
                    current_prompt=prompt,
                    system_prompt=system_instruction,
                    limit=10,
                )
            else:
                messages = [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt},
                ]
            try:
                text = _timed_ai_api_call(
                    "ai_sarvam_api_ms",
                    lambda: client.chat_completion(messages=messages, model=model),
                )
            except Exception:
                perf_monitor.increment("ai_model_fallbacks")
                fb_model = client_config.get("fallback_model", "sarvam-105b")
                text = _timed_ai_api_call(
                    "ai_sarvam_api_ms",
                    lambda: client.chat_completion(messages=messages, model=fb_model),
                    is_fallback=True,
                )

        summary = "I've processed your request sir."
        full_response = text

        if "Summary:" in text and "Full:" in text:
            try:
                summary_part = text.split("Summary:")[1].split("Full:")[0].strip()
                full_part = text.split("Full:")[1].strip()
                summary = summary_part
                full_response = full_part
            except Exception:
                pass
        elif "Summary:" in text:
            summary = text.split("Summary:")[1].strip()

        # Persist conversation turn
        if save_to_history:
            memory_save_started = time.perf_counter()
            try:
                memory.add_turn(
                    user_message=prompt,
                    assistant_full=full_response,
                    summary=summary,
                    provider=ai_provider,
                )
            except Exception as e:
                print(f"[Jarvis-Memory] Warning: Could not record turn: {e}")
            finally:
                perf_monitor.record(
                    "ai_memory_save_ms",
                    (time.perf_counter() - memory_save_started) * 1000.0,
                )

        return summary, full_response

    except Exception as e:
        return (
            f"I encountered an error while processing that sir: {str(e)}",
            f"Error: {str(e)}",
        )


def get_ai_response(
    prompt: str,
    ai_provider: str | None = None,
    include_history: bool = True,
    save_to_history: bool = True,
) -> tuple[str, str]:
    """Query the selected AI provider and record total request latency."""
    from .perf import perf_monitor

    selected_provider = (ai_provider or DEFAULT_AI).strip().lower()
    started = time.perf_counter()
    try:
        return _get_ai_response_impl(
            prompt,
            ai_provider=selected_provider,
            include_history=include_history,
            save_to_history=save_to_history,
        )
    finally:
        perf_monitor.record("ai_provider_ms", (time.perf_counter() - started) * 1000.0)


def switch_ai_provider(provider: str) -> bool:
    """
    Switch the default AI provider.
    Returns True if successful, False otherwise.
    """
    global DEFAULT_AI
    if provider in clients:
        DEFAULT_AI = provider
        return True
    return False


def get_available_ais() -> list[str]:
    """Return list of available AI providers."""
    return list(clients.keys())


def get_rag_response(
    question: str,
    top_k: int = 5,
    drive_filter: str | None = None,
    ai_provider: str | None = None,
) -> tuple[str, str, list[dict]]:
    """
    Queries the Jarvis RAG system over indexed files on disks C, D, E.
    Returns (summary, full_response, sources).
    """
    from .rag import rag_engine
    selected_provider = (ai_provider or DEFAULT_AI).strip().lower()
    return rag_engine.ask(
        question=question,
        top_k=top_k,
        drive_filter=drive_filter,
        ai_provider=selected_provider,
    )

