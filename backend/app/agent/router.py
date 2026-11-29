"""Araç seçici (tool router): her mesaj için modele sadece en uygun araçları gönderir.

Neden gerekli?
    Her aracın şeması modele metin olarak gider ve bağlam penceresinde (num_ctx) yer kaplar.
    ~30 araçta bu, 8 GB VRAM'e uygun 8192 token'lık bağlamın yarısına yaklaşır; ayrıca araç
    sayısı arttıkça küçük modellerin yanlış araç seçme ihtimali artar.

Nasıl çalışır? (kütüphaneci benzetmesi: önce doğru rafı bul, sonra rafta ara)
    1. Açılışta her araç için bir "tanıtım metni" hazırlanır: Türkçe etiket + modelin gördüğü kısa
       açıklama + Türkçe örnek cümleler.
    2. Bu metinler küçük, çok dilli bir embedding modeliyle (varsayılan qwen3-embedding:0.6b)
       sayı dizilerine (vektör) çevrilir. Anlamca yakın metinlerin vektörleri birbirine yakındır.
    3. Her kullanıcı mesajı da vektöre çevrilir; kosinüs benzerliği en yüksek ``top_k`` araç seçilir.
    4. Bir önceki turda kullanılan araçlar da eklenir ("kapat onu" gibi devam cümleleri için).

Embedding modeli yoksa veya hata verirse seçici devre dışı kalır ve TÜM araçlar gönderilir
(sistem çalışmaya devam eder, sadece bağlam daha çok dolar).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import httpx

from app.tools.base import ToolSpec

log = logging.getLogger(__name__)

# Qwen3-Embedding "talimatlı" sorgu biçimi: sorguya görev tanımı eklenir, belgelere eklenmez.
_SORGU_TALIMATI = (
    "Instruct: Given a user's command to an assistant that controls their computer, "
    "retrieve the tool that can carry out the command\nQuery: "
)

EmbedFn = Callable[[list[str]], Awaitable[list[list[float]]]]


def arac_metni(spec: ToolSpec) -> str:
    """Bir aracın seçicide kullanılan tanıtım metni."""
    parcalar = [spec.label or "", spec.short_description]
    if spec.examples:
        parcalar.append("Örnekler: " + "; ".join(spec.examples))
    return ". ".join(p.strip().rstrip(".") for p in parcalar if p and p.strip())


def _normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _kosinus(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass
class Secim:
    araclar: list[str] | None  # None = seçici çalışmadı, tüm araçlar gönderilecek
    puanlar: dict[str, float] = field(default_factory=dict)


class ToolRouter:
    def __init__(self, *, enabled: bool, top_k: int, model: str, ollama_url: str,
                 embed_fn: EmbedFn | None = None, timeout: float = 30.0) -> None:
        self.enabled = enabled
        self.top_k = top_k
        self.model = model
        self._url = ollama_url
        self._timeout = timeout
        self._embed_fn = embed_fn
        self._vektorler: dict[str, list[float]] = {}
        self.hazir = False
        self.hata: str | None = None

    # ------------------------------------------------------------ embedding
    async def _embed(self, metinler: list[str]) -> list[list[float]]:
        if self._embed_fn is not None:
            return await self._embed_fn(metinler)
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            cevap = await client.post(f"{self._url}/api/embed", json={"model": self.model, "input": metinler})
        if cevap.status_code == 404 or "not found" in cevap.text.lower():
            raise RuntimeError(f"'{self.model}' modeli indirilmemiş (ollama pull {self.model}).")
        cevap.raise_for_status()
        vektorler = cevap.json().get("embeddings") or []
        if len(vektorler) != len(metinler):
            raise RuntimeError("Embedding cevabı beklenen sayıda değil.")
        return vektorler

    # ------------------------------------------------------------ hazırlık
    async def hazirla(self, araclar: list[ToolSpec]) -> None:
        """Araçların vektörlerini bir kez hesaplar (açılışta)."""
        self.hazir = False
        if not self.enabled:
            self.hata = "kapalı (.env: TOOL_ROUTER_ENABLED=false)"
            return
        if len(araclar) <= self.top_k:
            self.hata = "araç sayısı az, gerek yok"
            return
        try:
            vektorler = await self._embed([arac_metni(a) for a in araclar])
        except Exception as exc:
            self.hata = str(exc) or exc.__class__.__name__
            log.warning("Araç seçici hazırlanamadı, tüm araçlar gönderilecek: %s", self.hata)
            return
        self._vektorler = {a.name: _normalize(v) for a, v in zip(araclar, vektorler)}
        self.hazir = True
        self.hata = None
        log.info("Araç seçici hazır: %d araç, her mesajda en fazla %d araç (%s)", len(araclar), self.top_k, self.model)

    # ------------------------------------------------------------ seçim
    async def sec(self, mesaj: str, ek: list[str] | None = None) -> Secim:
        """Mesaja en uygun araçları seçer. ``ek``: her durumda eklenecek araçlar (önceki tur)."""
        if not self.hazir:
            return Secim(None)
        try:
            sorgu = _normalize((await self._embed([_SORGU_TALIMATI + mesaj]))[0])
        except Exception as exc:
            log.warning("Araç seçimi yapılamadı, tüm araçlar gönderiliyor: %s", exc)
            return Secim(None)
        puanlar = {ad: _kosinus(sorgu, v) for ad, v in self._vektorler.items()}
        sirali = sorted(puanlar, key=puanlar.get, reverse=True)  # type: ignore[arg-type]
        secilen = sirali[: self.top_k]
        for ad in ek or []:
            if ad in self._vektorler and ad not in secilen:
                secilen.append(ad)
        return Secim(secilen, {ad: round(puanlar[ad], 4) for ad in secilen})

    def durum(self) -> dict:
        return {"acik": self.enabled, "hazir": self.hazir, "model": self.model, "k": self.top_k,
                "arac_sayisi": len(self._vektorler), "not": self.hata}
