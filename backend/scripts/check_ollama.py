"""Ollama çalışıyor mu, ayarlı model indirilmiş mi? Hızlı kontrol.

Kullanım:
    python -m scripts.check_ollama
"""

from __future__ import annotations

import asyncio
import sys

from app.llm.ollama_client import LLMUnavailableError, OllamaClient
from app.settings import get_settings


async def _main() -> int:
    s = get_settings()
    client = OllamaClient(base_url=s.ollama_url, model=s.ollama_model, num_ctx=s.ollama_num_ctx,
                          temperature=s.ollama_temperature, think=s.think_value(),
                          timeout_seconds=s.ollama_timeout_seconds)
    try:
        version = await client.version()
        models = await client.list_models()
    except LLMUnavailableError:
        print(f"[HATA] Ollama'ya ulaşılamadı ({s.ollama_url}). Ollama uygulaması açık mı?")
        return 1
    finally:
        await client.aclose()

    print(f"[OK] Ollama çalışıyor (sürüm {version}).")
    print("İndirilmiş modeller:", ", ".join(models) or "(yok)")

    def var(ad: str) -> bool:
        return ad in models or f"{ad}:latest" in models

    kod = 0
    if var(s.ollama_model):
        print(f"[OK] Sohbet modeli hazır: {s.ollama_model}")
    else:
        print(f"[UYARI] Sohbet modeli ({s.ollama_model}) indirilmemiş. Çalıştır: ollama pull {s.ollama_model}")
        kod = 2
    if s.tool_router_enabled:
        if var(s.tool_router_model):
            print(f"[OK] Araç seçici modeli hazır: {s.tool_router_model}")
        else:
            print(f"[UYARI] Araç seçici modeli ({s.tool_router_model}) indirilmemiş. "
                  f"Çalıştır: ollama pull {s.tool_router_model} (yoksa tüm araçlar modele gider)")
            kod = kod or 3
    return kod


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
