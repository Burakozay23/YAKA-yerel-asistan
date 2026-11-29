"""``config/`` klasöründeki YAML dosyalarını okur ve doğrular.

Her dosya için önce kişisel sürüm (``applications.yaml``) aranır; yoksa repodaki
örnek sürüm (``applications.example.yaml``) kullanılır. Kişisel sürümler
``.gitignore`` içindedir, böylece kişisel klasör yolları GitHub'a gitmez.

Bu dosyalar sayesinde uygulama, klasör, araç ve MCP sunucusu eklemek/çıkarmak
için kod değiştirmek gerekmez.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

log = logging.getLogger(__name__)

RiskName = Literal["OKUMA", "DUSUK", "ORTA", "YUKSEK"]


class ConfigError(RuntimeError):
    """Bir config dosyası okunamadığında veya geçersiz olduğunda fırlatılır."""


# ---------------------------------------------------------------- uygulamalar
_ORTAM = re.compile(r"%([A-Za-z0-9_()]+)%")


def yolu_genislet(yol: str) -> str:
    """Config'teki yollarda kullanıcıya özel kısımları açar; böylece dosyalara kullanıcı adı yazılmaz.

    - ``{home}`` ve baştaki ``~`` → kullanıcı klasörü (ör. C:/Users/ad)
    - ``%USERPROFILE%``, ``%LOCALAPPDATA%`` gibi ortam değişkenleri → değerleri
      (tanımsız bir değişken olduğu gibi bırakılır)
    """
    yol = yol.strip().replace("{home}", str(Path.home()))
    if yol == "~" or yol.startswith(("~/", "~\\")):
        yol = str(Path.home()) + yol[1:]
    return _ORTAM.sub(lambda m: os.environ.get(m.group(1), m.group(0)), yol)


class ApplicationEntry(BaseModel):
    display_name: str
    aliases: list[str] = Field(default_factory=list)
    launch: str = Field(..., description="Çalıştırılacak program (tam yol veya PATH'teki ad)")
    args: list[str] = Field(default_factory=list)
    process_names: list[str] = Field(default_factory=list)

    @field_validator("process_names")
    @classmethod
    def _lower(cls, names: list[str]) -> list[str]:
        return [n.lower() for n in names]

    @field_validator("launch")
    @classmethod
    def _genislet(cls, v: str) -> str:
        return v if v.startswith("uri:") else yolu_genislet(v)


class ApplicationsConfig(BaseModel):
    applications: dict[str, ApplicationEntry] = Field(default_factory=dict)

    @field_validator("applications", mode="before")
    @classmethod
    def _bos(cls, v):
        return v or {}

    @field_validator("applications")
    @classmethod
    def _ascii_keys(cls, apps: dict[str, ApplicationEntry]) -> dict[str, ApplicationEntry]:
        for key in apps:
            if not key.isascii() or not key.replace("_", "").isalnum() or key != key.lower():
                raise ValueError(
                    f"Uygulama anahtarı '{key}' küçük harf, ASCII ve alt çizgi olmalı (örn. not_defteri)."
                )
        return apps


# ---------------------------------------------------------------- izinler
class AllowedRoot(BaseModel):
    path: str
    ad: str | None = None  # kısa ad: model "Notlar/alisveris.md" diye yazabilsin
    mode: Literal["read_only", "read_write"] = "read_only"
    default: bool = False

    @field_validator("path")
    @classmethod
    def _genislet(cls, v: str) -> str:
        return yolu_genislet(v)


class PermissionLimits(BaseModel):
    max_read_bytes: int = 200_000
    max_write_bytes: int = 200_000
    max_search_results: int = 50
    blocked_extensions: list[str] = Field(
        default_factory=lambda: [".exe", ".bat", ".cmd", ".ps1", ".vbs", ".dll", ".msi", ".lnk", ".reg"]
    )

    @field_validator("blocked_extensions")
    @classmethod
    def _norm_ext(cls, exts: list[str]) -> list[str]:
        return [e.lower() if e.startswith(".") else f".{e.lower()}" for e in exts]


class PermissionsConfig(BaseModel):
    allowed_roots: list[AllowedRoot] = Field(default_factory=list)
    limits: PermissionLimits = Field(default_factory=PermissionLimits)

    @field_validator("allowed_roots", mode="before")
    @classmethod
    def _bos(cls, v):
        return v or []


# ---------------------------------------------------------------- araçlar
class ToolOverride(BaseModel):
    enabled: bool | None = None  # boş: aracın koddaki varsayılanı (bazı araçlar varsayılan kapalı)
    risk: RiskName | None = None
    require_approval: bool | None = None
    description_override: str | None = None
    etiket: str | None = None  # telefonda gösterilen Türkçe açıklama


class ToolsConfig(BaseModel):
    tools: dict[str, ToolOverride] = Field(default_factory=dict)

    @field_validator("tools", mode="before")
    @classmethod
    def _bos(cls, v):  # "tools:" altında sadece yorum satırı varsa YAML None verir
        return v or {}


# ---------------------------------------------------------------- MCP
class McpToolOverride(BaseModel):
    enabled: bool = True
    risk: RiskName | None = None
    require_approval: bool | None = None
    description_override: str | None = None
    etiket: str | None = None  # telefonda gösterilen Türkçe açıklama
    ornekler: list[str] = Field(default_factory=list)  # araç seçici için Türkçe örnek cümleler


class McpServerEntry(BaseModel):
    enabled: bool = True
    command: str
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None
    default_risk: RiskName = "YUKSEK"
    timeout_seconds: float = 30.0
    tool_overrides: dict[str, McpToolOverride] = Field(default_factory=dict)


class McpServersConfig(BaseModel):
    servers: dict[str, McpServerEntry] = Field(default_factory=dict)

    @field_validator("servers", mode="before")
    @classmethod
    def _bos(cls, v):
        return v or {}

    @field_validator("servers")
    @classmethod
    def _ascii_prefix(cls, servers: dict[str, McpServerEntry]) -> dict[str, McpServerEntry]:
        for key in servers:
            if not key.isascii() or not key.replace("_", "").isalnum() or key != key.lower():
                raise ValueError(f"MCP sunucu adı '{key}' küçük harf, ASCII ve alt çizgi olmalı.")
        return servers


# ---------------------------------------------------------------- hızlı eylemler
class QuickAction(BaseModel):
    etiket: str = Field(..., max_length=24)
    ikon: str = "flash-outline"          # Ionicons adı veya bir emoji
    komut: str = Field(..., max_length=300)
    gonder: bool = True                  # false: komut kutuya yazılır, kullanıcı tamamlar
    arac: str | None = None              # bu araç aktif değilse kart gösterilmez


class QuickActionsConfig(BaseModel):
    otomatik_uygulama_kartlari: bool = True
    kartlar: list[QuickAction] = Field(default_factory=list)

    @field_validator("kartlar", mode="before")
    @classmethod
    def _bos(cls, v):
        return v or []


# ---------------------------------------------------------------- yükleme
def _read_yaml(config_dir: Path, name: str) -> dict[str, Any]:
    personal = config_dir / f"{name}.yaml"
    example = config_dir / f"{name}.example.yaml"
    path = personal if personal.exists() else example
    if not path.exists():
        log.warning("Config bulunamadı: %s (boş kabul edildi)", personal)
        return {}
    if path is example:
        log.info("Kişisel %s.yaml yok, örnek dosya kullanılıyor: %s", name, example.name)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name} okunamadı: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} bir sözlük (key: value) içermeli.")
    return data


class AppConfig(BaseModel):
    """Tüm YAML config dosyalarının tek nesnede toplanmış hali."""

    applications: ApplicationsConfig
    permissions: PermissionsConfig
    tools: ToolsConfig
    mcp: McpServersConfig
    quick_actions: QuickActionsConfig = Field(default_factory=QuickActionsConfig)


def load_app_config(config_dir: Path) -> AppConfig:
    try:
        return AppConfig(
            applications=ApplicationsConfig(**_read_yaml(config_dir, "applications")),
            permissions=PermissionsConfig(**_read_yaml(config_dir, "permissions")),
            tools=ToolsConfig(**_read_yaml(config_dir, "tools")),
            mcp=McpServersConfig(**_read_yaml(config_dir, "mcp_servers")),
            quick_actions=QuickActionsConfig(**_read_yaml(config_dir, "quick_actions")),
        )
    except ConfigError:
        raise
    except Exception as exc:  # pydantic doğrulama hataları
        raise ConfigError(f"Config doğrulanamadı: {exc}") from exc
