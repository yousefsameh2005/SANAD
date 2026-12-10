"""Chat clients. The LLM is a writer, never a source of truth or of security.

``ChatClient`` is the tiny interface the answer layer depends on, so tests use
``FakeChat`` and never need Ollama.
"""

from __future__ import annotations

import os
import time
from typing import Callable, List, Optional, Protocol, Tuple

import httpx


class LLMError(RuntimeError):
    pass


class ChatClient(Protocol):
    model: str

    def complete(self, system: str, user: str) -> str: ...


class OllamaChat:
    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:3b",
        timeout: float = 120.0,
        retries: int = 2,
        backoff: float = 1.0,
        client: Optional[httpx.Client] = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.retries = retries
        self.backoff = backoff
        self._sleep = sleep
        self._client = client or httpx.Client(timeout=timeout)

    @classmethod
    def from_env(cls) -> "OllamaChat":
        return cls(
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
            model=os.environ.get("LLM_MODEL", "qwen2.5:3b"),
        )

    def complete(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0, "num_ctx": 4096},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                resp = self._client.post(f"{self.base_url}/api/chat", json=payload)
            except httpx.TransportError as exc:
                last = exc
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    last = LLMError(f"Ollama returned {resp.status_code}")
                elif resp.status_code >= 400:
                    raise LLMError(f"Ollama rejected the request: {resp.status_code}")
                else:
                    content = (resp.json().get("message") or {}).get("content", "").strip()
                    if not content:
                        raise LLMError("Ollama returned an empty answer")
                    return content
            if attempt < self.retries:
                self._sleep(self.backoff * (2 ** attempt))
        raise LLMError(f"LLM unavailable after {self.retries + 1} attempts: {last}")


class FakeChat:
    """Deterministic stand-in. Records every prompt so tests can inspect it."""

    model = "fake-chat"

    def __init__(self, reply: str | Callable[[str, str], str] = "شرح مبسط للنص.") -> None:
        self._reply = reply
        self.calls: List[Tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        return self._reply(system, user) if callable(self._reply) else self._reply
