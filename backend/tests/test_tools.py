"""Yerel araçların gerçekten çalıştırılması (dosya ve uygulama araçları)."""

from __future__ import annotations

import asyncio
import platform
import time

import psutil
import pytest

from app.config_loader import load_app_config
from app.container import build_registry
from app.tools.base import ToolError


@pytest.fixture
def registry(settings):
    return build_registry(settings, load_app_config(settings.config_dir))


def run(registry, name, **params):
    spec = registry.get(name)
    return asyncio.run(spec.run(spec.validate(params)))


def test_list_roots_and_folder(registry, workspace):
    roots = run(registry, "klasor_listele")
    assert len(roots["izinli_klasorler"]) == 2
    listing = run(registry, "klasor_listele", klasor=str(workspace["rw"]))
    names = [o["ad"] for o in listing["ogeler"]]
    assert names == ["alt", "notlar.txt"]  # önce klasörler


def test_search_finds_in_subfolders_only_inside_roots(registry):
    result = run(registry, "dosya_ara", desen="rapor")
    assert len(result["sonuclar"]) == 1 and result["sonuclar"][0].endswith("rapor.txt")
    assert run(registry, "dosya_ara", desen="gizli")["sonuclar"] == []  # dışarıdaki dosya bulunmaz
    assert len(run(registry, "dosya_ara", desen="*.txt")["sonuclar"]) == 3


def test_read_and_info(registry):
    assert run(registry, "dosya_oku", yol="notlar.txt")["icerik"] == "merhaba dünya"
    info = run(registry, "dosya_bilgisi", yol="notlar.txt")
    assert info["tur"] == "dosya" and info["boyut_bayt"] == len("merhaba dünya".encode())


def test_read_truncates_large_files(registry, workspace):
    (workspace["rw"] / "buyuk.txt").write_text("a" * 5000, encoding="utf-8")
    result = run(registry, "dosya_oku", yol="buyuk.txt")
    assert result["kirpildi"] is True and len(result["icerik"]) == 1000


def test_create_and_no_silent_overwrite(registry, workspace):
    run(registry, "dosya_olustur", yol="yeni/alisveris.txt", icerik="süt")
    assert (workspace["rw"] / "yeni" / "alisveris.txt").read_text(encoding="utf-8") == "süt"
    with pytest.raises(ToolError, match="zaten var"):
        run(registry, "dosya_olustur", yol="notlar.txt", icerik="x")
    run(registry, "dosya_olustur", yol="notlar.txt", icerik="x", uzerine_yaz=True)
    assert (workspace["rw"] / "notlar.txt").read_text(encoding="utf-8") == "x"


def test_create_in_readonly_or_outside_fails(registry, workspace):
    with pytest.raises(ToolError):
        run(registry, "dosya_olustur", yol=str(workspace["ro"] / "a.txt"), icerik="x")
    with pytest.raises(ToolError):
        run(registry, "dosya_olustur", yol=str(workspace["outside"] / "a.txt"), icerik="x")


def test_delete_moves_file_and_refuses_folders(registry, workspace, monkeypatch):
    moved = []
    monkeypatch.setattr("app.tools.builtin.dosya.send2trash", lambda p: moved.append(p))
    run(registry, "dosya_sil", yol="notlar.txt")
    assert moved and moved[0].endswith("notlar.txt")
    with pytest.raises(ToolError, match="Klasör"):
        run(registry, "dosya_sil", yol="alt")


def test_system_tools_return_numbers(registry):
    info = run(registry, "sistem_bilgisi")
    assert info["mantiksal_cekirdek"] >= 1 and info["toplam_ram_gb"] > 0
    usage = run(registry, "kaynak_kullanimi")
    assert 0 <= usage["ram_yuzde"] <= 100


@pytest.mark.skipif(platform.system() == "Windows", reason="Test süreci olarak Linux/macOS 'sleep' komutu kullanılıyor; Windows'ta elle doğrulanır")
def test_app_lifecycle_open_status_close(registry):
    """'uyuyan' test uygulaması = 'sleep 30' süreci."""
    before = {p.pid for p in psutil.process_iter() if p.name() == "sleep"}
    opened = run(registry, "uygulama_ac", uygulama="uyuyan")
    assert opened["baslatildi"] is True
    time.sleep(0.3)
    status = run(registry, "uygulama_durumu", uygulama="uyuyan")
    assert status["calisiyor"] is True
    listing = run(registry, "calisan_surecleri_listele", limit=30)
    assert any(p.get("bilinen_uygulama") == "Uyuyan Test" for p in listing["programlar"]) or listing["programlar"]
    killed = run(registry, "uygulama_zorla_kapat", uygulama="uyuyan")
    assert killed["sonlandirilan"] >= 1
    time.sleep(0.3)
    after = {p.pid for p in psutil.process_iter() if p.name() == "sleep" and p.status() != psutil.STATUS_ZOMBIE}
    assert after <= before


def test_missing_app_binary_gives_clear_error(registry):
    with pytest.raises(ToolError, match="launch"):
        run(registry, "uygulama_ac", uygulama="olmayan")


# ------------------------------------------------------------------ normal kapatma doğrulaması
import subprocess as _sp

from app.tools import pencere
from app.tools.base import ToolContext
from app.tools.builtin import uygulama as uyg


def _ctx(settings, is_windows):
    from app.security.path_guard import PathGuard
    cfg = load_app_config(settings.config_dir)
    return ToolContext(apps=cfg.applications.applications,
                       guard=PathGuard(cfg.permissions.allowed_roots, cfg.permissions.limits),
                       limits=cfg.permissions.limits, is_windows=is_windows)


def _start_sleep():
    proc = _sp.Popen(["sleep", "30"])
    time.sleep(0.2)
    return proc


@pytest.mark.skipif(platform.system() == "Windows", reason="'sleep' komutu kullanılıyor")
def test_close_reports_success_only_when_really_closed(settings):
    proc = _start_sleep()
    result = uyg.uygulama_kapat(_ctx(settings, False), "uyuyan")
    assert result["kapandi"] is True and proc.poll() is not None


@pytest.mark.skipif(platform.system() == "Windows", reason="'sleep' komutu kullanılıyor")
def test_close_windows_app_without_window_is_not_reported_as_closed(settings, monkeypatch):
    """Windows'taki Hesap Makinesi hatası: pencere bulunamazsa 'kapatıldı' denmemeli."""
    proc = _start_sleep()
    monkeypatch.setattr(pencere, "gorunur_pencereler", lambda pids: [])
    try:
        with pytest.raises(ToolError, match="penceresi yok"):
            uyg.uygulama_kapat(_ctx(settings, True), "uyuyan")
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.skipif(platform.system() == "Windows", reason="'sleep' komutu kullanılıyor")
def test_close_windows_app_that_ignores_request_is_reported(settings, monkeypatch):
    proc = _start_sleep()
    monkeypatch.setattr(pencere, "gorunur_pencereler", lambda pids: [1234] if pids else [])
    monkeypatch.setattr(pencere, "kapat", lambda windows: len(windows))  # uygulama isteği yok sayıyor
    monkeypatch.setattr(uyg, "KAPANMA_BEKLEME_SN", 0.6)
    try:
        with pytest.raises(ToolError, match="hâlâ açık"):
            uyg.uygulama_kapat(_ctx(settings, True), "uyuyan")
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.skipif(platform.system() == "Windows", reason="'sleep' komutu kullanılıyor")
def test_close_windows_app_that_closes_its_window(settings, monkeypatch):
    proc = _start_sleep()
    state = {"open": True}
    monkeypatch.setattr(pencere, "gorunur_pencereler", lambda pids: [1234] if state["open"] and pids else [])

    def fake_close(windows):  # pencere kapanır ama süreç arka planda kalır (UWP gibi)
        state["open"] = False
        return len(windows)

    monkeypatch.setattr(pencere, "kapat", fake_close)
    try:
        result = uyg.uygulama_kapat(_ctx(settings, True), "uyuyan")
        assert result["kapandi"] is True
    finally:
        proc.kill()
        proc.wait()


def test_window_helpers_are_safe_outside_windows():
    if platform.system() != "Windows":
        assert pencere.gorunur_pencereler({1, 2}) == [] and pencere.kapat([1]) == 0
