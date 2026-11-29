"""Kullanıcının söylediği adı (ör. "steam'i", "Counter Strike") aday listesiyle eşleştirme.

Model uygulama/oyun adını serbest metin olarak verir. Burada:
1. Ad sadeleştirilir: Türkçe karakterler → ASCII, büyük/küçük harf, ek ("'i", "'u") ve noktalama atılır.
2. Her aday için puan hesaplanır: tam eşleşme > baştan eşleşme > içerme > kelime örtüşmesi.
3. En yüksek puanı tek bir aday alıyorsa o seçilir; birden fazla aday eşitse belirsizdir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})


def sadelestir(metin: str) -> str:
    metin = (metin or "").replace("İ", "i").replace("I", "ı").lower().translate(_TR)
    metin = re.sub(r"['’`][a-z]*", " ", metin)  # chrome'u → chrome
    return re.sub(r"[^a-z0-9]+", " ", metin).strip()


@dataclass(frozen=True)
class Sonuc:
    anahtar: str
    puan: float


def puanla(sorgu: str, ad: str) -> float:
    q, a = sadelestir(sorgu), sadelestir(ad)
    if not q or not a:
        return 0.0
    if q == a:
        return 4.0
    qs, as_ = q.replace(" ", ""), a.replace(" ", "")
    if qs == as_:
        return 3.8
    if as_.startswith(qs) or qs.startswith(as_):
        return 3.0 if min(len(qs), len(as_)) >= 3 else 0.0
    if len(qs) >= 3 and qs in as_:
        return 2.5
    if len(as_) >= 4 and as_ in qs:
        return 2.0
    q_words, a_words = set(q.split()), set(a.split())
    ortak = {w for w in q_words & a_words if len(w) >= 3}
    if ortak:
        return 1.0 + len(ortak) / max(len(a_words), 1)
    return 0.0


def eslestir(sorgu: str, adaylar: dict[str, list[str]], esik: float = 1.0) -> list[Sonuc]:
    """Her aday anahtarı için, adlarından en iyi puanı alanı kullanarak sıralı sonuç döner."""
    sonuclar = []
    for anahtar, adlar in adaylar.items():
        en_iyi = max((puanla(sorgu, ad) for ad in adlar), default=0.0)
        if en_iyi >= esik:
            sonuclar.append(Sonuc(anahtar, en_iyi))
    return sorted(sonuclar, key=lambda s: s.puan, reverse=True)


def tek_sec(sonuclar: list[Sonuc]) -> tuple[str | None, list[str]]:
    """(seçilen anahtar veya None, belirsizse eşit puanlı adaylar)."""
    if not sonuclar:
        return None, []
    en_iyi = sonuclar[0].puan
    esitler = [s.anahtar for s in sonuclar if abs(s.puan - en_iyi) < 1e-9]
    if len(esitler) == 1:
        return esitler[0], []
    return None, esitler
