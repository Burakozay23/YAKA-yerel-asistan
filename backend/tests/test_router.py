"""Araç seçici testleri (sahte embedding ile; gerçek model kullanıcının bilgisayarında ölçülür)."""

from __future__ import annotations

import asyncio
import re

from fastapi.testclient import TestClient

from app.agent.router import ToolRouter, arac_metni
from app.config_loader import load_app_config
from app.container import build_registry
from app.main import create_app
from tests.conftest import FakeLLM, answer, tool_call
from tests.test_api import PASSWORD, login, wait_task


def _kelimeler(metin: str) -> set[str]:
    metin = metin.split("Query: ")[-1].lower()
    return {w[:5] for w in re.findall(r"[a-zçğıöşü0-9]+", metin) if len(w) >= 3}


def sahte_embed_olustur():
    """Kelime köklerine (ilk 5 harf) dayalı basit vektörler: ortak kelime → yüksek benzerlik."""
    sozluk: dict[str, int] = {}

    async def embed(metinler):
        vektorler = []
        for m in metinler:
            v = [0.0] * 4096
            for w in _kelimeler(m):
                v[sozluk.setdefault(w, len(sozluk)) % 4096] += 1.0
            vektorler.append(v)
        return vektorler

    return embed


def _router(k=6, embed=None):
    return ToolRouter(enabled=True, top_k=k, model="sahte", ollama_url="http://127.0.0.1:1",
                      embed_fn=embed or sahte_embed_olustur())


def test_tool_text_contains_turkish_label_and_examples(settings):
    reg = build_registry(settings, load_app_config(settings.config_dir))
    metin = arac_metni(reg.get("medya_kontrol"))
    assert "Müziği" in metin and "şarkıyı geç" in metin


def test_router_selects_relevant_tools_and_keeps_previous_turn(settings):
    reg = build_registry(settings, load_app_config(settings.config_dir))

    async def senaryo():
        router = _router(k=6)
        await router.hazirla(reg.all())
        assert router.hazir
        secim = await router.sec("şarkıyı geç")
        assert secim.araclar is not None and len(secim.araclar) == 6
        assert "medya_kontrol" in secim.araclar
        ekli = await router.sec("kapat onu", ek=["uygulama_durumu"])
        assert "uygulama_durumu" in ekli.araclar
        return router.durum()

    durum = asyncio.run(senaryo())
    assert durum["hazir"] is True and durum["k"] == 6


def test_router_falls_back_to_all_tools_when_embedding_fails(settings):
    reg = build_registry(settings, load_app_config(settings.config_dir))

    async def bozuk(metinler):
        raise RuntimeError("'qwen3-embedding:0.6b' modeli indirilmemiş")

    async def senaryo():
        router = _router(embed=bozuk)
        await router.hazirla(reg.all())
        return router, await router.sec("müziği durdur")

    router, secim = asyncio.run(senaryo())
    assert router.hazir is False and "indirilmemiş" in router.hata
    assert secim.araclar is None  # None = tüm araçlar gönderilir


def test_agent_sends_only_selected_tools_to_model(settings):
    llm = FakeLLM()
    app = create_app(settings, llm=llm, enable_mcp=False, tool_router=_router(k=5))
    with TestClient(app) as c:
        c.app.state.container.auth.set_password(PASSWORD)
        headers = login(c)
        toplam = len(c.app.state.container.registry)
        llm.queue(tool_call("kaynak_kullanimi"), answer("RAM yarı dolu."))
        t1 = c.post("/api/chat", headers=headers, json={"message": "RAM ne kadar dolu?"}).json()
        wait_task(c, headers, t1["task_id"])
        gonderilen = [t["function"]["name"] for t in llm.calls[0]["tools"]]
        assert len(gonderilen) == 5 < toplam and "kaynak_kullanimi" in gonderilen

        # sonraki mesajda önceki turun aracı da eklenir ("peki şimdi?" gibi devam cümleleri)
        llm.queue(answer("Tamam."))
        t2 = c.post("/api/chat", headers=headers, json={"message": "peki şimdi?"}).json()
        wait_task(c, headers, t2["task_id"])
        assert "kaynak_kullanimi" in [t["function"]["name"] for t in llm.calls[-1]["tools"]]

        durum = c.get("/api/status", headers=headers).json()["arac_secici"]
        assert durum["hazir"] is True and durum["k"] == 5
