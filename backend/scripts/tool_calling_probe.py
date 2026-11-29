"""Tool calling denemesi: model GERÇEKTEN native tool calling yapıyor mu?

"Metin üretiyor" demek "araç çağırıyor" demek değildir. Bu script her model için
birkaç Türkçe komut gönderir ve cevabın Ollama'nın ``tool_calls`` alanında mı
geldiğine, yoksa aracı düz metin olarak mı yazdığına bakar. Araçlar ÇALIŞTIRILMAZ.

Kullanım:
    python -m scripts.tool_calling_probe --models qwen3:8b qwen3.5:9b llama3.1:8b
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime
from pathlib import Path

from app.agent.prompts import build_system_prompt
from app.config_loader import load_app_config
from app.container import build_registry
from app.llm.ollama_client import LLMError, OllamaClient, normalize_tool_calls
from app.settings import BACKEND_DIR, get_settings

PROBES = [
    ("Chrome'u aç", "uygulama_ac"),
    ("Chrome hâlâ açık mı?", "uygulama_durumu"),
    ("Bilgisayarda hangi uygulamalar açık?", "acik_pencereleri_listele"),
    ("Şarkıyı geç", "medya_kontrol"),
    ("Merhaba, nasılsın?", None),
]


async def probe_model(model: str) -> dict:
    s = get_settings()
    registry = build_registry(s, load_app_config(s.config_dir))
    tools = registry.ollama_tools("full")
    client = OllamaClient(base_url=s.ollama_url, model=model, num_ctx=s.ollama_num_ctx,
                          temperature=s.ollama_temperature, think=s.think_value(),
                          timeout_seconds=s.ollama_timeout_seconds)
    rows = []
    try:
        for prompt, expected in PROBES:
            started = time.perf_counter()
            try:
                reply = await client.chat(
                    [{"role": "system", "content": build_system_prompt()}, {"role": "user", "content": prompt}], tools
                )
                error = None
            except LLMError as exc:
                reply, error = {}, str(exc)
            elapsed = round(time.perf_counter() - started, 2)
            calls = normalize_tool_calls(reply)
            content = (reply.get("content") or "").strip()
            text_looks_like_call = (not calls) and any(t["function"]["name"] in content for t in tools)
            rows.append({
                "komut": prompt,
                "beklenen": expected,
                "native_tool_call": bool(calls),
                "secilen": calls[0]["name"] if calls else None,
                "parametreler": calls[0]["arguments"] if calls else None,
                "metin_icinde_arac": text_looks_like_call,
                "sure_sn": elapsed,
                "hata": error,
            })
    finally:
        await client.aclose()
    return {"model": model, "sonuclar": rows}


def print_report(result: dict) -> None:
    print(f"\n=== {result['model']} ===")
    for row in result["sonuclar"]:
        if row["hata"]:
            status = f"HATA: {row['hata']}"
        elif row["native_tool_call"]:
            ok = row["secilen"] == row["beklenen"]
            status = f"native tool_call → {row['secilen']} {json.dumps(row['parametreler'], ensure_ascii=False)} {'✔' if ok else '✘'}"
        elif row["metin_icinde_arac"]:
            status = "✘ aracı METİN olarak yazdı (native tool calling değil)"
        else:
            status = "araç çağırmadı " + ("✔" if row["beklenen"] is None else "✘")
        print(f"  {row['komut']:<45} {row['sure_sn']:>6}s  {status}")


async def _main(models: list[str]) -> None:
    out_dir = BACKEND_DIR / "evaluation" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    all_results = []
    for model in models:
        result = await probe_model(model)
        print_report(result)
        all_results.append(result)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out_dir / f"probe_{stamp}.json"
    path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSonuçlar kaydedildi: {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=[get_settings().ollama_model])
    asyncio.run(_main(parser.parse_args().models))
