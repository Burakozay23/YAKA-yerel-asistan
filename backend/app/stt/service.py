"""Sesli komutları yerelde faster-whisper ile yazıya çevirir.

Model yalnızca diskten yüklenir (``scripts.stt_hazirla`` ile indirilir); ses diske ve loga yazılmaz."""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger(__name__)

ORNEKLEME_HIZI = 16_000  # Whisper 16 kHz mono ses bekler
EN_FAZLA_BAYT = 5 * 1024 * 1024  # 5 MB: 30 sn'lik bir m4a kaydı ~0,5 MB tutar

# Whisper'ın sessiz kayıtlarda uydurabildiği altyazı imzaları.
_HAYALET_IFADELER = {
    "altyazı m.k.",
    "altyazı m.k",
    "abone olmayı unutmayın.",
    "izlediğiniz için teşekkürler.",
    "izlediğiniz için teşekkür ederim.",
}


class SesHatasi(Exception):
    """Kullanıcıya gösterilecek, Türkçe açıklamalı hata."""


@dataclass
class SesSonucu:
    metin: str
    ses_sn: float  # kaydın uzunluğu
    sure_sn: float  # çevirmenin sürdüğü zaman


MotorFabrikasi = Callable[[], Any]


class SesTanima:
    def __init__(
        self,
        *,
        enabled: bool,
        model: str,
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: int = 0,
        beam_size: int = 1,
        language: str = "tr",
        max_seconds: float = 30.0,
        ipuclari: list[str] | None = None,
        motor_fabrikasi: MotorFabrikasi | None = None,
    ) -> None:
        self.acik = enabled
        self.model = model
        self.device = device
        self.compute_type = compute_type
        self.cpu_threads = cpu_threads
        self.beam_size = beam_size
        self.language = language
        self.max_seconds = max_seconds
        self.ipuclari = _ipucu_metni(ipuclari or [])
        self._fabrika = motor_fabrikasi
        self._motor: Any = None
        self.yukleniyor = False
        self.hata: str | None = None if enabled else "kapalı (.env: STT_ENABLED=false)"
        self._kilit = asyncio.Lock()

    @property
    def hazir(self) -> bool:
        return self._motor is not None

    def durum(self) -> dict[str, Any]:
        return {"acik": self.acik, "hazir": self.hazir, "yukleniyor": self.yukleniyor,
                "model": self.model, "cihaz": self.device, "max_sn": int(self.max_seconds), "not": self.hata}

    def _motor_olustur(self) -> Any:
        if self._fabrika is not None:
            return self._fabrika()
        from faster_whisper import WhisperModel  # ağır içe aktarma: sadece gerektiğinde

        return WhisperModel(
            self.model,
            device=self.device,
            compute_type=self.compute_type,
            cpu_threads=self.cpu_threads,
            local_files_only=True,  # sunucu kendiliğinden internetten indirmez
        )

    def yukle(self) -> None:
        """Modeli diskten yükler (bloklar). Hata olursa ``hata`` alanına yazar, istisna atmaz."""
        if not self.acik or self.hazir:
            return
        self.yukleniyor = True
        basla = time.perf_counter()
        try:
            self._motor = self._motor_olustur()
            self.hata = None
            log.info("Ses tanıma hazır: %s (%s, %s) %.1f sn'de yüklendi",
                     self.model, self.device, self.compute_type, time.perf_counter() - basla)
        except ImportError:
            self.hata = "faster-whisper kurulu değil (pip install -r requirements.txt)"
        except Exception as exc:
            metin = str(exc)
            if "local_files_only" in metin or "snapshot" in metin.lower() or "not found" in metin.lower():
                self.hata = f"'{self.model}' ses modeli indirilmemiş (python -m scripts.stt_hazirla)"
            else:
                self.hata = f"ses modeli yüklenemedi: {exc.__class__.__name__}"
            log.warning("Ses tanıma hazırlanamadı: %s", metin)
        finally:
            self.yukleniyor = False

    def arka_planda_yukle(self) -> None:
        """Sunucunun açılışını bekletmemek için modeli ayrı bir iş parçacığında yükler."""
        if not self.acik or self.hazir or self.yukleniyor:
            return
        self.yukleniyor = True
        threading.Thread(target=self.yukle, name="stt-yukle", daemon=True).start()

    async def cevir(self, veri: bytes) -> SesSonucu:
        if not self.acik:
            raise SesHatasi("Sesli komut kapalı.")
        if not self.hazir:
            if self.yukleniyor:
                raise SesHatasi("Ses modeli yükleniyor, birkaç saniye sonra tekrar dene.")
            raise SesHatasi(f"Sesli komut hazır değil: {self.hata or 'bilinmeyen neden'}")
        if not veri:
            raise SesHatasi("Ses kaydı boş.")
        if len(veri) > EN_FAZLA_BAYT:
            raise SesHatasi("Ses kaydı çok büyük.")
        async with self._kilit:  # aynı anda tek çeviri
            return await asyncio.to_thread(self._cevir, veri)

    def _sesi_coz(self, veri: bytes):
        from faster_whisper.audio import decode_audio

        try:
            return decode_audio(io.BytesIO(veri), sampling_rate=ORNEKLEME_HIZI)
        except Exception as exc:
            log.info("Ses çözülemedi: %s", exc.__class__.__name__)
            raise SesHatasi("Ses kaydı okunamadı.") from None

    def _cevir(self, veri: bytes) -> SesSonucu:
        basla = time.perf_counter()
        ses = self._sesi_coz(veri)
        ses_sn = len(ses) / ORNEKLEME_HIZI
        if ses_sn < 0.3:
            raise SesHatasi("Kayıt çok kısa.")
        if ses_sn > self.max_seconds + 1:
            raise SesHatasi(f"Kayıt en fazla {int(self.max_seconds)} saniye olabilir.")

        segmentler, _bilgi = self._motor.transcribe(
            ses,
            language=self.language,
            beam_size=self.beam_size,
            vad_filter=True,
            condition_on_previous_text=False,
            without_timestamps=True,
            hotwords=self.ipuclari or None,
        )
        metin = " ".join(s.text.strip() for s in segmentler).strip()
        if metin.lower() in _HAYALET_IFADELER:
            metin = ""
        sure = time.perf_counter() - basla
        log.info("Ses çevrildi: %.1f sn kayıt, %.1f sn sürdü, %d karakter", ses_sn, sure, len(metin))
        if not metin:
            raise SesHatasi("Konuşma anlaşılamadı. Biraz daha yakından ve net konuşup tekrar dene.")
        return SesSonucu(metin=metin, ses_sn=round(ses_sn, 1), sure_sn=round(sure, 2))


def _ipucu_metni(kelimeler: list[str], sinir: int = 200) -> str:
    """Whisper'a "bu kelimeler geçebilir" ipucu (uygulama adları gibi). Sırayı korur, tekrarı atar."""
    gorulen: set[str] = set()
    parcalar: list[str] = []
    uzunluk = 0
    for kelime in kelimeler:
        k = kelime.strip()
        if not k or k.lower() in gorulen:
            continue
        if uzunluk + len(k) + 2 > sinir:
            break
        gorulen.add(k.lower())
        parcalar.append(k)
        uzunluk += len(k) + 2
    return ", ".join(parcalar)
