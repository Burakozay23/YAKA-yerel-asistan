"""Yeni araçların mantık testleri.

Windows'a özgü çağrılar (tuş basma, ses, os.startfile, pencere listesi) sahte fonksiyonlarla
değiştirilir; burada kararların doğru verildiği test edilir. Gerçek Windows davranışı kullanıcının
bilgisayarında denenir (README → Proje durumu).
"""

from __future__ import annotations

import asyncio
import platform
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.config_loader import load_app_config
from app.security.path_guard import PathGuard
from app.security.policy import Action, decide
from app.tools import kisayollar, pencere, steam, winapi
from app.tools.base import Risk, ToolContext, ToolError
from app.tools.builtin import medya, oyun, uygulama as uyg, web
from app.tools.eslestir import eslestir, puanla, sadelestir, tek_sec
from app.container import build_registry


def _ctx(settings, is_windows=True) -> ToolContext:
    cfg = load_app_config(settings.config_dir)
    return ToolContext(apps=cfg.applications.applications,
                       guard=PathGuard(cfg.permissions.allowed_roots, cfg.permissions.limits),
                       limits=cfg.permissions.limits, is_windows=is_windows)


# ------------------------------------------------------------------ eşleştirme
def test_sadelestir_handles_turkish_and_suffixes():
    assert sadelestir("Steam'i") == "steam"
    assert sadelestir("COUNTER-STRİKE 2") == "counter strike 2"
    assert sadelestir("Hesap Makinesi'ni") == "hesap makinesi"


def test_match_scores_and_ambiguity():
    assert puanla("chrome", "Google Chrome") > 0
    assert puanla("cs", "Counter-Strike 2") == 0  # çok kısa, yanlış eşleşme yapmasın
    oyunlar = {"Counter-Strike 2": ["Counter-Strike 2"], "Euro Truck Simulator 2": ["Euro Truck Simulator 2"]}
    assert tek_sec(eslestir("counter strike", oyunlar))[0] == "Counter-Strike 2"
    assert tek_sec(eslestir("euro truck", oyunlar))[0] == "Euro Truck Simulator 2"
    ikiz = {"A Oyunu 1": ["A Oyunu 1"], "A Oyunu 2": ["A Oyunu 2"]}
    secilen, esitler = tek_sec(eslestir("a oyunu", ikiz))
    assert secilen is None and set(esitler) == {"A Oyunu 1", "A Oyunu 2"}


# ------------------------------------------------------------------ Başlat menüsü
def test_start_menu_scan_skips_uninstallers(tmp_path):
    (tmp_path / "Valve").mkdir()
    (tmp_path / "Valve" / "Steam.lnk").write_bytes(b"x")
    (tmp_path / "Discord.url").write_text("[InternetShortcut]")
    (tmp_path / "Uninstall Discord.lnk").write_bytes(b"x")
    (tmp_path / "notlar.txt").write_text("x")
    bulunan = kisayollar.tara([tmp_path])
    assert set(bulunan) == {"Steam", "Discord"}


def test_open_listed_app_is_low_risk_but_start_menu_app_needs_approval(settings, monkeypatch, tmp_path):
    lnk = tmp_path / "Steam.lnk"
    lnk.write_bytes(b"x")
    monkeypatch.setattr(kisayollar, "tara", lambda klasorler=None: {"Steam": lnk})
    reg = build_registry(settings, load_app_config(settings.config_dir))
    spec = reg.get("uygulama_ac")
    listed = spec.validate({"uygulama": "Uyuyan Test"})
    other = spec.validate({"uygulama": "steam'i"})
    spec.precheck(listed)
    spec.precheck(other)
    assert decide(spec, listed).action is Action.ALLOW
    karar = decide(spec, other)
    assert karar.action is Action.APPROVE and karar.risk is Risk.YUKSEK
    assert "Başlat menüsünden" in spec.describe(other)
    with pytest.raises(ToolError, match="bulunamadı"):
        spec.precheck(spec.validate({"uygulama": "photoshop"}))


def test_open_start_menu_app_uses_shortcut(settings, monkeypatch, tmp_path):
    lnk = tmp_path / "Steam.lnk"
    lnk.write_bytes(b"x")
    acilan = []
    monkeypatch.setattr(kisayollar, "tara", lambda klasorler=None: {"Steam": lnk})
    monkeypatch.setattr(uyg.os, "startfile", lambda p: acilan.append(p), raising=False)
    sonuc = uyg.uygulama_ac(_ctx(settings), "steam")
    assert acilan == [str(lnk)] and sonuc["uygulama"] == "Steam"


# ------------------------------------------------------------------ pencere başlığıyla kapatma
@pytest.mark.skipif(platform.system() == "Windows", reason="'sleep' komutu kullanılıyor")
def test_close_any_window_by_title(settings, monkeypatch):
    proc = subprocess.Popen(["sleep", "30"])
    time.sleep(0.2)
    acik = {"durum": True}
    monkeypatch.setattr(pencere, "pencereleri_listele",
                        lambda: [pencere.Pencere(77, "Counter-Strike 2", proc.pid)] if acik["durum"] else [])
    monkeypatch.setattr(pencere, "gorunur_pencereler", lambda pids: [77] if acik["durum"] and pids else [])

    def kapat(pencereler):
        acik["durum"] = False
        return len(pencereler)

    monkeypatch.setattr(pencere, "kapat", kapat)
    try:
        ctx = _ctx(settings)
        assert uyg.uygulama_durumu(ctx, "counter strike")["calisiyor"] is True
        assert uyg.uygulama_kapat(ctx, "counter strike")["kapandi"] is True
    finally:
        proc.kill()
        proc.wait()


def test_closing_unknown_app_lists_open_windows(settings, monkeypatch):
    monkeypatch.setattr(pencere, "pencereleri_listele", lambda: [pencere.Pencere(1, "Belge - Word", 999999)])
    with pytest.raises(ToolError, match="Açık pencereler: Belge - Word"):
        uyg._kapat_onkontrol(_ctx(settings), {"uygulama": "photoshop"})


def test_system_processes_are_protected(monkeypatch):
    monkeypatch.setattr(uyg, "_proc_name", lambda pid: "explorer.exe")
    assert uyg._korunuyor({123})


# ------------------------------------------------------------------ Steam
def _sahte_steam(kok: Path) -> Path:
    (kok / "steamapps").mkdir(parents=True)
    ikinci = kok / "Kutuphane2"
    (ikinci / "steamapps").mkdir(parents=True)
    (kok / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n "0" { "path" "%s" }\n "1" { "path" "%s" }\n}\n'
        % (str(kok).replace("\\", "\\\\"), str(ikinci).replace("\\", "\\\\")),
        encoding="utf-8",
    )
    (kok / "steamapps" / "appmanifest_730.acf").write_text('"AppState"\n{\n "appid" "730"\n "name" "Counter-Strike 2"\n}\n')
    (ikinci / "steamapps" / "appmanifest_227300.acf").write_text('"AppState" { "appid" "227300" "name" "Euro Truck Simulator 2" }')
    (kok / "steamapps" / "appmanifest_228980.acf").write_text('"AppState" { "appid" "228980" "name" "Steamworks Common Redistributables" }')
    return kok


def test_steam_games_are_read_from_all_libraries(tmp_path):
    oyunlar = steam.oyunlar(_sahte_steam(tmp_path / "Steam"))
    assert oyunlar == {"Counter-Strike 2": "730", "Euro Truck Simulator 2": "227300"}


def test_start_game_uses_steam_uri(settings, monkeypatch, tmp_path):
    oyunlar = steam.oyunlar(_sahte_steam(tmp_path / "Steam"))
    monkeypatch.setattr(steam, "oyunlar", lambda: oyunlar)
    acilan = []
    monkeypatch.setattr(oyun.os, "startfile", lambda p: acilan.append(p), raising=False)
    sonuc = oyun.oyun_baslat(_ctx(settings), "euro truck")
    assert acilan == ["steam://rungameid/227300"] and sonuc["oyun"] == "Euro Truck Simulator 2"
    with pytest.raises(ToolError, match="Yüklü oyunlardan bazıları"):
        oyun._baslat_onkontrol(_ctx(settings), {"oyun": "minecraft"})


# ------------------------------------------------------------------ medya / ses
def test_media_and_volume_tools(settings, monkeypatch):
    basilan, ses = [], {"seviye": 40, "sessiz": False}
    monkeypatch.setattr(winapi, "tus_bas", lambda vk, kez=1: basilan.append(vk))
    monkeypatch.setattr(winapi, "ses_oku", lambda: (ses["seviye"], ses["sessiz"]))
    monkeypatch.setattr(winapi, "ses_ayarla", lambda s: ses.update(seviye=s, sessiz=False))
    ctx = _ctx(settings)
    medya.medya_kontrol(ctx, "sonraki")
    assert basilan == [winapi.VK_MEDIA_NEXT_TRACK]
    assert medya.ses_seviyesi_ayarla(ctx, degisim=-15)["yeni"] == 25
    assert medya.ses_seviyesi_ayarla(ctx, seviye=70)["yeni"] == 70
    assert medya.ses_seviyesi_ayarla(ctx, degisim=50)["yeni"] == 100  # 100'ü aşmaz
    with pytest.raises(ToolError, match="yalnızca biri"):
        medya.ses_seviyesi_ayarla(ctx, seviye=10, degisim=5)


@pytest.mark.skipif(platform.system() == "Windows", reason="Windows dışı davranış")
def test_windows_only_tools_say_so_elsewhere(settings):
    ctx = _ctx(settings, is_windows=False)
    with pytest.raises(ToolError, match="yalnızca Windows"):
        medya.medya_kontrol(ctx, "oynat_duraklat")
    with pytest.raises(ToolError, match="yalnızca Windows"):
        winapi.ekrani_kilitle()
    with pytest.raises(ToolError, match="yalnızca Windows"):
        winapi.panoya_yaz("x")


# ------------------------------------------------------------------ web
@pytest.mark.parametrize("girdi,beklenen", [
    ("youtube.com", "https://youtube.com"),
    ("http://ornek.com/a?b=1", "http://ornek.com/a?b=1"),
])
def test_url_normalization(girdi, beklenen):
    assert web.adresi_duzelt(girdi) == beklenen


@pytest.mark.parametrize("kotu", ["javascript:alert(1)", "file:///C:/Windows", "ftp://a.com", "youtube", "a b.com", ""])
def test_bad_urls_are_rejected(kotu):
    with pytest.raises(ToolError):
        web.adresi_duzelt(kotu)


def test_web_search_opens_encoded_url(settings, monkeypatch):
    acilan = []
    monkeypatch.setattr(web.webbrowser, "open", lambda url, new=0: acilan.append(url) or True)
    web.webde_ara(_ctx(settings), "lo-fi müzik", "youtube")
    assert acilan == ["https://www.youtube.com/results?search_query=lo-fi+m%C3%BCzik"]


# ------------------------------------------------------------------ adlı klasörler ve öneriler
def test_named_roots_and_not_found_suggestions(workspace):
    from app.config_loader import AllowedRoot, PermissionLimits

    guard = PathGuard(
        [AllowedRoot(path=str(workspace["rw"]), mode="read_write", default=True),
         AllowedRoot(path=str(workspace["ro"]), mode="read_only", ad="Arsiv")],
        PermissionLimits(),
    )
    assert guard.resolve("Arsiv/okunur.txt") == (workspace["ro"] / "okunur.txt").resolve()
    assert guard.resolve("arşiv") == workspace["ro"].resolve()  # Türkçe yazım da eşleşir
    assert guard.resolve("AjanTest/notlar.txt") == (workspace["rw"] / "notlar.txt").resolve()
    with pytest.raises(ToolError, match="rapor.txt"):
        guard.resolve("rapor.txt", must_exist=True)  # alt klasördeki rapor.txt önerilir


# ------------------------------------------------------------------ hatırlatıcı bildirimi
def test_due_reminders_are_notified_once(monkeypatch, tmp_path):
    from mcp_servers.yerel_notlar import server

    monkeypatch.setattr(server, "REMINDERS_FILE", tmp_path / "hatirlaticilar.json")
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "NOTES_DIR", tmp_path)
    simdi = datetime(2026, 12, 1, 14, 0)
    server._save(server.REMINDERS_FILE, [
        {"no": 1, "mesaj": "dişçi", "zaman": "2026-12-01 13:59"},
        {"no": 2, "mesaj": "gelecek", "zaman": "2026-12-01 18:00"},
        {"no": 3, "mesaj": "çok eski", "zaman": "2026-11-20 10:00"},
    ])
    gosterilen = []
    assert server.bir_tur_kontrol(lambda b, m: gosterilen.append(m), simdi) == 1
    assert gosterilen == ["dişçi"]
    assert server.bir_tur_kontrol(lambda b, m: gosterilen.append(m), simdi + timedelta(minutes=1)) == 0
    assert server._load(server.REMINDERS_FILE)[0]["bildirildi"] is True
