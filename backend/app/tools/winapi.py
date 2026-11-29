"""Windows'a özgü küçük yardımcılar: medya tuşları, ses, ekran kilidi, uyku, bildirim, pano.

İlke: hiçbir yerde modelden gelen metin bir komut satırına eklenmez. PowerShell gereken yerde
betik SABİT bir metindir; kullanıcının verdiği değerler (bildirim yazısı, pano metni) betiğe
ortam değişkeni olarak, yani veri olarak geçer. Böylece "komut enjeksiyonu" mümkün olmaz.

Windows dışında her fonksiyon :class:`ToolError` fırlatır ("yalnızca Windows'ta çalışır").
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time

from app.tools.base import ToolError

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

# Sanal tuş kodları (Microsoft "Virtual-Key Codes" tablosu)
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3


def windows_gerekli() -> None:
    if not IS_WINDOWS:
        raise ToolError("Bu araç yalnızca Windows'ta çalışır.")


# ------------------------------------------------------------------ klavye tuşları
def tus_bas(vk: int, kez: int = 1) -> None:
    """Bir tuşa basıp bırakır (medya / ses tuşları için)."""
    windows_gerekli()
    import ctypes  # pragma: no cover

    user32 = ctypes.WinDLL("user32")  # pragma: no cover
    keyeventf_extendedkey, keyeventf_keyup = 0x0001, 0x0002  # pragma: no cover
    for _ in range(kez):  # pragma: no cover
        user32.keybd_event(vk, 0, keyeventf_extendedkey, 0)
        user32.keybd_event(vk, 0, keyeventf_extendedkey | keyeventf_keyup, 0)
        time.sleep(0.01)


# ------------------------------------------------------------------ ses (pycaw)
class _Ses:
    """Varsayılan hoparlörün ses düzeyi. COM her iş parçacığında ayrıca başlatılmalıdır."""

    def __enter__(self):
        windows_gerekli()
        try:  # pragma: no cover - Windows
            import comtypes
            from pycaw.pycaw import AudioUtilities
        except ImportError as exc:  # pragma: no cover
            raise ToolError("Ses kontrolü için 'pycaw' paketi kurulu değil (pip install -r requirements.txt).") from exc
        comtypes.CoInitialize()  # pragma: no cover
        self._comtypes = comtypes  # pragma: no cover
        try:  # pragma: no cover
            return AudioUtilities.GetSpeakers().EndpointVolume
        except Exception as exc:
            comtypes.CoUninitialize()
            raise ToolError("Ses aygıtına ulaşılamadı (hoparlör bağlı mı?).") from exc

    def __exit__(self, *exc):  # pragma: no cover - Windows
        self._comtypes.CoUninitialize()
        return False


def ses_oku() -> tuple[int, bool]:
    """(ses düzeyi 0-100, sessiz mi)"""
    with _Ses() as hacim:  # pragma: no cover - Windows
        return round(hacim.GetMasterVolumeLevelScalar() * 100), bool(hacim.GetMute())


def ses_ayarla(seviye: int) -> None:
    with _Ses() as hacim:  # pragma: no cover - Windows
        if hacim.GetMute():
            hacim.SetMute(0, None)
        hacim.SetMasterVolumeLevelScalar(max(0, min(100, seviye)) / 100, None)


def sessiz_ayarla(sessiz: bool) -> None:
    with _Ses() as hacim:  # pragma: no cover - Windows
        hacim.SetMute(1 if sessiz else 0, None)


# ------------------------------------------------------------------ ekran / güç
def ekrani_kilitle() -> None:
    windows_gerekli()
    import ctypes  # pragma: no cover

    if not ctypes.WinDLL("user32").LockWorkStation():  # pragma: no cover
        raise ToolError("Ekran kilitlenemedi.")


def uyku_moduna_al(gecikme_sn: float = 3.0) -> None:
    """Bilgisayarı birkaç saniye sonra uyutur; gecikme, cevabın telefona ulaşabilmesi için."""
    windows_gerekli()

    def _uyut():  # pragma: no cover - Windows
        import ctypes

        time.sleep(gecikme_sn)
        # SetSuspendState(hibernate=False, force=False, disableWakeEvent=False) → uyku
        if not ctypes.WinDLL("powrprof").SetSuspendState(False, False, False):
            log.error("Uyku moduna geçilemedi (bu bilgisayar desteklemiyor olabilir).")

    threading.Thread(target=_uyut, daemon=True).start()  # pragma: no cover


# ------------------------------------------------------------------ PowerShell
def powershell(betik: str, veri: dict[str, str] | None = None, zaman_asimi: float = 15.0) -> str:
    """Sabit bir PowerShell betiği çalıştırır; ``veri`` ortam değişkenleri olarak geçer."""
    windows_gerekli()
    env = os.environ.copy()  # pragma: no cover
    env.update(veri or {})  # pragma: no cover
    try:  # pragma: no cover
        sonuc = subprocess.run(  # noqa: S603,S607 - betik sabit, veri ortam değişkeninde
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + betik],
            env=env,
            capture_output=True,
            timeout=zaman_asimi,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:  # pragma: no cover
        raise ToolError("PowerShell çalıştırılamadı.") from exc
    if sonuc.returncode != 0:  # pragma: no cover
        log.warning("PowerShell hatası: %s", sonuc.stderr.decode("utf-8", "replace")[:300])
        raise ToolError("Windows bu işlemi tamamlayamadı.")
    return sonuc.stdout.decode("utf-8", "replace")  # pragma: no cover


_TOAST = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$t = [System.Security.SecurityElement]::Escape($env:AJAN_BASLIK)
$m = [System.Security.SecurityElement]::Escape($env:AJAN_MESAJ)
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml("<toast scenario='reminder'><visual><binding template='ToastGeneric'><text>$t</text><text>$m</text></binding></visual><actions><action content='Tamam' arguments='dismiss' activationType='system'/></actions><audio src='ms-winsoundevent:Notification.Reminder'/></toast>")
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($toast)
"""


def _mesaj_kutusu(baslik: str, mesaj: str) -> None:  # pragma: no cover - Windows
    """Bildirim gösterilemezse yedek: ekranın önüne gelen bir mesaj kutusu (ayrı iş parçacığında)."""

    def _goster():
        import ctypes

        mb_ok, mb_iconinformation, mb_topmost, mb_setforeground = 0x0, 0x40, 0x40000, 0x10000
        ctypes.WinDLL("user32").MessageBoxW(None, mesaj, baslik, mb_ok | mb_iconinformation | mb_topmost | mb_setforeground)

    threading.Thread(target=_goster, daemon=True).start()


def bildirim(baslik: str, mesaj: str) -> str:
    """Windows bildirimi gösterir. Olmazsa mesaj kutusuna düşer. Hangi yolun kullanıldığını döner."""
    windows_gerekli()
    try:  # pragma: no cover - Windows
        powershell(_TOAST, {"AJAN_BASLIK": baslik[:120], "AJAN_MESAJ": mesaj[:500]})
        return "bildirim"
    except ToolError:  # pragma: no cover
        _mesaj_kutusu(baslik[:120], mesaj[:500])
        return "mesaj_kutusu"


# ------------------------------------------------------------------ pano
def panoya_yaz(metin: str) -> None:
    powershell("Set-Clipboard -Value $env:AJAN_PANO", {"AJAN_PANO": metin})


def panoyu_oku() -> str:
    return powershell("$p = Get-Clipboard -Raw; if ($p) { [Console]::Out.Write($p) }")
