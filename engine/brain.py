import os
import google.genai as genai
from dotenv import load_dotenv

# Load API Keys from .env file
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# Default AI provider
DEFAULT_AI = "gemini"

# Initialize AI clients
clients = {}

# Configure Gemini
if GEMINI_API_KEY:
    try:
        clients["gemini"] = {
            "client": genai.Client(api_key=GEMINI_API_KEY),
            "model": "gemini-3.5-flash-lite",
            "fallback_model": "gemini-3.8-flash",
        }
        print("[Jarvis] Gemini initialized successfully")
    except Exception as e:
        print(f"[Jarvis] Failed to initialize Gemini: {e}")
else:
    print("[Jarvis] GEMINI_API_KEY not found in .env file")

# Configure OpenAI (ChatGPT)
if OPENAI_API_KEY:
    try:
        import openai

        openai.api_key = OPENAI_API_KEY
        clients["chatgpt"] = {"client": openai, "model": "gpt-3.5-turbo"}
        print("[Jarvis] ChatGPT initialized successfully")
    except Exception as e:
        print(f"[Jarvis] Failed to initialize ChatGPT: {e}")
else:
    print("[Jarvis] OPENAI_API_KEY not found in .env file")

# Configure Anthropic (Claude)
if ANTHROPIC_API_KEY:
    try:
        import anthropic

        clients["claude"] = {
            "client": anthropic.Anthropic(api_key=ANTHROPIC_API_KEY),
            "model": "claude-3-sonnet-20240229",
        }
        print("[Jarvis] Claude initialized successfully")
    except Exception as e:
        print(f"[Jarvis] Failed to initialize Claude: {e}")
else:
    print("[Jarvis] ANTHROPIC_API_KEY not found in .env file")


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

            return summary, full_response
        except Exception as e:
            last_err = e
            continue

    return f"Vision analysis failed sir: {last_err}", f"Error: {last_err}"


def get_ai_response(prompt: str, ai_provider: str = DEFAULT_AI) -> tuple[str, str]:
    """
    Queries the specified AI for a response.
    Returns a tuple of (short_summary, full_response).
    """
    if ai_provider not in clients:
        error_msg = f"Sir, I don't have {ai_provider} configured. Available AIs: {', '.join(clients.keys())}"
        return error_msg, error_msg

    client_config = clients[ai_provider]
    client = client_config["client"]
    model = client_config["model"]

    try:
        if ai_provider == "gemini":
            models_to_try = [model, client_config.get("fallback_model", "gemini-3.8-flash")]
            response = None
            last_err = None
            for m in models_to_try:
                try:
                    response = client.models.generate_content(
                        model=m,
                        contents=f"Instruction: You are Jarvis, a helpful AI assistant. Answer the user query below. "
                        "IMPORTANT: Start your response with a 1-sentence concise 'spoken summary' for voice output, "
                        "then provide the detailed full response. Format it as:\n"
                        "Summary: [1 sentence summary]\n"
                        "Full: [detailed answer]\n\n"
                        f"User Query: {prompt}",
                    )
                    if response and response.text:
                        break
                except Exception as e:
                    last_err = e
                    continue
            if not response:
                raise last_err or RuntimeError("No response from Gemini")
            text = response.text

        elif ai_provider == "chatgpt":
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are Jarvis, a helpful AI assistant. Answer the user query below. "
                        "IMPORTANT: Start your response with a 1-sentence concise 'spoken summary' for voice output, "
                        "then provide the detailed full response. Format it as:\n"
                        "Summary: [1 sentence summary]\n"
                        "Full: [detailed answer]\n\n",
                    },
                    {"role": "user", "content": prompt},
                ],
            )
            text = response.choices[0].message.content

        elif ai_provider == "claude":
            response = client.messages.create(
                model=model,
                max_tokens=1024,
                system="You are Jarvis, a helpful AI assistant. Answer the user query below. "
                "IMPORTANT: Start your response with a 1-sentence concise 'spoken summary' for voice output, "
                "then provide the detailed full response. Format it as:\n"
                "Summary: [1 sentence summary]\n"
                "Full: [detailed answer]\n\n",
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text

        summary = "I've processed your request sir."
        full_response = text

        if "Summary:" in text and "Full:" in text:
            # Extract summary
            try:
                summary_part = text.split("Summary:")[1].split("Full:")[0].strip()
                full_part = text.split("Full:")[1].strip()
                summary = summary_part
                full_response = full_part
            except Exception:
                pass

        return summary, full_response

    except Exception as e:
        return (
            f"I encountered an error while processing that sir: {str(e)}",
            f"Error: {str(e)}",
        )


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
