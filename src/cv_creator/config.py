"""Configuration module for Microsoft Agent Framework and Tavily API setup."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from tavily import TavilyClient

from cv_creator.anthropic_client import AnthropicChatClient


@dataclass
class Config:
    """Application configuration."""

    anthropic_api_key: str
    anthropic_model: str
    tavily_api_key: str
    anthropic_thinking: bool


def load_config() -> Config:
    """Load configuration from environment variables."""
    load_dotenv()

    required_vars = [
        "ANTHROPIC_API_KEY",
        "TAVILY_API_KEY",
    ]

    missing = [var for var in required_vars if not os.getenv(var)]
    if missing:
        raise ValueError(f"Missing required environment variables: {', '.join(missing)}")

    return Config(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY"),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6"),
        tavily_api_key=os.getenv("TAVILY_API_KEY"),
        anthropic_thinking=os.getenv("ANTHROPIC_THINKING", "false").lower() in ("1", "true", "yes"),
    )


_config: Config | None = None
_chat_client: AnthropicChatClient | None = None
_tavily_client: TavilyClient | None = None


def get_config() -> Config:
    """Get the application configuration (lazy loaded)."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def get_chat_client() -> AnthropicChatClient:
    """Get the Anthropic Claude chat client (lazy loaded)."""
    global _chat_client
    if _chat_client is None:
        config = get_config()
        _chat_client = AnthropicChatClient(
            model_id=config.anthropic_model,
            api_key=config.anthropic_api_key,
            enable_thinking=config.anthropic_thinking,
        )
    return _chat_client


def get_tavily_client() -> TavilyClient:
    """Get the Tavily client for web search (lazy loaded)."""
    global _tavily_client
    if _tavily_client is None:
        config = get_config()
        _tavily_client = TavilyClient(api_key=config.tavily_api_key)
    return _tavily_client


def initialize() -> None:
    """Initialize the application (preload clients)."""
    get_chat_client()
    get_tavily_client()
