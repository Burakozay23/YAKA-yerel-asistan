"""Medya ve ses araçları.

Senaryo: Bilgisayara hoparlör bağlı, sen başka odadasın; müziği durdurur, şarkıyı geçer, sesi kısarsın.

- Medya tuşları (oynat/duraklat, sonraki, önceki) klavyedeki medya tuşlarına basmakla aynıdır;
  o an ses çalan uygulamaya gider (Spotify, YouTube, Windows Media Player...).
- Ses düzeyi Windows'un ana ses düzeyidir (pycaw paketiyle okunur ve ayarlanır).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from app.tools import winapi
from app.tools.base import Risk, ToolContext, ToolError
from app.tools.registry import arac

_EYLEM_TUSU = {
    "oynat_duraklat": (winapi.VK_MEDIA_PLAY_PAUSE, "Oynat/duraklat"),
    "sonraki": (winapi.VK_MEDIA_NEXT_TRACK, "Sonraki parça"),
    "onceki": (winapi.VK_MEDIA_PREV_TRACK, "Önceki parça"),
    "durdur": (winapi.VK_MEDIA_STOP, "Durdur"),
}


@arac(
    etiket="Müziği/videoyu oynatır, duraklatır, sonraki veya önceki parçaya geçer",
    ornekler=("Müziği durdur", "şarkıyı geç", "sonraki şarkı", "müziği devam ettir", "önceki parçaya dön"),
    risk=Risk.DUSUK,
    kategori="medya",
)
def medya_kontrol(
    ctx: ToolContext, eylem: Literal["oynat_duraklat", "sonraki", "onceki", "durdur"]
) -> dict[str, Any]:
    """Control the music or video that is currently playing (play/pause, next, previous, stop).

    Works like the media keys on a keyboard, for whatever is playing (Spotify, YouTube, ...)
    (e.g. "Müziği durdur", "şarkıyı geç", "müziği devam ettir").
    "oynat_duraklat" toggles: it pauses if playing and resumes if paused.
    Do NOT use to change the volume -> use `ses_seviyesi_ayarla` or `sesi_kapat_ac`.
    Do NOT use to close the music app -> use `uygulama_kapat`.

    Args:
        eylem: One of "oynat_duraklat" (play/pause toggle), "sonraki" (next), "onceki" (previous), "durdur" (stop).

    Returns:
        Which media key was sent.
    """
    if not ctx.is_windows:
        raise ToolError("Bu araç yalnızca Windows'ta çalışır.")
    vk, ad = _EYLEM_TUSU[eylem]
    winapi.tus_bas(vk)
    return {"eylem": eylem, "not": "Komut o an ses çalan uygulamaya gönderildi.", "ozet": ad}


@arac(
    etiket="Bilgisayarın ses düzeyini ve sessizde olup olmadığını söyler",
    ornekler=("Ses kaçta?", "bilgisayarın sesi açık mı?", "ses seviyesi ne?"),
    risk=Risk.OKUMA,
    kategori="medya",
)
def ses_durumu(ctx: ToolContext) -> dict[str, Any]:
    """Tell the current master volume level (0-100) and whether the computer is muted.

    Use for questions like "Ses kaçta?", "bilgisayarın sesi açık mı?".
    Do NOT use to change the volume -> use `ses_seviyesi_ayarla`.

    Returns:
        Volume level 0-100 and mute state.
    """
    seviye, sessiz = winapi.ses_oku()
    return {"seviye": seviye, "sessiz": sessiz,
            "ozet": "Sessizde" if sessiz else f"Ses %{seviye}"}


@arac(
    etiket="Bilgisayarın ses düzeyini ayarlar",
    ornekler=("Sesi 30 yap", "sesi biraz kıs", "sesi aç", "sesi yüzde 50'ye getir", "sesi artır"),
    risk=Risk.DUSUK,
    kategori="medya",
)
def ses_seviyesi_ayarla(
    ctx: ToolContext,
    seviye: Annotated[int | None, Field(ge=0, le=100)] = None,
    degisim: Annotated[int | None, Field(ge=-100, le=100)] = None,
) -> dict[str, Any]:
    """Set the computer's master volume, either to an exact level or up/down by an amount.

    Use "seviye" for an exact level (e.g. "Sesi 30 yap" -> seviye=30) and "degisim" for relative
    changes (e.g. "sesi biraz kıs" -> degisim=-10, "sesi artır" -> degisim=10). Give only one of them.
    Setting the volume also unmutes.
    Do NOT use to mute completely -> use `sesi_kapat_ac`.
    Do NOT use to pause music -> use `medya_kontrol`.

    Args:
        seviye: Exact volume level 0-100.
        degisim: Relative change, e.g. -10 (quieter) or 10 (louder).

    Returns:
        The new volume level.
    """
    if (seviye is None) == (degisim is None):
        raise ToolError("'seviye' (kesin değer) veya 'degisim' (artır/azalt) parametrelerinden yalnızca biri verilmeli.")
    mevcut, _ = winapi.ses_oku()
    yeni = seviye if seviye is not None else max(0, min(100, mevcut + (degisim or 0)))
    winapi.ses_ayarla(yeni)
    return {"onceki": mevcut, "yeni": yeni, "ozet": f"Ses %{mevcut} → %{yeni}"}


@arac(
    etiket="Bilgisayarı sessize alır veya sesi geri açar",
    ornekler=("Bilgisayarı sessize al", "sesi tamamen kapat", "sessizden çıkar"),
    risk=Risk.DUSUK,
    kategori="medya",
)
def sesi_kapat_ac(ctx: ToolContext, sessiz: bool) -> dict[str, Any]:
    """Mute or unmute the computer completely.

    Use when the user wants total silence or to undo it
    (e.g. "Bilgisayarı sessize al" -> sessiz=true, "sessizden çıkar" -> sessiz=false).
    Do NOT use for "a bit quieter/louder" -> use `ses_seviyesi_ayarla`.

    Args:
        sessiz: true to mute, false to unmute.

    Returns:
        The new mute state.
    """
    winapi.sessiz_ayarla(sessiz)
    return {"sessiz": sessiz, "ozet": "Sessize alındı" if sessiz else "Ses açıldı"}
