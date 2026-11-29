"""Bilgisayarda yüklü uygulamaları Başlat menüsü ve masaüstü kısayollarından bulma.

``applications.yaml``'da olmayan bir uygulama (ör. Steam, Discord, bir oyun) istendiğinde
buradan bulunur. Bu uygulamalar listede olmadığı için açılmadan önce kullanıcı onayı istenir.

Taranan yerler (alt klasörler dahil): Başlat menüsü (tüm kullanıcılar + bu kullanıcı), masaüstü.
Kaldırma / yardım / web sitesi kısayolları atlanır. Sonuç 2 dakika önbellekte tutulur.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

_ATLA = ("uninstall", "kaldir", "kaldır", "readme", "help", "yardim", "yardım", "website", "web site",
         "documentation", "belgeler", "release notes", "license", "lisans")
_ONBELLEK: dict[str, object] = {"zaman": 0.0, "veri": {}}
_SURE = 120.0


def _klasorler() -> list[Path]:
    yollar = []
    program_data = os.environ.get("ProgramData")
    app_data = os.environ.get("APPDATA")
    user = os.environ.get("USERPROFILE")
    public = os.environ.get("PUBLIC")
    if program_data:
        yollar.append(Path(program_data) / "Microsoft/Windows/Start Menu/Programs")
    if app_data:
        yollar.append(Path(app_data) / "Microsoft/Windows/Start Menu/Programs")
    if user:
        yollar.append(Path(user) / "Desktop")
        yollar.append(Path(user) / "OneDrive/Desktop")
        yollar.append(Path(user) / "OneDrive/Masaüstü")
    if public:
        yollar.append(Path(public) / "Desktop")
    return [p for p in yollar if p.is_dir()]


def tara(klasorler: list[Path] | None = None) -> dict[str, Path]:
    """{görünen ad: kısayol yolu}. ``klasorler`` verilmezse Windows'un varsayılan yerleri taranır."""
    simdi = time.monotonic()
    if klasorler is None and simdi - float(_ONBELLEK["zaman"]) < _SURE:
        return dict(_ONBELLEK["veri"])  # type: ignore[arg-type]

    bulunan: dict[str, Path] = {}
    for kok in klasorler if klasorler is not None else _klasorler():
        for yol in kok.rglob("*"):
            if yol.suffix.lower() not in {".lnk", ".url"} or not yol.is_file():
                continue
            ad = yol.stem.strip()
            if not ad or any(k in ad.lower() for k in _ATLA):
                continue
            bulunan.setdefault(ad, yol)
    if klasorler is None:
        _ONBELLEK.update(zaman=simdi, veri=dict(bulunan))
    return bulunan
