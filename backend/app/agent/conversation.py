"""Kısa sohbet geçmişi.

Her "tur" şunları içerir: kullanıcının mesajı, o turda yapılan araç çağrıları
(adı + parametreleri + kısa sonucu) ve ajanın son cevabı.

Neden araç çağrıları da tutuluyor?
    Geçmişte sadece "kullanıcı: Chrome'u aç / ajan: Chrome açıldı" gibi metin olursa
    model "işler araç çağırmadan, cevap yazarak yapılıyor" sonucunu çıkarır ve sonraki
    komutlarda aracı çağırmak yerine metin yazar.
    Artık geçmiş, modelin eğitildiği biçimde (istek → tool_call → sonuç → cevap) verilir.

Gizlilik:
    Araç sonuçlarının sadece kısa özeti (ok + ozet) saklanır; dosya içerikleri gibi ham
    çıktılar geçmişe girmez. Uzun parametre değerleri de kısaltılır.

``HISTORY_ENABLED=false`` ile tamamen kapatılabilir. ``fmt="text"`` eski (yalnızca metin)
biçimdir; sadece değerlendirmede karşılaştırma için kullanılır.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any

_MAX_ARG_CHARS = 80


@dataclass
class Action:
    """Bir turda çalıştırılmaya çalışılan araç çağrısının özeti."""

    tool: str
    arguments: dict[str, Any]
    ok: bool
    summary: str


@dataclass
class Turn:
    user: str
    answer: str
    actions: list[Action] = field(default_factory=list)


def _shorten(arguments: dict[str, Any]) -> dict[str, Any]:
    short: dict[str, Any] = {}
    for key, value in arguments.items():
        if isinstance(value, str) and len(value) > _MAX_ARG_CHARS:
            short[key] = value[:_MAX_ARG_CHARS] + "…"
        else:
            short[key] = value
    return short


def turn_to_messages(turn: Turn, fmt: str = "structured") -> list[dict[str, Any]]:
    """Bir turu Ollama mesajlarına çevirir."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": turn.user}]
    if fmt == "structured" and turn.actions:
        messages.append({
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": a.tool, "arguments": _shorten(a.arguments)}} for a in turn.actions
            ],
        })
        for a in turn.actions:
            content = {"ok": a.ok, "ozet": a.summary} if a.ok else {"ok": False, "hata": a.summary}
            messages.append({"role": "tool", "tool_name": a.tool, "content": json.dumps(content, ensure_ascii=False)})
    messages.append({"role": "assistant", "content": turn.answer})
    return messages


class Conversation:
    def __init__(self, max_turns: int, enabled: bool = True, fmt: str = "structured") -> None:
        self.enabled = enabled and max_turns > 0
        self.fmt = fmt
        self._turns: deque[Turn] = deque(maxlen=max(max_turns, 1))

    def messages(self) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        out: list[dict[str, Any]] = []
        for turn in self._turns:
            out.extend(turn_to_messages(turn, self.fmt))
        return out

    def add_turn(self, user_text: str, answer: str, actions: list[Action] | None = None) -> None:
        if not self.enabled:
            return
        self._turns.append(Turn(user=user_text, answer=answer, actions=list(actions or [])))

    def son_araclar(self) -> list[str]:
        """Bir önceki turda kullanılan araçlar ("kapat onu" gibi devam cümleleri için)."""
        if not self.enabled or not self._turns:
            return []
        return [a.tool for a in self._turns[-1].actions]

    def reset(self) -> None:
        self._turns.clear()

    def __len__(self) -> int:
        return len(self._turns) if self.enabled else 0
