"""Windows pencere yardımcıları (ek paket gerektirmez, ctypes ile user32/dwmapi kullanır).

Neden gerekli?
    Bir uygulamayı "normal" kapatmak, penceresine "kapan" (WM_CLOSE) mesajı göndermek demektir;
    tıpkı sağ üstteki X'e basmak gibi. Windows 11'deki Hesap Makinesi gibi Microsoft Store (UWP)
    uygulamalarında pencerenin sahibi uygulamanın kendi süreci değil ``ApplicationFrameHost.exe``'dir.
    Bu yüzden pencereleri kendimiz buluyoruz: süreç kimliği (PID) eşleşen görünür pencereler + içinde
    o sürecin penceresini barındıran UWP çerçeve pencereleri (``ApplicationFrameWindow``).

    "Görünür" sayılmak için pencere ayrıca gizlenmiş (cloaked) olmamalı: Store uygulamaları
    kapatıldıktan veya arka plana alındıktan sonra pencereleri görünmez ama "IsWindowVisible" yine
    doğru döner; DWM'nin "cloaked" bilgisiyle bunları ayıklıyoruz.

Windows dışında bu fonksiyonlar boş liste döner.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

WM_CLOSE = 0x0010
_UWP_FRAME_CLASS = "ApplicationFrameWindow"


@dataclass(frozen=True)
class Pencere:
    hwnd: int
    baslik: str
    pid: int  # UWP çerçevesinde, içindeki uygulamanın PID'i


if sys.platform == "win32":  # pragma: no cover - yalnızca Windows'ta çalışır
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        _dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        _dwmapi = None

    _ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_ENUMPROC, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.EnumChildWindows.argtypes = [wintypes.HWND, _ENUMPROC, wintypes.LPARAM]
    _user32.EnumChildWindows.restype = wintypes.BOOL
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetWindow.restype = wintypes.HWND
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL
    _GW_OWNER = 4
    _DWMWA_CLOAKED = 14

    def _pid_of(hwnd) -> int:
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def _class_of(hwnd) -> str:
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def _title_of(hwnd) -> str:
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value

    def _cloaked(hwnd) -> bool:
        if _dwmapi is None:
            return False
        value = ctypes.c_int(0)
        try:
            _dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd), wintypes.DWORD(_DWMWA_CLOAKED), ctypes.byref(value), ctypes.sizeof(value)
            )
        except Exception:
            return False
        return value.value != 0

    def _uwp_child_pid(hwnd, frame_pid: int) -> int:
        """UWP çerçevesinin içindeki asıl uygulamanın PID'i (bulunamazsa çerçevenin PID'i)."""
        found = [frame_pid]

        def child_cb(child, _lparam):
            pid = _pid_of(child)
            if pid != frame_pid:
                found[0] = pid
                return False
            return True

        callback = _ENUMPROC(child_cb)  # referans tutulmalı (çöp toplayıcı silmesin)
        _user32.EnumChildWindows(hwnd, callback, 0)
        return found[0]

    def pencereleri_listele() -> list[Pencere]:
        """Ekranda gerçekten görünen, başlığı olan üst düzey pencereler."""
        result: list[Pencere] = []

        def cb(hwnd, _lparam):
            try:
                if not _user32.IsWindowVisible(hwnd) or _cloaked(hwnd):
                    return True
                if _user32.GetWindow(hwnd, _GW_OWNER):  # diyalog / araç penceresi
                    return True
                title = _title_of(hwnd).strip()
                if not title or title in {"Program Manager"}:
                    return True
                pid = _pid_of(hwnd)
                if _class_of(hwnd) == _UWP_FRAME_CLASS:
                    pid = _uwp_child_pid(hwnd, pid)
                result.append(Pencere(int(hwnd), title, pid))
            except Exception:
                pass
            return True

        callback = _ENUMPROC(cb)
        _user32.EnumWindows(callback, 0)
        return result

    def gorunur_pencereler(pids: set[int]) -> list[int]:
        """Verilen süreçlere ait, ekranda görünen pencereler (UWP çerçeveleri dahil)."""
        if not pids:
            return []
        return [p.hwnd for p in pencereleri_listele() if p.pid in pids]

    def kapat(windows: list[int]) -> int:
        """Pencerelere "kapan" mesajı gönderir (X'e basmak gibi). Gönderilen mesaj sayısını döner."""
        sent = 0
        for hwnd in windows:
            if _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
                sent += 1
        return sent

else:

    def pencereleri_listele() -> list[Pencere]:
        return []

    def gorunur_pencereler(pids: set[int]) -> list[int]:
        return []

    def kapat(windows: list[int]) -> int:
        return 0
