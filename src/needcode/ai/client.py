"""Minimal OpenAI-compatible Chat Completions client using Python stdlib urllib."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from needcode.exceptions import AIError
from needcode.models.config import AIConfig


class AIClient:
    """Thin OpenAI-compatible API client requiring only `base_url` and `api_key`."""

    def __init__(self, config: AIConfig) -> None:
        self.config = config

    def _endpoint(self) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def ensure_configured(self) -> None:
        if not self.config.base_url.strip():
            raise AIError(
                "AI `base_url` is not configured. Run: `needcode config set ai.base_url <URL>`"
            )
        if not self.config.api_key.strip():
            raise AIError(
                "AI `api_key` is not configured. Run: `needcode config set ai.api_key <KEY>`"
            )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Send a chat completion request and return assistant text content."""
        self.ensure_configured()
        payload: dict[str, Any] = {
            "model": model or self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._endpoint(),
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise AIError(f"AI API HTTP {exc.code}: {err_body[:500]}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AIError(f"AI API request failed ({self._endpoint()}): {exc}") from exc

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIError(f"AI API returned non-JSON response: {raw[:300]}") from exc

        choices = parsed.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise AIError(f"AI API returned empty choices: {raw[:300]}")

        message = choices[0].get("message") or {}
        content = message.get("content")
        if not isinstance(content, str):
            raise AIError(f"AI API response missing text content: {raw[:300]}")
        return content.strip()

    def test_connection(self) -> str:
        """Verify API connectivity with a tiny ping prompt."""
        return self.chat(
            [
                {"role": "system", "content": "Reply with exactly: OK"},
                {"role": "user", "content": "ping"},
            ],
            temperature=0.0,
            max_tokens=16,
        )
