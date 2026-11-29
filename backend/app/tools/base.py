"""Araç sisteminin ortak tipleri.

Yerel araçlar ve MCP araçları aynı :class:`ToolSpec` arayüzüyle temsil edilir.
Böylece ajan döngüsü ve izin katmanı, bir aracın nereden geldiğini bilmek zorunda kalmaz.
"""

from __future__ import annotations

import platform
from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, Awaitable, Callable

if TYPE_CHECKING:
    from app.config_loader import ApplicationEntry, PermissionLimits
    from app.security.path_guard import PathGuard


class Risk(IntEnum):
    """Bir aracın risk seviyesi. Sayısal sıra önemlidir (büyük = daha riskli)."""

    OKUMA = 0   # yalnızca okur, hiçbir şeyi değiştirmez
    DUSUK = 1   # zararsız bir değişiklik (uygulama açmak gibi)
    ORTA = 2    # geri alınabilir değişiklik (yeni dosya, normal kapatma)
    YUKSEK = 3  # veri kaybı veya ciddi etki ihtimali → kullanıcı onayı şart

    @classmethod
    def parse(cls, name: str) -> "Risk":
        return cls[name.upper()]


class ToolError(Exception):
    """Aracın kullanıcıya/modele gösterilebilecek, hassas bilgi içermeyen hatası."""


class ParamError(Exception):
    """Model geçersiz parametre ürettiğinde fırlatılır."""

    def __init__(self, details: list[str]) -> None:
        super().__init__("; ".join(details))
        self.details = details


class UygulamaAdi(str):
    """Parametre tipi işareti: kullanıcının söylediği uygulama adı (serbest metin).

    Registry şema üretirken parametre açıklamasının sonuna ``applications.yaml``'daki bilinen
    uygulamaların listesini ekler. Adın hangi uygulamaya karşılık geldiğine kod karar verir
    (bkz. :mod:`app.tools.eslestir`); eşleşmezse model "bulunamadı" hatası ve öneriler alır.
    """


@dataclass
class ToolContext:
    """Yerel araçların çalışırken ihtiyaç duyduğu her şey (config, klasör bekçisi...)."""

    apps: dict[str, "ApplicationEntry"]
    guard: "PathGuard"
    limits: "PermissionLimits"
    is_windows: bool = field(default_factory=lambda: platform.system() == "Windows")


@dataclass
class ToolSpec:
    """Modele sunulan ve ajan tarafından çalıştırılan bir aracın tam tanımı."""

    name: str
    description: str            # tam açıklama (docstring'in tamamı)
    short_description: str      # sadece ilk satır (docstring deneyi için)
    schema: dict[str, Any]      # parametrelerin JSON Schema'sı (açıklamalarla)
    short_schema: dict[str, Any]  # açıklamaları çıkarılmış şema
    risk: Risk
    category: str
    source: str                 # "yerel" veya "mcp:<sunucu>"
    validate: Callable[[dict[str, Any]], dict[str, Any]]
    run: Callable[[dict[str, Any]], Awaitable[Any]]
    describe: Callable[[dict[str, Any]], str]
    assess: Callable[[dict[str, Any]], Risk] | None = None
    enabled: bool = True
    require_approval: bool | None = None
    label: str = ""             # kullanıcıya gösterilen Türkçe kısa açıklama (modele gitmez)
    examples: list[str] = field(default_factory=list)  # araç seçicinin kullandığı Türkçe örnekler
    precheck: Callable[[dict[str, Any]], None] | None = None  # onaydan önce kontrol (ToolError fırlatır)

    def to_ollama(self, mode: str = "full") -> dict[str, Any]:
        """Aracı Ollama'nın ``tools`` formatına çevirir."""
        short = mode == "short"
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.short_description if short else self.description,
                "parameters": self.short_schema if short else self.schema,
            },
        }
