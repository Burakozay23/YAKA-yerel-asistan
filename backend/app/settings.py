"""Uygulama ayarları (``backend/.env`` ve ortam değişkenleri)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Settings(BaseSettings):
    """``.env`` dosyasından okunan ayarlar. Her alanın varsayılanı güvenli taraftadır."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Sunucu ---
    host: str = Field("0.0.0.0", description="API'nin dinleyeceği arayüz")
    port: int = Field(8000, ge=1024, le=65535)

    # --- Yerel LLM (Ollama) ---
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = Field(8192, ge=2048, le=131072)
    ollama_temperature: float = Field(0.1, ge=0.0, le=2.0)
    # "true" / "false" / "" (boş: parametre hiç gönderilmez)
    ollama_think: str = "false"
    ollama_timeout_seconds: float = Field(180.0, gt=0)

    # --- Ajan ---
    max_tool_calls: int = Field(5, ge=1, le=20)
    tool_timeout_seconds: float = Field(30.0, gt=0)
    history_enabled: bool = True
    history_max_turns: int = Field(3, ge=0, le=20)  # kaç soru-cevap turu hatırlanır
    docstring_mode: str = Field("full", pattern="^(full|short)$")

    # --- Araç seçici ---
    tool_router_enabled: bool = True
    tool_router_model: str = "qwen3-embedding:0.6b"
    tool_router_top_k: int = Field(8, ge=2, le=40)

    # --- Sesli komut (faster-whisper) ---
    stt_enabled: bool = True
    stt_model: str = "large-v3-turbo"  # small | medium | large-v3-turbo
    stt_device: str = Field("cpu", pattern="^(cpu|cuda|auto)$")  # cpu: VRAM'i sohbet modeline bırakır
    stt_compute_type: str = "int8"  # cpu için int8; cuda için float16
    stt_cpu_threads: int = Field(0, ge=0, le=64)  # 0 = otomatik
    stt_beam_size: int = Field(1, ge=1, le=10)  # 1 = en hızlı; 5 = biraz daha isabetli, daha yavaş
    stt_max_seconds: float = Field(30.0, ge=3, le=120)

    # --- Güvenlik ---
    token_ttl_hours: int = Field(12, ge=1)  # telefon token'ı saklamaz; bu üst sınırdır
    login_max_attempts: int = Field(5, ge=1)
    login_lock_minutes: int = Field(5, ge=1)
    approval_ttl_seconds: int = Field(120, ge=10)

    # --- Dizinler ---
    config_dir: Path = PROJECT_DIR / "config"
    data_dir: Path = BACKEND_DIR / "data"
    log_dir: Path = BACKEND_DIR / "logs"
    log_level: str = "INFO"

    @field_validator("ollama_url")
    @classmethod
    def _only_local_llm(cls, value: str) -> str:
        """Ollama adresi yerel değilse sunucu başlamaz."""
        host = urlparse(value).hostname or ""
        if host not in _LOCAL_HOSTS:
            raise ValueError(
                "OLLAMA_URL yalnızca yerel olabilir (127.0.0.1 / localhost). "
                "Bu proje bulut LLM kullanmaz."
            )
        return value.rstrip("/")

    @field_validator("ollama_model")
    @classmethod
    def _no_cloud_model(cls, value: str) -> str:
        """Ollama'nın bulutta çalışan ``*:cloud`` / ``*-cloud`` modellerini reddeder."""
        lowered = value.lower()
        if lowered.endswith(":cloud") or lowered.endswith("-cloud"):
            raise ValueError("Bulut modelleri kullanılamaz; yerel bir model seçin.")
        return value

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ajan.db"

    def think_value(self) -> bool | None:
        value = self.ollama_think.strip().lower()
        if value in {"true", "1", "yes", "evet"}:
            return True
        if value in {"false", "0", "no", "hayir", "hayır"}:
            return False
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
