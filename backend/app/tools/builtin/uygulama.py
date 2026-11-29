"""Uygulama araçları: açma, durum, açık pencereler, süreçler, kapatma.

Uygulama adları serbest metindir; hangi uygulamaya karşılık geldiğine kod karar verir:
1. ``config/applications.yaml``'daki uygulamalar (ad, görünen ad, takma adlar) → onaysız açılır.
2. Listede yoksa Başlat menüsü / masaüstü kısayolları (Steam, Discord...) → açmadan önce onay istenir.
3. Durum ve kapatma için ayrıca o an açık pencerelerin başlıkları da aranır (oyunlar dahil).
Hiçbir araç kabuk (shell) kullanmaz; model komut satırı yazamaz.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from typing import Annotated, Any, Literal

import psutil
from pydantic import Field

from app.tools import kisayollar, pencere
from app.tools.base import Risk, ToolContext, ToolError, UygulamaAdi
from app.tools.eslestir import eslestir, tek_sec
from app.tools.registry import arac

# Kapatma isteğinden sonra uygulamanın gerçekten kapandığını kontrol etmek için beklenecek süre
KAPANMA_BEKLEME_SN = 5.0

# Bu süreçler asla kapatılmaz (sistemin çalışması için gerekli veya ajanın kendisi)
_KORUNAN = {"system", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe", "smss.exe", "wininit.exe",
            "svchost.exe", "dwm.exe", "explorer.exe", "fontdrvhost.exe", "ollama.exe", "ollama app.exe"}


# ------------------------------------------------------------------ yardımcılar
def _own_pids() -> set[int]:
    """Sunucunun kendi süreci ve ebeveyni: bunlar asla kapatılmaz."""
    pids = {os.getpid()}
    try:
        pids.add(os.getppid())
    except Exception:
        pass
    return pids


def _proc_name(pid: int) -> str:
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return ""


def _matching_processes(process_names: list[str]) -> list[psutil.Process]:
    wanted = {n.lower() for n in process_names}
    own = _own_pids()
    found = []
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info.get("name") or "").lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if name in wanted and proc.pid not in own:
            found.append(proc)
    return found


def _memory_mb(pids: set[int]) -> float:
    total = 0
    for pid in pids:
        try:
            total += psutil.Process(pid).memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return round(total / 1024 / 1024, 1)


def _alive(pids: set[int]) -> set[int]:
    alive = set()
    for pid in pids:
        try:
            proc = psutil.Process(pid)
            if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                alive.add(pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return alive


def _wait_closed(ctx: ToolContext, pids: set[int], timeout: float) -> bool:
    """Uygulama gerçekten kapandı mı? Süreçler bittiyse veya (Windows'ta) açık penceresi kalmadıysa evet.

    Böylece araç, işe yarayıp yaramadığını kontrol etmeden "kapatıldı" demez.
    """
    deadline = time.monotonic() + timeout
    while True:
        alive = _alive(pids)
        if not alive:
            return True
        if ctx.is_windows and not pencere.gorunur_pencereler(alive):
            return True  # arka planda süreç kalsa da kullanıcı için uygulama kapandı
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.3)


def _liste_adaylari(ctx: ToolContext) -> dict[str, list[str]]:
    return {
        key: [key, e.display_name, *e.aliases, *[p.removesuffix(".exe") for p in e.process_names]]
        for key, e in ctx.apps.items()
    }


def _listedeki(ctx: ToolContext, ad: str) -> str | None:
    secilen, _ = tek_sec(eslestir(ad, _liste_adaylari(ctx), esik=2.0))
    return secilen


def _kisayol(ad: str) -> tuple[str, Any] | None:
    kisayol = kisayollar.tara()
    secilen, esitler = tek_sec(eslestir(ad, {k: [k] for k in kisayol}, esik=2.5))
    if secilen:
        return secilen, kisayol[secilen]
    if esitler:
        raise ToolError(f"'{ad}' birden fazla uygulamaya uyuyor: {', '.join(esitler[:5])}. Hangisi?")
    return None


@dataclass
class Hedef:
    ad: str
    pids: set[int]
    kaynak: str  # "liste" | "pencere"


def _hedef_bul(ctx: ToolContext, ad: str, *, zorunlu: bool) -> Hedef | None:
    """Durum / kapatma için hedef uygulamayı bulur: önce listedeki uygulamalar, sonra açık pencereler."""
    key = _listedeki(ctx, ad)
    if key:
        entry = ctx.apps[key]
        return Hedef(entry.display_name, {p.pid for p in _matching_processes(entry.process_names)}, "liste")

    pencereler = [w for w in pencere.pencereleri_listele() if w.pid not in _own_pids()]
    if pencereler:
        adaylar = {str(i): [w.baslik, _proc_name(w.pid).removesuffix(".exe")] for i, w in enumerate(pencereler)}
        sonuclar = eslestir(ad, adaylar, esik=2.0)
        if sonuclar:
            en_iyi = sonuclar[0].puan
            secilenler = [pencereler[int(s.anahtar)] for s in sonuclar if abs(s.puan - en_iyi) < 1e-9]
            programlar = {_proc_name(w.pid).lower() for w in secilenler}
            if len(programlar) > 1:
                basliklar = ", ".join(f"'{w.baslik[:40]}'" for w in secilenler[:5])
                raise ToolError(f"'{ad}' birden fazla açık pencereye uyuyor: {basliklar}. Hangisi?")
            return Hedef(secilenler[0].baslik, {w.pid for w in secilenler}, "pencere")

    if zorunlu:
        acik = ", ".join(sorted({w.baslik[:30] for w in pencereler})[:8]) if pencereler else ""
        ek = f" Açık pencereler: {acik}." if acik else ""
        raise ToolError(f"'{ad}' adında açık bir uygulama bulunamadı.{ek}")
    return None


def _korunuyor(pids: set[int]) -> bool:
    return any(_proc_name(pid).lower() in _KORUNAN for pid in pids)


# ------------------------------------------------------------------ uygulama aç
def _ac_onkontrol(ctx: ToolContext, params: dict[str, Any]) -> None:
    ad = params["uygulama"]
    if _listedeki(ctx, ad) or _kisayol(ad):
        return
    raise ToolError(
        f"'{ad}' bu bilgisayarda bulunamadı (ne izinli listede ne Başlat menüsünde). "
        "Bir Steam oyunuysa oyun_baslat aracını kullan."
    )


def _ac_risk(ctx: ToolContext, params: dict[str, Any]) -> Risk:
    # Listedekiler onaysız; listede olmayan (Başlat menüsünden bulunan) uygulamalar onay ister.
    return Risk.DUSUK if _listedeki(ctx, params["uygulama"]) else Risk.YUKSEK


def _ac_aciklama(ctx: ToolContext, params: dict[str, Any]) -> str:
    ad = params["uygulama"]
    key = _listedeki(ctx, ad)
    if key:
        return f"{ctx.apps[key].display_name} açılacak."
    bulunan = _kisayol(ad)
    if bulunan:
        return f"'{bulunan[0]}' açılacak (izinli listede yok, Başlat menüsünden bulundu: {bulunan[1].name})."
    return f"'{ad}' açılacak."


@arac(
    etiket="Bir uygulamayı açar (listedekiler hemen, diğerleri onayla)",
    ornekler=("Chrome'u aç", "Steam'i başlat", "Discord'u aç", "hesap makinesini aç", "Spotify'ı aç"),
    risk=Risk.DUSUK,
    kategori="uygulama",
    describe=_ac_aciklama,
    assess=_ac_risk,
    onkontrol=_ac_onkontrol,
)
def uygulama_ac(ctx: ToolContext, uygulama: UygulamaAdi) -> dict[str, Any]:
    """Open (start) an application on this computer.

    Use when the user wants to open, launch or start a program
    (e.g. "Chrome'u aç", "Steam'i başlat", "Discord'u aç").
    Apps in the known list open directly; other installed apps are found in the Start menu
    (the user is asked to confirm those).
    Do NOT use to start a Steam GAME -> use `oyun_baslat`.
    Do NOT use to open a website -> use `web_sitesi_ac`.
    Do NOT use to check whether an app is already running -> use `uygulama_durumu`.

    Args:
        uygulama: Application name as the user said it (e.g. "chrome", "steam").

    Returns:
        Whether the app was started and whether it was already running.
    """
    key = _listedeki(ctx, uygulama)
    if key:
        entry = ctx.apps[key]
        was_running = bool(_matching_processes(entry.process_names))
        if entry.launch.startswith("uri:"):
            if not ctx.is_windows:
                raise ToolError("URI ile başlatma yalnızca Windows'ta destekleniyor.")
            os.startfile(entry.launch[4:])  # type: ignore[attr-defined]  # noqa: S606
        else:
            executable = entry.launch
            if not os.path.isabs(executable):
                executable = shutil.which(executable) or ""
            if not executable or not os.path.exists(executable):
                # Tanımlı yol yanlışsa (ör. program başka diske kurulu) aynı uygulamanın kısayolunu dene.
                kisayol = _kisayol(entry.display_name) if ctx.is_windows else None
                if kisayol:
                    os.startfile(str(kisayol[1]))  # type: ignore[attr-defined]  # noqa: S606
                    return {"uygulama": entry.display_name, "baslatildi": True, "zaten_calisiyordu": was_running,
                            "not": "applications.yaml'daki yol bulunamadı, Başlat menüsü kısayolu kullanıldı.",
                            "ozet": f"{entry.display_name} başlatıldı"}
                raise ToolError(
                    f"{entry.display_name} bu bilgisayarda bulunamadı. "
                    "applications.yaml içindeki 'launch' yolunu kontrol edin."
                )
            flags = 0
            if ctx.is_windows:
                flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
            subprocess.Popen(  # noqa: S603  (shell yok, komut config'ten)
                [executable, *entry.args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=flags,
            )
        return {"uygulama": entry.display_name, "baslatildi": True, "zaten_calisiyordu": was_running,
                "ozet": f"{entry.display_name} başlatıldı"}

    bulunan = _kisayol(uygulama)
    if not bulunan:
        raise ToolError(f"'{uygulama}' bu bilgisayarda bulunamadı.")
    if not ctx.is_windows:
        raise ToolError("Kısayoldan uygulama açmak yalnızca Windows'ta destekleniyor.")
    os.startfile(str(bulunan[1]))  # type: ignore[attr-defined]  # noqa: S606 - kullanıcı onayladı
    return {"uygulama": bulunan[0], "baslatildi": True, "kaynak": "Başlat menüsü",
            "ozet": f"{bulunan[0]} başlatıldı"}


# ------------------------------------------------------------------ durum / listeler
@arac(
    etiket="Bir uygulamanın açık olup olmadığına bakar",
    ornekler=("Chrome hâlâ açık mı?", "Spotify çalışıyor mu?", "oyun açıldı mı?"),
    risk=Risk.OKUMA,
    kategori="uygulama",
)
def uygulama_durumu(ctx: ToolContext, uygulama: UygulamaAdi) -> dict[str, Any]:
    """Check whether ONE specific application is currently open.

    Use when the user asks about a single, named app
    (e.g. "Chrome hâlâ açık mı?", "Spotify çalışıyor mu?", "oyun açıldı mı?").
    Do NOT use to list all open apps -> use `acik_pencereleri_listele`.
    Do NOT use to start an app -> use `uygulama_ac`.

    Args:
        uygulama: Application name as the user said it (e.g. "chrome").

    Returns:
        Whether it is open, whether it has a visible window, and memory usage in MB.
    """
    hedef = _hedef_bul(ctx, uygulama, zorunlu=False)
    if hedef is None or not hedef.pids:
        ad = hedef.ad if hedef else uygulama
        return {"uygulama": ad, "calisiyor": False, "ozet": f"{ad} açık değil"}
    result: dict[str, Any] = {"uygulama": hedef.ad, "calisiyor": True, "surec_sayisi": len(hedef.pids),
                              "bellek_mb": _memory_mb(hedef.pids)}
    if ctx.is_windows:
        # Store uygulamaları kapatıldıktan sonra bir süre arka planda bekleyebilir:
        # penceresi yoksa kullanıcı için "açık" değildir.
        window_open = bool(pencere.gorunur_pencereler(hedef.pids))
        result["penceresi_acik"] = window_open
        result["ozet"] = f"{hedef.ad} açık" if window_open else f"{hedef.ad} arka planda çalışıyor (penceresi yok)"
    else:
        result["ozet"] = f"{hedef.ad} çalışıyor"
    return result


@arac(
    etiket="Ekranda açık olan uygulamaları listeler",
    ornekler=("Bilgisayarda hangi uygulamalar açık?", "açık pencereleri göster", "şu an ne açık?"),
    risk=Risk.OKUMA,
    kategori="uygulama",
)
def acik_pencereleri_listele(ctx: ToolContext) -> dict[str, Any]:
    """List the applications that are open on the screen (their window titles).

    Use when the user asks what is open on the computer
    (e.g. "Bilgisayarda hangi uygulamalar açık?", "açık pencereleri göster").
    Window titles often show more detail (e.g. the song playing in Spotify, the open document).
    Do NOT use for background processes or what uses the most RAM/CPU -> use `calisan_surecleri_listele`.

    Returns:
        A list of open windows with title and program name.
    """
    if not ctx.is_windows:
        raise ToolError("Bu araç yalnızca Windows'ta çalışır.")
    pencereler = pencere.pencereleri_listele()
    liste = [{"baslik": w.baslik[:80], "program": _proc_name(w.pid)} for w in pencereler][:30]
    return {"pencereler": liste, "ozet": f"{len(liste)} açık pencere"}


@arac(
    etiket="En çok RAM veya işlemci kullanan programları listeler",
    ornekler=("En çok RAM kullanan programlar hangileri?", "bilgisayarı ne yavaşlatıyor?",
              "işlemciyi en çok ne kullanıyor?"),
    risk=Risk.OKUMA,
    kategori="uygulama",
)
def calisan_surecleri_listele(
    ctx: ToolContext,
    siralama: Literal["bellek", "islemci"] = "bellek",
    limit: Annotated[int, Field(ge=1, le=30)] = 10,
) -> dict[str, Any]:
    """List running programs (including background ones) sorted by memory or CPU usage.

    Use when the user asks which programs use the most RAM or CPU, or what is slowing the computer
    (e.g. "En çok RAM kullanan programlar hangileri?", "bilgisayarı ne yavaşlatıyor?").
    Do NOT use to see which apps are open on the screen -> use `acik_pencereleri_listele`.
    Do NOT use for overall CPU/RAM percentages -> use `kaynak_kullanimi`.

    Args:
        siralama: Sort by "bellek" (memory) or "islemci" (CPU).
        limit: How many programs to return (1-30).

    Returns:
        Programs with process count, memory in MB and CPU percent.
    """
    procs = list(psutil.process_iter(["name", "memory_info"]))
    if siralama == "islemci":
        for proc in procs:
            try:
                proc.cpu_percent(None)  # ilk ölçüm: sayaç başlatılır
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        time.sleep(0.6)

    groups: dict[str, dict[str, Any]] = {}
    for proc in procs:
        try:
            name = proc.info.get("name") or "?"
            rss = proc.info["memory_info"].rss if proc.info.get("memory_info") else 0
            cpu = proc.cpu_percent(None) if siralama == "islemci" else 0.0
        except (psutil.NoSuchProcess, psutil.AccessDenied, KeyError):
            continue
        if name.lower() in {"system idle process", "idle"}:
            continue
        group = groups.setdefault(name.lower(), {"ad": name, "surec_sayisi": 0, "bellek": 0, "cpu": 0.0})
        group["surec_sayisi"] += 1
        group["bellek"] += rss
        group["cpu"] += cpu

    key = "cpu" if siralama == "islemci" else "bellek"
    ordered = sorted(groups.values(), key=lambda g: g[key], reverse=True)[:limit]
    cores = psutil.cpu_count(logical=True) or 1
    programs = [
        {"ad": g["ad"], "surec_sayisi": g["surec_sayisi"], "bellek_mb": round(g["bellek"] / 1024 / 1024, 1),
         **({"cpu_yuzde": round(g["cpu"] / cores, 1)} if siralama == "islemci" else {})}
        for g in ordered
    ]
    return {"siralama": siralama, "programlar": programs, "ozet": f"En çok {'işlemci' if siralama == 'islemci' else 'RAM'} kullanan {len(programs)} program"}


# ------------------------------------------------------------------ kapatma
def _kapat_onkontrol(ctx: ToolContext, params: dict[str, Any]) -> None:
    hedef = _hedef_bul(ctx, params["uygulama"], zorunlu=True)
    assert hedef is not None
    if not _alive(hedef.pids):
        raise ToolError(f"{hedef.ad} zaten açık değil.")
    if _korunuyor(hedef.pids):
        raise ToolError(f"{hedef.ad} bir sistem süreci; kapatılamaz.")


def _kapat_aciklama(ctx: ToolContext, params: dict[str, Any], zorla: bool) -> str:
    try:
        hedef = _hedef_bul(ctx, params["uygulama"], zorunlu=True)
        ad = hedef.ad if hedef else params["uygulama"]
    except ToolError:
        ad = params["uygulama"]
    if zorla:
        return f"'{ad}' ZORLA kapatılacak. Kaydedilmemiş veriler kaybolabilir."
    return f"'{ad}' normal şekilde kapatılacak."


@arac(
    etiket="Bir uygulamayı veya oyunu normal şekilde kapatır",
    ornekler=("Chrome'u kapat", "oyunu kapat", "Spotify'ı kapat", "kapat onu"),
    risk=Risk.ORTA,
    kategori="uygulama",
    describe=lambda ctx, p: _kapat_aciklama(ctx, p, False),
    onkontrol=_kapat_onkontrol,
)
def uygulama_kapat(ctx: ToolContext, uygulama: UygulamaAdi) -> dict[str, Any]:
    """Close an application or game normally (like clicking the window's X button).

    The app may ask to save unsaved work. This is the default way to close something
    (e.g. "Chrome'u kapat", "oyunu kapat"). Any open window can be closed by its name or title.
    Do NOT use when the user explicitly asks to FORCE close / kill a frozen app
    -> use `uygulama_zorla_kapat`.
    Do NOT use to pause music -> use `medya_kontrol`.

    Args:
        uygulama: Application name or window title as the user said it (e.g. "chrome").

    Returns:
        Whether the app is really closed (checked after the request).
    """
    hedef = _hedef_bul(ctx, uygulama, zorunlu=True)
    assert hedef is not None
    pids = _alive(hedef.pids)
    if not pids:
        return {"uygulama": hedef.ad, "kapandi": True, "ozet": f"{hedef.ad} zaten açık değildi"}

    if ctx.is_windows:
        windows = pencere.gorunur_pencereler(pids)
        if not windows:
            raise ToolError(
                f"{hedef.ad} arka planda çalışıyor ama açık bir penceresi yok, normal yolla kapatılamıyor. "
                "Zorla kapatmamı istersen açıkça söyle."
            )
        pencere.kapat(windows)  # her pencereye "kapan" mesajı (X'e basmak gibi)
    else:
        for pid in pids:
            try:
                psutil.Process(pid).terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    if not _wait_closed(ctx, pids, KAPANMA_BEKLEME_SN):
        raise ToolError(
            f"{hedef.ad} için kapatma isteği gönderildi ama uygulama hâlâ açık. "
            "Kaydedilmemiş bir belge için soru soruyor olabilir; bilgisayarın ekranına bak. "
            "Zorla kapatmamı istersen açıkça söyle."
        )
    return {"uygulama": hedef.ad, "kapandi": True, "ozet": f"{hedef.ad} kapatıldı"}


@arac(
    etiket="Donmuş bir uygulamayı veya oyunu zorla kapatır",
    ornekler=("Chrome dondu, zorla kapat", "oyun yanıt vermiyor, sonlandır", "zorla kapat"),
    risk=Risk.YUKSEK,
    kategori="uygulama",
    describe=lambda ctx, p: _kapat_aciklama(ctx, p, True),
    onkontrol=_kapat_onkontrol,
)
def uygulama_zorla_kapat(ctx: ToolContext, uygulama: UygulamaAdi) -> dict[str, Any]:
    """Force-kill an application or game immediately, without asking to save.

    Use ONLY when the user explicitly says force close / kill / the app is frozen
    (e.g. "Chrome donmuş, zorla kapat", "oyun yanıt vermiyor, sonlandır"). Unsaved work is lost.
    For a normal close -> use `uygulama_kapat`.

    Args:
        uygulama: Application name or window title as the user said it (e.g. "chrome").

    Returns:
        How many processes were terminated.
    """
    hedef = _hedef_bul(ctx, uygulama, zorunlu=True)
    assert hedef is not None
    pids = _alive(hedef.pids)
    if not pids:
        return {"uygulama": hedef.ad, "sonlandirilan": 0, "ozet": f"{hedef.ad} zaten açık değildi"}
    if _korunuyor(pids):
        raise ToolError(f"{hedef.ad} bir sistem süreci; kapatılamaz.")
    killed = 0
    for pid in pids:
        try:
            psutil.Process(pid).kill()
            killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if not _wait_closed(ctx, pids, KAPANMA_BEKLEME_SN):
        raise ToolError(f"{hedef.ad} zorla kapatılamadı (yetki yetmiyor olabilir).")
    return {"uygulama": hedef.ad, "sonlandirilan": killed, "ozet": f"{hedef.ad} zorla kapatıldı"}
