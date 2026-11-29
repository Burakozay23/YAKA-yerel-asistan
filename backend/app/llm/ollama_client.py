"""Ollama ile konuşan tek modül.

Ollama'nın ``/api/chat`` ucu doğrudan kullanılır (LangChain gibi bir ara katman yok);
böylece tool-calling döngüsünün her adımı kodda açıkça görünür.

Ollama çalışmıyorsa :class:`LLMUnavailableError` fırlatılır. Sistem bu durumda
başka bir (bulut) modele GEÇMEZ; kullanıcıya Ollama'yı başlatmasını söyler.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


class LLMError(Exception):
    """Modelden geçerli bir cevap alınamadı."""


class LLMUnavailableError(LLMError):
    """Ollama'ya ulaşılamıyor (kapalı veya kurulu değil)."""


class ChatModel(Protocol):
    """Ajanın kullandığı arayüz. Testlerde sahte bir model bununla değiştirilir."""

    model: str

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]: ...


def strip_thinking(text: str) -> str:
    """Bazı modellerin cevaba koyduğu ``<think>...</think>`` bloklarını temizler."""
    return _THINK_RE.sub("", text or "").strip()


def normalize_tool_calls(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Ollama'nın döndürdüğü ``tool_calls`` listesini ``[{name, arguments}]`` biçimine getirir.

    ``arguments`` bazı modellerde nesne yerine JSON metni olarak gelebilir.
    """
    import json

    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        name = function.get("name") or ""
        args = function.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except json.JSONDecodeError:
                args = {"__ham__": args}
        calls.append({"name": name, "arguments": args})
    return calls


class OllamaClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        num_ctx: int,
        temperature: float,
        think: bool | None,
        timeout_seconds: float,
    ) -> None:
        self.base_url = base_url
        self.model = model
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.think = think
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=5.0))

    async def aclose(self) -> None:
        await self._client.aclose()

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": self.num_ctx, "temperature": self.temperature},
        }
        if tools:
            payload["tools"] = tools
        if self.think is not None:
            payload["think"] = self.think

        data = await self._post(payload)
        message = data.get("message") or {}
        if not isinstance(message, dict):
            raise LLMError("Modelden beklenmeyen cevap biçimi.")
        return message

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post(f"{self.base_url}/api/chat", json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise LLMUnavailableError(
                "Yerel model (Ollama) çalışmıyor. Ollama'yı başlatıp tekrar deneyin."
            ) from exc
        except httpx.TimeoutException as exc:
            raise LLMError("Model zamanında cevap vermedi.") from exc

        if response.status_code == 400 and "think" in payload and "think" in response.text.lower():
            # Model "düşünme" parametresini desteklemiyor: parametresiz tekrar dene.
            log.info("Model 'think' parametresini desteklemiyor, parametresiz deneniyor.")
            payload = {k: v for k, v in payload.items() if k != "think"}
            self.think = None
            return await self._post(payload)

        if response.status_code == 404:
            raise LLMError(
                f"'{self.model}' modeli bulunamadı. 'ollama pull {self.model}' ile indirin."
            )
        if response.status_code == 400 and "does not support tools" in response.text.lower():
            raise LLMError(f"'{self.model}' modeli araç çağırmayı (tool calling) desteklemiyor.")
        if response.status_code >= 400:
            log.error("Ollama hatası %s: %s", response.status_code, response.text[:500])
            raise LLMError(f"Model hatası (HTTP {response.status_code}).")
        return response.json()

    async def list_models(self) -> list[str]:
        try:
            response = await self._client.get(f"{self.base_url}/api/tags")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMUnavailableError("Ollama'ya ulaşılamıyor.") from exc
        return [m.get("name", "") for m in response.json().get("models", [])]

    async def version(self) -> str | None:
        try:
            response = await self._client.get(f"{self.base_url}/api/version")
            return response.json().get("version")
        except Exception:
            return None
