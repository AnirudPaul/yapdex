"""Thin Ollama HTTP client.

Designed for dependency injection: pass `transport=httpx.MockTransport(...)`
in tests so we never need a live Ollama. Production code uses the default
transport which talks to the real local instance.
"""
from __future__ import annotations

import httpx


class OllamaError(RuntimeError):
    """Any failure talking to Ollama (HTTP error, connection error, bad JSON)."""


class OllamaClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = httpx.Client(
            base_url=self._base_url,
            transport=transport,
            timeout=timeout_seconds,
        )

    def generate_json(self, prompt: str) -> str:
        """Call /api/generate with format=json. Returns the model's `response` string."""
        try:
            r = self._client.post(
                "/api/generate",
                json={
                    "model": self._model,
                    "prompt": prompt,
                    "format": "json",
                    "stream": False,
                },
            )
        except httpx.HTTPError as e:
            raise OllamaError(f"http error: {e}") from e
        if r.status_code >= 400:
            raise OllamaError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            payload = r.json()
        except Exception as e:
            raise OllamaError(f"non-json response: {e}") from e
        response = payload.get("response")
        if not isinstance(response, str):
            raise OllamaError(f"missing 'response' field in {payload!r}")
        return response

    def chat(self, messages: list[dict]) -> dict:
        """Call /api/chat for multi-turn conversations.

        Returns the parsed response dict, which includes:
            - "message": {"role": str, "content": str}
            - "prompt_eval_count": int   (tokens of the input)
            - "eval_count": int          (tokens generated)
        """
        try:
            r = self._client.post(
                "/api/chat",
                json={
                    "model": self._model,
                    "messages": messages,
                    "stream": False,
                },
            )
        except Exception as e:
            raise OllamaError(f"chat http error: {e}") from e
        if r.status_code >= 400:
            raise OllamaError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            return r.json()
        except Exception as e:
            raise OllamaError(f"non-json response: {e}") from e

    def is_available(self) -> bool:
        """Return True if Ollama is reachable AND has the configured model loaded."""
        try:
            r = self._client.get("/api/tags")
        except httpx.HTTPError:
            return False
        if r.status_code != 200:
            return False
        try:
            models = r.json().get("models") or []
        except Exception:
            return False
        names = {m.get("name") for m in models if isinstance(m, dict)}
        return self._model in names

    def close(self) -> None:
        self._client.close()
