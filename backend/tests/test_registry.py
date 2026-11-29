"""Docstring → şema dönüşümü ve registry davranışı."""

from __future__ import annotations

import json

import pytest

from app.config_loader import load_app_config
from app.container import build_registry
from app.tools.base import ParamError, Risk


@pytest.fixture
def registry(settings):
    return build_registry(settings, load_app_config(settings.config_dir))


def test_all_builtin_tools_have_ascii_names_and_descriptions(registry):
    names = [s.name for s in registry.all()] + [s.name for s in registry.disabled()]
    assert len(names) == 30
    for spec in registry.all():
        assert spec.name.isascii() and spec.name == spec.name.lower()
        assert spec.short_description and "\n" not in spec.short_description
        assert spec.schema["type"] == "object"


def test_disabled_tools_are_hidden_from_model(registry):
    exposed = {t["function"]["name"] for t in registry.ollama_tools()}
    assert "kapatma_zamanla" not in exposed
    assert "kapatmayi_iptal_et" not in exposed
    assert registry.get("kapatma_zamanla") is None


def test_known_app_names_are_listed_in_param_description(registry):
    prop = registry.get("uygulama_ac").schema["properties"]["uygulama"]
    assert prop["type"] == "string" and "enum" not in prop  # serbest metin; eşleştirmeyi kod yapar
    assert "Known apps: Olmayan Uygulama, Uyuyan Test." in prop["description"]
    assert registry.get("uygulama_ac").schema["required"] == ["uygulama"]


def test_literal_params_become_enum(registry):
    prop = registry.get("medya_kontrol").schema["properties"]["eylem"]
    assert prop["enum"] == ["oynat_duraklat", "sonraki", "onceki", "durdur"]


def test_file_tools_are_off_by_default_and_enabled_by_config(settings, workspace):
    (workspace["config"] / "tools.yaml").write_text("tools: {}\n", encoding="utf-8")
    reg = build_registry(settings, load_app_config(settings.config_dir))
    disabled = {s.name for s in reg.disabled()}
    assert {"dosya_oku", "dosya_sil", "dosya_olustur", "klasor_listele", "dosya_ara", "dosya_bilgisi"} <= disabled
    assert reg.get("medya_kontrol") is not None and reg.get("kapatma_zamanla") is not None


def test_schema_contains_docstring_parts(registry):
    tool = registry.get("uygulama_durumu").to_ollama("full")["function"]
    assert tool["description"].startswith("Check whether ONE specific application")
    assert "Do NOT use to list all open apps" in tool["description"]
    assert "description" in tool["parameters"]["properties"]["uygulama"]
    # pydantic'in gereksiz alanları temizlenmiş olmalı
    assert "title" not in tool["parameters"]
    assert "title" not in tool["parameters"]["properties"]["uygulama"]


def test_optional_and_bounded_params(registry):
    props = registry.get("calisan_surecleri_listele").schema["properties"]
    assert props["limit"]["minimum"] == 1 and props["limit"]["maximum"] == 30
    assert props["limit"]["default"] == 10
    ses = registry.get("ses_seviyesi_ayarla").schema["properties"]
    assert ses["seviye"]["type"] == "integer" and ses["seviye"]["maximum"] == 100 and "anyOf" not in ses["seviye"]
    klasor = registry.get("klasor_listele").schema["properties"]["klasor"]
    assert klasor["type"] == "string" and "anyOf" not in klasor


def test_short_mode_strips_descriptions(registry):
    tool = registry.get("dosya_olustur").to_ollama("short")["function"]
    assert tool["description"] == "Create a new text file with the given content."
    assert all("description" not in p for p in tool["parameters"]["properties"].values())


def test_validation_rejects_bad_params(registry):
    spec = registry.get("medya_kontrol")
    with pytest.raises(ParamError) as err:
        spec.validate({"eylem": "patlat"})
    assert "eylem" in str(err.value)
    with pytest.raises(ParamError):
        registry.get("uygulama_ac").validate({})
    with pytest.raises(ParamError) as err:
        registry.get("calisan_surecleri_listele").validate({"limit": 5, "fazla": 1})
    assert "'fazla' diye bir parametre yok" in err.value.details
    # sayı metin olarak gelirse dönüştürülür
    assert registry.get("calisan_surecleri_listele").validate({"limit": "7"}) == {"siralama": "bellek", "limit": 7}


def test_risk_override_from_config(settings, workspace):
    (workspace["config"] / "tools.yaml").write_text(
        "tools:\n  dosya_olustur: {risk: YUKSEK, enabled: true}\n  uygulama_ac: {require_approval: true}\n",
        encoding="utf-8",
    )
    registry = build_registry(settings, load_app_config(settings.config_dir))
    assert registry.get("dosya_olustur").risk is Risk.YUKSEK
    assert registry.get("uygulama_ac").require_approval is True
    # kapatma araçları config'te kapatılmadığı için aktif; dosya_oku açılmadığı için kapalı
    assert registry.get("kapatma_zamanla") is not None
    assert registry.get("dosya_oku") is None


def test_every_tool_has_turkish_label_and_examples_not_sent_to_model(registry):
    for spec in registry.all() + registry.disabled():
        assert spec.label and spec.label != spec.short_description
        assert spec.examples, f"{spec.name} için araç seçici örnekleri yok"
        model_text = json.dumps(spec.to_ollama(), ensure_ascii=False)
        assert spec.label not in model_text  # etiket modele gitmez
        assert "ornekler" not in model_text and "examples" not in model_text  # örnekler ayrı alan olarak gitmez


def test_config_sections_with_only_comments_are_accepted(settings, workspace):
    (workspace["config"] / "tools.yaml").write_text("tools:\n  # dosya_oku: { enabled: true }\n", encoding="utf-8")
    reg = build_registry(settings, load_app_config(settings.config_dir))
    assert reg.get("dosya_oku") is None and reg.get("medya_kontrol") is not None


def test_config_paths_expand_home_and_env_vars(monkeypatch):
    from pathlib import Path

    from app.config_loader import AllowedRoot, ApplicationEntry, yolu_genislet

    monkeypatch.setenv("AJAN_TEST_KLASOR", "/opt/ornek")
    home = str(Path.home())
    assert yolu_genislet("{home}/AjanNotlari") == home + "/AjanNotlari"
    assert yolu_genislet("~/AjanTest") == home + "/AjanTest"
    assert yolu_genislet("%AJAN_TEST_KLASOR%/app.exe") == "/opt/ornek/app.exe"
    assert yolu_genislet("%TANIMSIZ_DEGISKEN_XYZ%/a") == "%TANIMSIZ_DEGISKEN_XYZ%/a"
    assert AllowedRoot(path="{home}/X").path == home + "/X"
    assert ApplicationEntry(display_name="S", launch="uri:spotify:").launch == "uri:spotify:"
    assert ApplicationEntry(display_name="D", launch="%AJAN_TEST_KLASOR%/d.exe").launch == "/opt/ornek/d.exe"
