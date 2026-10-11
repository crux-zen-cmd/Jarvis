#!/usr/bin/env python3
"""
Test script for Jarvis AI capabilities
"""

from engine.brain import get_ai_response, switch_ai_provider, get_available_ais


def test_ai_capabilities():
    print("Testing Jarvis AI Capabilities")
    print("=" * 40)

    # Test available AIs
    available = get_available_ais()
    print(f"Available AIs: {available}")

    # Test switching AIs
    print("\nTesting AI switching:")
    for ai in available:
        success = switch_ai_provider(ai)
        print(f"Switched to {ai}: {'Success' if success else 'Failed'}")

    # Test responses from different AIs
    test_question = "What is the capital of France?"

    print(f"\nTesting question: '{test_question}'")
    print("-" * 40)

    for ai in available:
        try:
            print(f"\n{ai.upper()} Response:")
            summary, full = get_ai_response(test_question, ai)
            print(f"Summary: {summary}")
            print(f"Full: {full[:100]}...")
        except Exception as e:
            print(f"Error with {ai}: {e}")


if __name__ == "__main__":
    test_ai_capabilities()
