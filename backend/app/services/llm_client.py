"""Minimal client for a configurable language model. The key stays on the server and is never logged."""
from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import LanguageModelError
from app.core.logging import get_logger

log = get_logger(__name__)
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
OPENAI_URL = "https://api.openai.com/v1"


class LanguageModel:
    """Asks a model for one JSON object. Supports Gemini and every OpenAI-compatible chat endpoint."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        if not settings.llm_enabled:
            raise LanguageModelError("No language model is configured.")
        self.s, self.transport = settings, transport

    def ask_json(self, system: str, user: str) -> dict[str, Any]:
        url, headers, body = self._gemini(system, user) if self.s.llm_provider == "gemini" else self._openai(system, user)
        try:
            with httpx.Client(timeout=self.s.llm_timeout_seconds, transport=self.transport) as client:
                response = client.post(url, headers=headers, json=body)
                response.raise_for_status()
                text = self._text(response.json())
            result = json.loads(text.strip().removeprefix("```json").removeprefix("```").removesuffix("```"))
        except httpx.HTTPStatusError as exc:
            log.warning("language model refused the request", extra={"provider": self.s.llm_provider, "http_status": exc.response.status_code})
            raise LanguageModelError(f"The language model service answered with status {exc.response.status_code}.") from exc
        except httpx.HTTPError as exc:
            log.warning("language model unreachable", extra={"provider": self.s.llm_provider, "error": type(exc).__name__})
            raise LanguageModelError("The language model service could not be reached.") from exc
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LanguageModelError("The language model returned an unusable answer.") from exc
        if not isinstance(result, dict):
            raise LanguageModelError("The language model returned an unusable answer.")
        return result

    def _gemini(self, system: str, user: str) -> tuple[str, dict, dict]:
        base = (self.s.llm_base_url or GEMINI_URL).rstrip("/")
        return (f"{base}/models/{self.s.llm_model}:generateContent", {"x-goog-api-key": self.s.llm_api_key},
                {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                 "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})

    def _openai(self, system: str, user: str) -> tuple[str, dict, dict]:
        base = (self.s.llm_base_url or OPENAI_URL).rstrip("/")
        headers = {"Authorization": f"Bearer {self.s.llm_api_key}"} if self.s.llm_api_key else {}
        return (f"{base}/chat/completions", headers,
                {"model": self.s.llm_model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                 "response_format": {"type": "json_object"}})

    def _text(self, payload: dict[str, Any]) -> str:
        if self.s.llm_provider == "gemini":
            return "".join(p.get("text", "") for p in payload["candidates"][0]["content"]["parts"])
        return payload["choices"][0]["message"]["content"]
