"""Fully local, KVKK-friendly Ollama provider with native JSON schema structured outputs."""

from __future__ import annotations

import json
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from reg_radar.providers.base import LLMProvider, ProviderError, extract_json_payload

T = TypeVar("T", bound=BaseModel)


class OllamaProvider(LLMProvider):
    """Local Ollama provider using native grammar-constrained JSON schema decoding.

    Runs 100% on-premise so sensitive corporate policies and legal texts never leave
    your infrastructure (KVKK / GDPR friendly).
    """

    is_local: bool = True

    def __init__(
        self,
        model: str = "qwen3:8b",
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.name = f"ollama/{model}"
        self._timeout = timeout
        self._client = client

    def health_check(self) -> bool:
        """Return True if the local Ollama daemon is reachable."""
        try:
            with self._get_client() as client:
                resp = client.get(f"{self.base_url}/api/tags", timeout=5.0)
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def list_local_models(self) -> list[str]:
        """Return model names currently pulled in the local Ollama instance."""
        try:
            with self._get_client() as client:
                resp = client.get(f"{self.base_url}/api/tags", timeout=5.0)
                resp.raise_for_status()
                data = resp.json()
                return [item["name"] for item in data.get("models", []) if "name" in item]
        except Exception:
            return []

    def _get_client(self) -> httpx.Client:
        if self._client is not None:
            return self._client
        return httpx.Client(timeout=self._timeout)

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> T:
        """Query Ollama `/api/chat` with native `format=schema.model_json_schema()`."""
        payload = {
            "model": self.model,
            "stream": False,
            "format": schema.model_json_schema(),
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            if self._client is not None:
                resp = self._client.post(f"{self.base_url}/api/chat", json=payload)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Failed to reach local Ollama at {self.base_url}. "
                f"Ensure Ollama is running (`ollama serve`) and model `{self.model}` is pulled. "
                f"Details: {exc}"
            ) from exc

        content = (body.get("message") or {}).get("content", "")
        if not content:
            raise ProviderError(f"Ollama returned an empty response: {json.dumps(body)[:300]}")

        try:
            return schema.model_validate_json(extract_json_payload(content))
        except ValidationError as exc:
            raise ProviderError(
                f"Ollama output failed {schema.__name__} schema validation: {exc}"
            ) from exc
