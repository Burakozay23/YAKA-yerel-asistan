"""Ekran ve güç araçları: ekran kilidi, bilgisayara mesaj, uyku, zamanlanmış kapatma.

Senaryo: Bilgisayarı açık unutup çıktın → kilitle; evdekilere ekrandan mesaj bırak;
gece uzaktan kapat.
"""

from __future__ import annotations

import subprocess
from typing import Annotated, Any

from pydantic import Field

from app.tools import winapi
from app.tools.base import Risk, ToolContext, ToolError
from app.tools.registry import arac


@arac(
    etiket="Bilgisayarın ekranını kilitler",
    ornekler=("Bilgisayarı kilitle", "ekranı kilitle", "masadan kalktım, kilitle"),
    risk=Risk.DUSUK,
    kategori="guc",
)
def ekrani_kilitle(ctx: ToolContext) -> dict[str, Any]:
    """Lock the computer screen (like pressing Win+L). Programs keep running.

    Use when the user wants to lock the computer (e.g. "Bilgisayarı kilitle").
    Note: media keys may not work while the screen is locked.
    Do NOT use to turn the computer off or put it to sleep -> use `kapatma_zamanla` or `uyku_moduna_al`.

    Returns:
        Confirmation that the screen was locked.
    """
    winapi.ekrani_kilitle()
    return {"kilitlendi": True, "ozet": "Ekran kilitlendi"}


@arac(
    etiket="Bilgisayarın ekranında bildirim/mesaj gösterir",
    ornekler=("Bilgisayara 'yemek hazır' yaz", "ekranda mesaj göster", "bilgisayardakine 5 dakikaya geliyorum de"),
    risk=Risk.DUSUK,
    kategori="guc",
)
def bildirim_goster(ctx: ToolContext, mesaj: str, baslik: str = "Yerel Ajan") -> dict[str, Any]:
    """Show a notification message on the computer screen right now.

    Use to leave a message for someone at the computer or as an instant alert
    (e.g. "Bilgisayara 'yemek hazır' yaz").
    Do NOT use for a reminder at a later time -> use the reminder tool (hatirlatici_ekle).

    Args:
        mesaj: The message text to show.
        baslik: Short title of the notification.

    Returns:
        Whether a notification or a message box was shown.
    """
    mesaj = mesaj.strip()
    if not mesaj or len(mesaj) > 500:
        raise ToolError("Mesaj boş olmamalı ve en fazla 500 karakter olmalı.")
    yol = winapi.bildirim(baslik.strip() or "Yerel Ajan", mesaj)
    return {"gosterildi": True, "yontem": yol, "ozet": "Bilgisayarda mesaj gösterildi"}


@arac(
    etiket="Bilgisayarı uyku moduna alır",
    ornekler=("Bilgisayarı uyut", "uyku moduna al"),
    risk=Risk.YUKSEK,
    kategori="guc",
    describe=lambda ctx, p: "Bilgisayar birkaç saniye sonra UYKU moduna geçecek. Ajanla bağlantı kopacak.",
)
def uyku_moduna_al(ctx: ToolContext) -> dict[str, Any]:
    """Put the computer to sleep. The agent will be unreachable until the computer wakes up.

    Use only when the user explicitly asks to sleep the computer (e.g. "Bilgisayarı uyut").
    Do NOT use to lock the screen -> use `ekrani_kilitle`. Do NOT use to shut down -> use `kapatma_zamanla`.

    Returns:
        Confirmation that sleep was requested.
    """
    winapi.uyku_moduna_al()
    return {"istendi": True, "ozet": "Uyku moduna geçiliyor"}


@arac(
    etiket="Bilgisayarı belirli bir süre sonra kapatır",
    ornekler=("Bilgisayarı 10 dakika sonra kapat", "yarım saat sonra bilgisayarı kapat", "bilgisayarı kapat"),
    risk=Risk.YUKSEK,
    kategori="guc",
    describe=lambda ctx, p: (
        f"Bilgisayar {p.get('gecikme_dakika')} dakika sonra KAPATILACAK. "
        "İptal etmek için 'kapatmayı iptal et' diyebilirsin."
    ),
)
def kapatma_zamanla(
    ctx: ToolContext, gecikme_dakika: Annotated[int, Field(ge=1, le=240)] = 1
) -> dict[str, Any]:
    """Schedule this computer to shut down after a delay.

    Use only when the user explicitly asks to shut down / turn off the computer
    (e.g. "Bilgisayarı 10 dakika sonra kapat"). If no time is given, use 1 minute.
    Do NOT use to close a single app -> use `uygulama_kapat`.
    To cancel a scheduled shutdown -> use `kapatmayi_iptal_et`.

    Args:
        gecikme_dakika: Minutes to wait before shutting down (1-240).

    Returns:
        Confirmation that the shutdown was scheduled.
    """
    winapi.windows_gerekli()
    proc = subprocess.run(  # noqa: S603,S607 - sabit komut, sayı doğrulanmış
        ["shutdown", "/s", "/t", str(gecikme_dakika * 60)], capture_output=True, timeout=10, check=False
    )
    if proc.returncode != 0:
        raise ToolError("Kapatma zamanlanamadı (zaten zamanlanmış bir kapatma olabilir).")
    return {"gecikme_dakika": gecikme_dakika, "ozet": f"{gecikme_dakika} dk sonra kapanacak"}


@arac(
    etiket="Zamanlanmış kapatmayı iptal eder",
    ornekler=("Kapatmayı iptal et", "bilgisayarı kapatma, vazgeçtim"),
    risk=Risk.DUSUK,
    kategori="guc",
)
def kapatmayi_iptal_et(ctx: ToolContext) -> dict[str, Any]:
    """Cancel a previously scheduled computer shutdown.

    Use when the user says to cancel / stop the shutdown (e.g. "Kapatmayı iptal et").
    Do NOT use to schedule a shutdown -> use `kapatma_zamanla`.

    Returns:
        Whether a scheduled shutdown was cancelled.
    """
    winapi.windows_gerekli()
    proc = subprocess.run(["shutdown", "/a"], capture_output=True, timeout=10, check=False)  # noqa: S603,S607
    cancelled = proc.returncode == 0
    return {"iptal_edildi": cancelled, "ozet": "Kapatma iptal edildi" if cancelled else "Zamanlanmış kapatma yoktu"}
