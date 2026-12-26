"""BYOK (Bring Your Own Key) Cloud LLM providers: OpenAI, Anthropic Claude, xAI Grok, Google Gemini."""

from __future__ import annotations

import json
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from reg_radar.providers.base import LLMProvider, ProviderError, extract_json_payload

T = TypeVar("T", bound=BaseModel)

RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


def _post_with_retry(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict,
    timeout: float,
    client: httpx.Client | None = None,
    max_retries: int = 2,
) -> httpx.Response:
    """POST JSON with brief exponential backoff on transient 429/502/503/504 responses."""
    last_resp: httpx.Response | None = None
    for attempt in range(max_retries + 1):
        if client is not None:
            resp = client.post(url, headers=headers, json=payload)
        else:
            with httpx.Client(timeout=timeout) as http:
                resp = http.post(url, headers=headers, json=payload)
        if resp.status_code not in RETRYABLE_STATUS_CODES or attempt == max_retries:
            resp.raise_for_status()
            return resp
        last_resp = resp
        time.sleep(1.5 * (attempt + 1))
    assert last_resp is not None
    last_resp.raise_for_status()
    return last_resp


class OpenAIProvider(LLMProvider):
    """OpenAI-compatible Chat Completions provider (used for OpenAI & xAI Grok)."""

    is_local: bool = False

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4.1-mini",
        base_url: str = "https://api.openai.com/v1",
        provider_label: str = "openai",
        timeout: float = 90.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError(f"Missing API key for {provider_label}. Provide your BYOK key.")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.name = f"{provider_label}/{model}"
        self._timeout = timeout
        self._client = client

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> T:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        enriched_system = (
            f"{system_prompt}\n\n"
            f"You MUST respond ONLY with a valid JSON object strictly matching this JSON Schema:\n"
            f"{schema_json}"
        )
        payload = {
            "model": self.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": enriched_system},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            resp = _post_with_retry(
                f"{self.base_url}/chat/completions",
                headers=headers,
                payload=payload,
                timeout=self._timeout,
                client=self._client,
            )
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:400] if exc.response is not None else str(exc)
            raise ProviderError(
                f"{self.name} HTTP {exc.response.status_code if exc.response else 'error'}: {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} request failed: {exc}") from exc

        choices = body.get("choices") or []
        content = ((choices[0].get("message") or {}).get("content", "")) if choices else ""
        if not content:
            raise ProviderError(f"{self.name} returned an empty completion.")

        try:
            return schema.model_validate_json(extract_json_payload(content))
        except ValidationError as exc:
            raise ProviderError(
                f"{self.name} output failed {schema.__name__} validation: {exc}"
            ) from exc


class GrokProvider(OpenAIProvider):
    """xAI Grok BYOK provider using xAI's OpenAI-compatible endpoint."""

    def __init__(
        self,
        api_key: str,
        model: str = "grok-3-mini",
        timeout: float = 90.0,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            base_url="https://api.x.ai/v1",
            provider_label="grok",
            timeout=timeout,
            client=client,
        )


class AnthropicProvider(LLMProvider):
    """Anthropic Claude BYOK provider using tool-forced structured JSON output."""

    is_local: bool = False

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-20250514",
        timeout: float = 90.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("Missing API key for Anthropic Claude. Provide your BYOK key.")
        self.api_key = api_key
        self.model = model
        self.name = f"anthropic/{model}"
        self._timeout = timeout
        self._client = client

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> T:
        tool_name = "emit_structured_report"
        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "tools": [
                {
                    "name": tool_name,
                    "description": f"Emit the verified {schema.__name__} response.",
                    "input_schema": schema.model_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        try:
            resp = _post_with_retry(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                payload=payload,
                timeout=self._timeout,
                client=self._client,
            )
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:400] if exc.response is not None else str(exc)
            raise ProviderError(
                f"{self.name} HTTP {exc.response.status_code if exc.response else 'error'}: {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} request failed: {exc}") from exc

        for block in body.get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == tool_name:
                try:
                    return schema.model_validate(block["input"])
                except ValidationError as exc:
                    raise ProviderError(
                        f"{self.name} output failed {schema.__name__} validation: {exc}"
                    ) from exc

        raise ProviderError(f"{self.name} did not return a structured tool_use block.")


class GeminiProvider(LLMProvider):
    """Google Gemini BYOK provider using the v1 Interactions API with native JSON schema output."""

    is_local: bool = False

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        timeout: float = 90.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("Missing API key for Google Gemini. Provide your BYOK key.")
        self.api_key = api_key
        self.model = model
        self.name = f"gemini/{model}"
        self._timeout = timeout
        self._client = client

    @staticmethod
    def _extract_interaction_text(body: dict) -> str:
        """Extract the final model text output from a Gemini Interactions API response."""
        steps = body.get("steps") or []
        text_chunks: list[str] = []
        for step in reversed(steps):
            if step.get("type") == "model_output":
                for part in step.get("content") or []:
                    if part.get("type") == "text" and part.get("text"):
                        text_chunks.append(part["text"])
                if text_chunks:
                    return "\n".join(text_chunks)
        # Fallback for legacy outputs[] shape if encountered
        for out in reversed(body.get("outputs") or []):
            if out.get("type") == "text" and out.get("text"):
                return out["text"]
        return ""

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> T:
        url = "https://generativelanguage.googleapis.com/v1/interactions"
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "system_instruction": system_prompt,
            "input": user_prompt,
            "store": False,
            "generation_config": {"temperature": temperature},
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": schema.model_json_schema(),
            },
        }

        try:
            resp = _post_with_retry(
                url,
                headers=headers,
                payload=payload,
                timeout=self._timeout,
                client=self._client,
            )
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:400] if exc.response is not None else str(exc)
            raise ProviderError(
                f"{self.name} HTTP {exc.response.status_code if exc.response else 'error'}: {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} request failed: {exc}") from exc

        content = self._extract_interaction_text(body)
        if not content:
            raise ProviderError(f"{self.name} returned an empty response.")

        try:
            return schema.model_validate_json(extract_json_payload(content))
        except ValidationError as exc:
            raise ProviderError(
                f"{self.name} output failed {schema.__name__} validation: {exc}"
            ) from exc
