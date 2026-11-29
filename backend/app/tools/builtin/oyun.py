"""Oyun araçları: Steam'de yüklü oyunları listeleme ve uzaktan başlatma.

Senaryo: Oyunun açılması uzun sürüyor; masaya geçmeden telefondan başlatırsın.
"""

from __future__ import annotations

import os
from typing import Any

from app.tools import steam
from app.tools.base import Risk, ToolContext, ToolError
from app.tools.eslestir import eslestir, tek_sec
from app.tools.registry import arac


def _oyun_bul(ad: str) -> tuple[str, str]:
    oyunlar = steam.oyunlar()
    if not oyunlar:
        raise ToolError("Steam bulunamadı veya Steam'de yüklü oyun yok.")
    secilen, esitler = tek_sec(eslestir(ad, {k: [k] for k in oyunlar}, esik=1.0))
    if secilen:
        return secilen, oyunlar[secilen]
    if esitler:
        raise ToolError(f"'{ad}' birden fazla oyuna uyuyor: {', '.join(esitler[:5])}. Hangisi?")
    ornek = ", ".join(sorted(oyunlar)[:10])
    raise ToolError(f"'{ad}' adında yüklü bir Steam oyunu bulunamadı. Yüklü oyunlardan bazıları: {ornek}.")


def _baslat_onkontrol(ctx: ToolContext, params: dict[str, Any]) -> None:
    _oyun_bul(params["oyun"])


@arac(
    etiket="Steam'de yüklü oyunları listeler",
    ornekler=("Hangi oyunlarım yüklü?", "Steam oyunlarımı listele", "oyunlarım neler?"),
    risk=Risk.OKUMA,
    kategori="oyun",
)
def oyunlari_listele(ctx: ToolContext) -> dict[str, Any]:
    """List the games installed in Steam on this computer.

    Use when the user asks which games are installed or available
    (e.g. "Hangi oyunlarım yüklü?", "Steam oyunlarımı listele").
    Do NOT use to start a game -> use `oyun_baslat`.

    Returns:
        The names of installed Steam games.
    """
    oyunlar = steam.oyunlar()
    if not oyunlar:
        raise ToolError("Steam bulunamadı veya Steam'de yüklü oyun yok.")
    return {"oyunlar": sorted(oyunlar), "ozet": f"{len(oyunlar)} yüklü oyun"}


@arac(
    etiket="Steam'deki bir oyunu başlatır",
    ornekler=("Counter-Strike'ı aç", "oyunu başlat", "Euro Truck Simulator'u başlat", "CS2'yi aç"),
    risk=Risk.DUSUK,
    kategori="oyun",
    describe=lambda ctx, p: f"'{_oyun_bul(p['oyun'])[0]}' Steam üzerinden başlatılacak.",
    onkontrol=_baslat_onkontrol,
)
def oyun_baslat(ctx: ToolContext, oyun: str) -> dict[str, Any]:
    """Start a game installed in Steam (Steam opens first if it is closed).

    Use when the user wants to play / start / open a GAME
    (e.g. "Counter-Strike'ı aç", "Euro Truck Simulator'u başlat").
    Games take a while to load, so the user often starts them remotely before sitting down.
    Do NOT use for normal apps like Chrome or Discord -> use `uygulama_ac`.
    Do NOT use to see which games exist -> use `oyunlari_listele`.

    Args:
        oyun: Game name as the user said it; it does not need to be exact.

    Returns:
        The name of the started game.
    """
    ad, appid = _oyun_bul(oyun)
    if not ctx.is_windows:
        raise ToolError("Oyun başlatma yalnızca Windows'ta çalışır.")
    os.startfile(f"steam://rungameid/{appid}")  # type: ignore[attr-defined]  # noqa: S606
    return {"oyun": ad, "baslatildi": True,
            "not": "Oyunun açılması biraz sürebilir.", "ozet": f"{ad} başlatılıyor"}
