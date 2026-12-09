"""Sesli komut (speech-to-text) testleri.

Gerçek Whisper modeli yerine sahte bir motor kullanılır; ses çözme (PyAV) ise gerçektir.
Telefonun gönderdiği biçim olan AAC/.m4a dosyası testte üretilip çözülür.
"""

from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.stt import SesHatasi, SesTanima
from app.stt.service import EN_FAZLA_BAYT, _ipucu_metni
from tests.conftest import FakeLLM

av = pytest.importorskip("av")

PASSWORD = "cok-gizli-sifre"


def m4a(saniye: float, hz: int = 44100) -> bytes:
    """Telefonun kaydına benzer bir AAC (.m4a) dosyası üretir (sinüs sesi)."""
    buf = io.BytesIO()
    out = av.open(buf, mode="w", format="mp4")
    st = out.add_stream("aac", rate=hz)
    st.layout = "mono"
    sinyal = (0.3 * np.sin(2 * np.pi * 440 * np.arange(int(hz * saniye)) / hz)).astype(np.float32)
    for i in range(0, len(sinyal), 1024):
        kare = av.AudioFrame.from_ndarray(sinyal[i:i + 1024].reshape(1, -1), format="fltp", layout="mono")
        kare.rate = hz
        for paket in st.encode(kare):
            out.mux(paket)
    for paket in st.encode(None):
        out.mux(paket)
    out.close()
    return buf.getvalue()


class SahteWhisper:
    def __init__(self, metin: str = " Chrome'u aç") -> None:
        self.metin = metin
        self.cagrilar: list[dict] = []

    def transcribe(self, ses, **kw):
        self.cagrilar.append({"ornek_sayisi": len(ses), **kw})
        parcalar = [SimpleNamespace(text=p) for p in self.metin.split("|")] if self.metin else []
        return iter(parcalar), SimpleNamespace(duration=len(ses) / 16000)


def servis(motor: SahteWhisper | None = None, **kw) -> SesTanima:
    motor = motor or SahteWhisper()
    s = SesTanima(enabled=True, model="sahte", motor_fabrikasi=lambda: motor,
                  ipuclari=["Google Chrome", "chrome", "Spotify"], **kw)
    s.yukle()
    return s


def test_m4a_is_decoded_and_transcribed_in_turkish_with_hints():
    motor = SahteWhisper(" Chrome'u| aç ")
    s = servis(motor)
    sonuc = asyncio.run(s.cevir(m4a(1.5)))
    assert sonuc.metin == "Chrome'u aç"
    assert 1.3 < sonuc.ses_sn < 1.7
    cagri = motor.cagrilar[0]
    assert cagri["language"] == "tr" and cagri["vad_filter"] is True
    assert cagri["hotwords"] == "Google Chrome, chrome, Spotify"
    assert 20000 < cagri["ornek_sayisi"] < 27000  # 16 kHz'e çevrilmiş


def test_silence_hallucination_and_empty_text_are_rejected():
    with pytest.raises(SesHatasi, match="anlaşılamadı"):
        asyncio.run(servis(SahteWhisper(" Altyazı M.K.")).cevir(m4a(1.0)))
    with pytest.raises(SesHatasi, match="anlaşılamadı"):
        asyncio.run(servis(SahteWhisper("")).cevir(m4a(1.0)))


def test_length_limits_and_garbage_input():
    s = servis(max_seconds=3)
    with pytest.raises(SesHatasi, match="en fazla 3 saniye"):
        asyncio.run(s.cevir(m4a(5.0)))
    with pytest.raises(SesHatasi, match="çok kısa"):
        asyncio.run(s.cevir(m4a(0.1)))
    with pytest.raises(SesHatasi, match="okunamadı"):
        asyncio.run(s.cevir(b"bu bir ses dosyasi degil" * 20))
    with pytest.raises(SesHatasi, match="boş"):
        asyncio.run(s.cevir(b""))
    with pytest.raises(SesHatasi, match="büyük"):
        asyncio.run(s.cevir(b"0" * (EN_FAZLA_BAYT + 1)))


def test_missing_model_gives_clear_message_and_never_crashes():
    def indirilmemis():
        raise RuntimeError("Cannot find an appropriate cached snapshot folder ... local_files_only=False")

    s = SesTanima(enabled=True, model="large-v3-turbo", motor_fabrikasi=indirilmemis)
    s.yukle()
    assert not s.hazir and "indirilmemiş" in s.hata and "stt_hazirla" in s.hata
    with pytest.raises(SesHatasi, match="hazır değil"):
        asyncio.run(s.cevir(m4a(1.0)))


def test_disabled_service_does_not_load():
    yuklendi = []
    s = SesTanima(enabled=False, model="x", motor_fabrikasi=lambda: yuklendi.append(1))
    s.yukle()
    s.arka_planda_yukle()
    assert not s.hazir and yuklendi == [] and s.durum()["acik"] is False


def test_hint_text_is_deduplicated_and_bounded():
    assert _ipucu_metni(["Spotify", "spotify", " ", "Chrome"]) == "Spotify, Chrome"
    assert len(_ipucu_metni(["uzun_uygulama_adi"] * 1 + [f"uygulama{i}" for i in range(100)])) <= 200


def _client(settings, stt):
    app = create_app(settings, llm=FakeLLM(), enable_mcp=False, stt=stt)
    c = TestClient(app)
    c.__enter__()
    c.app.state.container.auth.set_password(PASSWORD)
    token = c.post("/api/auth/login", json={"password": PASSWORD}).json()["token"]
    return c, {"Authorization": f"Bearer {token}"}


def test_stt_endpoint_returns_text_and_status_reports_ready(settings):
    c, h = _client(settings, servis(SahteWhisper(" Sesi otuz yap")))
    try:
        r = c.post("/api/stt", files={"dosya": ("kayit.m4a", m4a(1.2), "audio/m4a")}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["metin"] == "Sesi otuz yap"
        ses = c.get("/api/status", headers=h).json()["ses"]
        assert ses["acik"] and ses["hazir"]
    finally:
        c.__exit__(None, None, None)


def test_stt_endpoint_requires_login_and_validates_input(settings):
    c, h = _client(settings, servis())
    try:
        dosya = {"dosya": ("kayit.m4a", m4a(1.0), "audio/m4a")}
        assert c.post("/api/stt", files=dosya).status_code == 401
        r = c.post("/api/stt", files={"dosya": ("x.m4a", b"cop" * 50, "audio/m4a")}, headers=h)
        assert r.status_code == 422 and "okunamadı" in r.json()["detail"]
        r = c.post("/api/stt", files={"dosya": ("x.m4a", b"0" * (EN_FAZLA_BAYT + 10), "audio/m4a")}, headers=h)
        assert r.status_code == 413
        assert c.post("/api/stt", headers=h).status_code == 422  # dosya yok
    finally:
        c.__exit__(None, None, None)


def test_stt_endpoint_when_disabled_or_not_ready(settings):
    c, h = _client(settings, None)  # conftest: STT_ENABLED=false
    try:
        r = c.post("/api/stt", files={"dosya": ("k.m4a", m4a(1.0), "audio/m4a")}, headers=h)
        assert r.status_code == 503 and "kapalı" in r.json()["detail"]
    finally:
        c.__exit__(None, None, None)

    def indirilmemis():
        raise RuntimeError("local_files_only")

    hazir_degil = SesTanima(enabled=True, model="m", motor_fabrikasi=indirilmemis)
    c, h = _client(settings, hazir_degil)
    try:
        import time
        for _ in range(50):  # arka planda yükleme denemesinin bitmesini bekle
            if not hazir_degil.yukleniyor:
                break
            time.sleep(0.02)
        r = c.post("/api/stt", files={"dosya": ("k.m4a", m4a(1.0), "audio/m4a")}, headers=h)
        assert r.status_code == 503 and "stt_hazirla" in r.json()["detail"]
    finally:
        c.__exit__(None, None, None)
