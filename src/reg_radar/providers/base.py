"""Common LLM provider interface and factory for Demo, Local Ollama, and Cloud BYOK."""

from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

from reg_radar.config import load_dotenv

T = TypeVar("T", bound=BaseModel)

JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", re.DOTALL)


def extract_json_payload(raw_text: str) -> str:
    """Extract raw JSON from a model response that may include markdown code fences."""
    cleaned = raw_text.strip()
    match = JSON_BLOCK_RE.search(cleaned)
    if match:
        return match.group(1).strip()
    # Fallback: locate outermost JSON object
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return cleaned[first_brace : last_brace + 1]
    return cleaned


class ProviderError(RuntimeError):
    """Raised when an LLM provider fails or returns invalid structured output."""


class LLMProvider(ABC):
    """Base interface implemented by all cloud and local LLM backends."""

    name: str = "base"
    is_local: bool = False

    @abstractmethod
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> T:
        """Generate a response validated strictly against a Pydantic v2 schema."""


def create_provider(
    provider_name: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> LLMProvider | None:
    """Instantiate a configured LLM provider, or return None for offline Demo mode."""
    load_dotenv()
    normalized = provider_name.strip().lower()
    if normalized in {"demo", "offline", ""}:
        return None

    if normalized == "ollama":
        from reg_radar.providers.ollama_local import OllamaProvider

        return OllamaProvider(
            model=model or os.getenv("OLLAMA_MODEL", "qwen3:8b"),
            base_url=base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        )

    from reg_radar.providers.cloud import (
        AnthropicProvider,
        GeminiProvider,
        GrokProvider,
        OpenAIProvider,
    )

    if normalized == "openai":
        return OpenAIProvider(
            api_key=api_key or os.getenv("OPENAI_API_KEY", ""),
            model=model or os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            base_url=base_url or "https://api.openai.com/v1",
        )
    if normalized in {"anthropic", "claude"}:
        return AnthropicProvider(
            api_key=api_key or os.getenv("ANTHROPIC_API_KEY", ""),
            model=model or os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
        )
    if normalized in {"grok", "xai"}:
        return GrokProvider(
            api_key=api_key or os.getenv("XAI_API_KEY", ""),
            model=model or os.getenv("XAI_MODEL", "grok-3-mini"),
        )
    if normalized in {"gemini", "google"}:
        return GeminiProvider(
            api_key=api_key or os.getenv("GEMINI_API_KEY", ""),
            model=model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        )

    raise ValueError(
        f"Unsupported LLM provider '{provider_name}'. "
        "Choose one of: demo, ollama, openai, anthropic, grok, gemini."
    )
