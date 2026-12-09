"""Ortak test yardımcıları: geçici config/veri klasörleri ve sahte (scripted) LLM."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.settings import Settings


class FakeLLM:
    """Önceden yazılmış cevapları sırayla döndüren sahte model.

    Gerçek Ollama olmadan ajan döngüsünü, onay akışını ve hata durumlarını test etmeyi sağlar.
    """

    model = "sahte-model"

    def __init__(self, replies: list[dict[str, Any]] | None = None) -> None:
        self.replies = list(replies or [])
        self.calls: list[dict[str, Any]] = []

    def queue(self, *replies: dict[str, Any]) -> None:
        self.replies.extend(replies)

    async def chat(self, messages, tools):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        if not self.replies:
            return {"role": "assistant", "content": "Tamam."}
        return self.replies.pop(0)


def tool_call(name: str, **arguments: Any) -> dict[str, Any]:
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]}


def answer(text: str) -> dict[str, Any]:
    return {"role": "assistant", "content": text}


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    """Geçici bir proje düzeni: config/, izinli klasör (rw), salt okunur klasör, dışarıdaki klasör."""
    root_rw = tmp_path / "AjanTest"
    root_ro = tmp_path / "SaltOkunur"
    outside = tmp_path / "Disari"
    for d in (root_rw, root_ro, outside):
        d.mkdir()
    (root_rw / "notlar.txt").write_text("merhaba dünya", encoding="utf-8")
    (root_rw / "alt").mkdir()
    (root_rw / "alt" / "rapor.txt").write_text("rapor", encoding="utf-8")
    (root_ro / "okunur.txt").write_text("sadece oku", encoding="utf-8")
    (outside / "gizli.txt").write_text("gizli", encoding="utf-8")

    config = tmp_path / "config"
    config.mkdir()
    sleep = shutil.which("sleep") or "sleep"
    (config / "applications.yaml").write_text(yaml.safe_dump({
        "applications": {
            "uyuyan": {"display_name": "Uyuyan Test", "launch": sleep, "args": ["30"], "process_names": ["sleep"]},
            "olmayan": {"display_name": "Olmayan Uygulama", "launch": "/yok/boyle/bir/program", "process_names": ["yok"]},
        }
    }), encoding="utf-8")
    (config / "permissions.yaml").write_text(yaml.safe_dump({
        "allowed_roots": [
            {"path": str(root_rw), "mode": "read_write", "default": True},
            {"path": str(root_ro), "mode": "read_only", "ad": "Arsiv"},
        ],
        "limits": {"max_read_bytes": 1000, "max_write_bytes": 1000},
    }), encoding="utf-8")
    # Dosya araçları varsayılan olarak kapalıdır; testlerde config üzerinden açılır
    # (kullanıcının gerçekte izleyeceği yolun aynısı).
    dosya = ["klasor_listele", "dosya_ara", "dosya_oku", "dosya_bilgisi", "dosya_olustur", "dosya_sil"]
    (config / "tools.yaml").write_text(yaml.safe_dump({
        "tools": {
            "kapatma_zamanla": {"enabled": False},
            "kapatmayi_iptal_et": {"enabled": False},
            **{name: {"enabled": True} for name in dosya},
        }
    }), encoding="utf-8")
    backend = Path(__file__).resolve().parents[1]
    (config / "mcp_servers.yaml").write_text(yaml.safe_dump({
        "servers": {
            "notlar": {
                "command": sys.executable,
                "args": ["-m", "mcp_servers.yerel_notlar"],
                "cwd": str(backend),
                "env": {"NOTLAR_DIR": str(tmp_path / "notlar")},
                "default_risk": "ORTA",
                "tool_overrides": {"notlari_listele": {"risk": "OKUMA"}, "not_sil": {"risk": "YUKSEK"}},
            }
        }
    }), encoding="utf-8")
    return {"tmp": tmp_path, "config": config, "rw": root_rw, "ro": root_ro, "outside": outside}


@pytest.fixture
def settings(workspace) -> Settings:
    return Settings(
        _env_file=None,
        config_dir=workspace["config"],
        data_dir=workspace["tmp"] / "data",
        log_dir=workspace["tmp"] / "logs",
        approval_ttl_seconds=10,
        login_max_attempts=3,
        history_enabled=True,
        history_max_turns=3,
        tool_router_enabled=False,  # seçici kendi testlerinde sahte embedding ile denenir
        stt_enabled=False,  # ses tanıma kendi testlerinde sahte motorla denenir
    )
