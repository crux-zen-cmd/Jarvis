#!/usr/bin/env python3
"""
Demo script for Jarvis Enhanced Features
"""

from engine.brain import switch_ai_provider, get_available_ais
from engine.commands import process_command


def demo_enhanced_features():
    print("Jarvis Enhanced Features Demo")
    print("=" * 50)

    # Test AI switching
    print("\n1. AI Provider Switching:")
    print("-" * 30)
    available_ais = get_available_ais()
    print(f"Available AIs: {available_ais}")

    for ai in available_ais:
        success = switch_ai_provider(ai)
        print(f"[OK] Switched to {ai}: {'Success' if success else 'Failed'}")

    # Test command parsing (without actually executing actions)
    print("\n2. Enhanced Command Recognition:")
    print("-" * 40)

    test_commands = [
        "use claude ai",
        "ask gemini what is python",
        "open whatsapp and message john that i am not available",
        "tell chatgpt explain quantum computing",
        "what ais are available",
    ]

    for cmd in test_commands:
        print(f"\nCommand: '{cmd}'")
        print("-> Would trigger:", end=" ")
        if cmd.startswith("use ") and "ai" in cmd:
            ai_name = cmd.replace("use", "").replace("ai", "").strip().lower()
            print(f"AI switch to {ai_name}")
        elif any(
            cmd.startswith(prefix)
            for prefix in [
                "ask claude",
                "ask gemini",
                "ask chatgpt",
                "tell claude",
                "tell gemini",
                "tell chatgpt",
            ]
        ):
            ai_name = cmd.split()[1]  # Extract AI name
            print(f"Query to {ai_name}")
        elif "open whatsapp and message" in cmd:
            print("WhatsApp automation sequence")
        elif "available ais" in cmd:
            print("List available AIs")
        else:
            print("Fallback to default AI")

    print("\n3. Multi-Step Command Examples:")
    print("-" * 35)
    print("[EXAMPLE] 'open whatsapp and message john that i am busy'")
    print("  -> Opens WhatsApp Desktop")
    print("  -> Searches for contact 'john'")
    print("  -> Types and sends 'i am busy'")
    print()
    print("  -> Switches to Claude AI")
    print("  -> Sends query about machine learning")
    print("  -> Returns formatted response")

    print("\n4. Setup Instructions:")
    print("-" * 25)
    print("To enable all AIs, add these to your .env file:")
    print("OPENAI_API_KEY=your_openai_key_here")
    print("ANTHROPIC_API_KEY=your_anthropic_key_here")
    print("GEMINI_API_KEY=your_gemini_key_here")


if __name__ == "__main__":
    demo_enhanced_features()
