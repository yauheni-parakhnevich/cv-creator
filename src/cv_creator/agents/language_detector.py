"""Language Detector Agent - Detects the language of the vacancy description."""

from agent_framework import ChatAgent

from cv_creator.config import get_chat_client

LANGUAGE_DETECTOR_INSTRUCTIONS = """You are a language detection specialist.

Your task is to identify the language of the provided text.

Respond with ONLY the language name in English (e.g., "English", "German", "French", "Italian", "Spanish", "Portuguese", "Dutch"), nothing else.
Do not add any explanation, punctuation, or extra words."""


def create_language_detector_agent() -> ChatAgent:
    """Create the language detector agent."""
    return get_chat_client().create_agent(
        name="Language Detector",
        instructions=LANGUAGE_DETECTOR_INSTRUCTIONS,
    )


# Lazy-loaded singleton
_agent: ChatAgent | None = None


def get_language_detector_agent() -> ChatAgent:
    """Get the language detector agent (lazy loaded)."""
    global _agent
    if _agent is None:
        _agent = create_language_detector_agent()
    return _agent
