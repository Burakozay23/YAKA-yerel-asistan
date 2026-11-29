"""Web araçları: bilgisayarın tarayıcısında bir site veya arama açma.

Ajan internete kendisi bağlanmaz; sadece bilgisayardaki varsayılan tarayıcıda sayfayı açar.
Senaryo: "Bilgisayarda YouTube'da lo-fi müzik aç", "maç yayınının sitesini aç".
"""

from __future__ import annotations

import webbrowser
from typing import Any, Literal
from urllib.parse import quote_plus, urlparse

from app.tools.base import Risk, ToolContext, ToolError
from app.tools.registry import arac


def adresi_duzelt(adres: str) -> str:
    """Sadece http/https adreslerine izin verir; şema yoksa https ekler."""
    adres = (adres or "").strip()
    if not adres or len(adres) > 2000 or any(c.isspace() for c in adres):
        raise ToolError("Geçersiz web adresi.")
    if "://" not in adres:
        adres = "https://" + adres
    parca = urlparse(adres)
    if parca.scheme not in {"http", "https"} or not parca.netloc or "." not in parca.netloc.split(":")[0]:
        raise ToolError("Sadece http/https web adresleri açılabilir.")
    return adres


def _ac(adres: str) -> None:
    if not webbrowser.open(adres, new=2):
        raise ToolError("Tarayıcı açılamadı.")


@arac(
    etiket="Bir web sitesini bilgisayarın tarayıcısında açar",
    ornekler=("Bilgisayarda youtube.com'u aç", "Netflix'i aç", "github sayfasını aç"),
    risk=Risk.DUSUK,
    kategori="web",
    describe=lambda ctx, p: f"{p['adres']} bilgisayarın tarayıcısında açılacak.",
    onkontrol=lambda ctx, p: adresi_duzelt(p["adres"]) and None,
)
def web_sitesi_ac(ctx: ToolContext, adres: str) -> dict[str, Any]:
    """Open a website in the computer's default web browser.

    Use when the user names a site or gives an address (e.g. "youtube.com'u aç", "Netflix'i aç").
    For well-known sites, use their main address (e.g. "Netflix" -> "netflix.com").
    Do NOT use to search for something -> use `webde_ara`.
    Do NOT use to just open the browser app -> use `uygulama_ac`.

    Args:
        adres: Website address, e.g. "youtube.com" or "https://www.netflix.com".

    Returns:
        The opened address.
    """
    tam = adresi_duzelt(adres)
    _ac(tam)
    return {"adres": tam, "ozet": f"{urlparse(tam).netloc} açıldı"}


@arac(
    etiket="Google'da veya YouTube'da arama açar",
    ornekler=("YouTube'da lo-fi müzik aç", "Google'da hava durumunu ara", "YouTube'da maç özetini bul"),
    risk=Risk.DUSUK,
    kategori="web",
)
def webde_ara(ctx: ToolContext, sorgu: str, nerede: Literal["google", "youtube"] = "google") -> dict[str, Any]:
    """Open a Google or YouTube search in the computer's browser.

    Use when the user wants to search for something or play something on YouTube
    (e.g. "YouTube'da lo-fi müzik aç" -> nerede=youtube, "Google'da hava durumunu ara").
    The results are shown on the computer screen; the agent does not read them.
    Do NOT use when the user gives a website address -> use `web_sitesi_ac`.

    Args:
        sorgu: What to search for.
        nerede: "google" or "youtube".

    Returns:
        The opened search address.
    """
    sorgu = sorgu.strip()
    if not sorgu or len(sorgu) > 300:
        raise ToolError("Arama metni boş veya çok uzun.")
    if nerede == "youtube":
        adres = "https://www.youtube.com/results?search_query=" + quote_plus(sorgu)
    else:
        adres = "https://www.google.com/search?q=" + quote_plus(sorgu)
    _ac(adres)
    return {"adres": adres, "ozet": f"{'YouTube' if nerede == 'youtube' else 'Google'}: {sorgu}"}
