"""MCP entegrasyonu: gerçek yerel_notlar sunucusuna stdio ile bağlanılır."""

from __future__ import annotations

import asyncio

from app.config_loader import load_app_config
from app.container import build_registry
from app.mcp_client.manager import McpManager, sanitize_tool_name
from app.security.policy import Action, decide
from app.tools.base import ParamError, Risk, ToolError


def test_sanitize_tool_name():
    assert sanitize_tool_name("Not-Oluştur") == "not_olustur"
    assert sanitize_tool_name("get.weather") == "get_weather"


def test_mcp_tools_are_discovered_validated_and_callable(settings, workspace):
    async def scenario():
        config = load_app_config(settings.config_dir)
        registry = build_registry(settings, config)
        manager = McpManager(config.mcp, registry, settings)
        await manager.start()
        try:
            assert manager.status["notlar"].startswith("bağlı")
            names = {s.name for s in registry.all()}
            assert {"notlar__not_olustur", "notlar__notlari_listele", "notlar__gorev_ekle"} <= names

            create = registry.get("notlar__not_olustur")
            assert create.source == "mcp:notlar" and create.risk is Risk.ORTA
            assert registry.get("notlar__notlari_listele").risk is Risk.OKUMA
            assert decide(registry.get("notlar__not_sil"), {"baslik": "x"}).action is Action.APPROVE

            # şema doğrulaması
            try:
                create.validate({"baslik": "x"})
                raise AssertionError("eksik parametre kabul edildi")
            except ParamError:
                pass

            result = await create.run(create.validate({"baslik": "Alışveriş listesi", "icerik": "süt"}))
            assert "oluşturuldu" in result["metin"]
            # not, kullanıcının görebileceği bir .md dosyası olarak durmalı ve yolu söylenmeli
            note_file = workspace["tmp"] / "notlar" / "alisveris-listesi.md"
            assert note_file.exists() and str(note_file) in result["metin"]
            assert "süt" in note_file.read_text(encoding="utf-8")
            listing = await registry.get("notlar__notlari_listele").run({})
            assert "Alışveriş listesi" in listing["metin"]
            try:
                await registry.get("notlar__not_oku").run({"baslik": "olmayan"})
                raise AssertionError("hata bekleniyordu")
            except ToolError as exc:
                assert "bulunamadı" in str(exc)
            # Ollama formatında yerel araçlarla birlikte sunuluyor mu?
            exposed = {t["function"]["name"] for t in registry.ollama_tools()}
            assert "notlar__not_olustur" in exposed and "uygulama_ac" in exposed
        finally:
            await manager.stop()

    asyncio.run(scenario())


def test_broken_mcp_server_does_not_break_system(settings, workspace):
    (workspace["config"] / "mcp_servers.yaml").write_text(
        "servers:\n  bozuk:\n    command: /yok/boyle/komut\n    timeout_seconds: 5\n", encoding="utf-8"
    )

    async def scenario():
        config = load_app_config(settings.config_dir)
        registry = build_registry(settings, config)
        count = len(registry)
        manager = McpManager(config.mcp, registry, settings)
        await manager.start()
        await manager.stop()
        return manager.status, count, len(registry)

    status, before, after = asyncio.run(scenario())
    assert status["bozuk"] == "bağlanamadı" and before == after
