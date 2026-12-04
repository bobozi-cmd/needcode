"""Minimal OpenAI-compatible AI client and prompt templates."""

from needcode.ai.client import AIClient
from needcode.ai.prompts import (
    build_generate_messages,
    build_hint_messages,
    build_refine_messages,
    extract_json_object,
)

__all__ = [
    "AIClient",
    "build_generate_messages",
    "build_hint_messages",
    "build_refine_messages",
    "extract_json_object",
]
