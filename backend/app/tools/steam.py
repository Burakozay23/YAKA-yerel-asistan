"""Steam'de yüklü oyunları bulma.

Steam her yüklü oyun için kütüphane klasöründe ``steamapps/appmanifest_<appid>.acf`` dosyası tutar.
Kütüphane klasörlerinin listesi ``steamapps/libraryfolders.vdf`` dosyasındadır. Bu iki dosyadan
oyunların adlarını ve numaralarını (appid) okuyoruz. Oyun ``steam://rungameid/<appid>`` adresiyle
başlatılır; Steam kapalıysa önce Steam açılır.

Steam'in yeri kayıt defterinden (HKCU\\Software\\Valve\\Steam → SteamPath) okunur; bulunamazsa
varsayılan kurulum yerine bakılır.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

# Oyun olmayan Steam bileşenleri
_OYUN_DEGIL = ("steamworks common redistributables", "steam linux runtime", "proton", "steamvr",
               "dedicated server", "soundtrack")
_ONBELLEK: dict[str, object] = {"zaman": 0.0, "veri": {}}
_SURE = 60.0


def steam_klasoru() -> Path | None:
    if sys.platform == "win32":  # pragma: no cover - Windows
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                yol = Path(winreg.QueryValueEx(key, "SteamPath")[0])
                if yol.is_dir():
                    return yol
        except OSError:
            pass
        varsayilan = Path("C:/Program Files (x86)/Steam")
        return varsayilan if varsayilan.is_dir() else None
    return None


def kutuphaneler(steam: Path) -> list[Path]:
    yollar = [steam]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        metin = vdf.read_text(encoding="utf-8", errors="replace")
        for ham in re.findall(r'"path"\s+"([^"]+)"', metin):
            yol = Path(ham.replace("\\\\", "\\"))
            if yol not in yollar:
                yollar.append(yol)
    return [p for p in yollar if (p / "steamapps").is_dir()]


def manifest_oku(metin: str) -> tuple[str, str] | None:
    appid = re.search(r'"appid"\s+"(\d+)"', metin)
    ad = re.search(r'"name"\s+"([^"]+)"', metin)
    if not appid or not ad:
        return None
    return appid.group(1), ad.group(1)


def oyunlar(steam: Path | None = None) -> dict[str, str]:
    """{oyun adı: appid}"""
    simdi = time.monotonic()
    if steam is None and simdi - float(_ONBELLEK["zaman"]) < _SURE:
        return dict(_ONBELLEK["veri"])  # type: ignore[arg-type]

    kok = steam if steam is not None else steam_klasoru()
    bulunan: dict[str, str] = {}
    if kok is not None:
        for kutuphane in kutuphaneler(kok):
            for acf in (kutuphane / "steamapps").glob("appmanifest_*.acf"):
                sonuc = manifest_oku(acf.read_text(encoding="utf-8", errors="replace"))
                if sonuc and not any(k in sonuc[1].lower() for k in _OYUN_DEGIL):
                    bulunan[sonuc[1]] = sonuc[0]
    if steam is None:
        _ONBELLEK.update(zaman=simdi, veri=dict(bulunan))
    return bulunan
