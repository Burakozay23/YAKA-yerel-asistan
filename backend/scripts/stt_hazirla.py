"""Whisper modelini indirir; isteğe bağlı olarak bir ses dosyasıyla dener.

    python -m scripts.stt_hazirla
    python -m scripts.stt_hazirla --dosya kayit.m4a --karsilastir small medium large-v3-turbo"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

from app.config_loader import load_app_config
from app.container import ses_ipuclari
from app.settings import get_settings
from app.stt import SesHatasi, SesTanima


def indir(model: str, device: str, compute_type: str) -> bool:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("[HATA] faster-whisper kurulu değil. Çalıştır: pip install -r requirements.txt")
        return False
    print(f"'{model}' modeli hazırlanıyor (ilk seferde indirilir, büyük modeller 1-2 GB tutabilir)...")
    basla = time.perf_counter()
    try:
        WhisperModel(model, device=device, compute_type=compute_type)
    except Exception as exc:
        print(f"[HATA] Model indirilemedi/yüklenemedi: {exc}")
        return False
    print(f"[OK] '{model}' hazır ({time.perf_counter() - basla:.1f} sn).")
    return True


async def dene(model: str, dosya: Path, ayar, ipuclari: list[str]) -> None:
    stt = SesTanima(enabled=True, model=model, device=ayar.stt_device, compute_type=ayar.stt_compute_type,
                    cpu_threads=ayar.stt_cpu_threads, beam_size=ayar.stt_beam_size,
                    max_seconds=ayar.stt_max_seconds, ipuclari=ipuclari)
    basla = time.perf_counter()
    stt.yukle()
    if not stt.hazir:
        print(f"[HATA] {model}: {stt.hata}")
        return
    yukleme = time.perf_counter() - basla
    try:
        ilk = await stt.cevir(dosya.read_bytes())
        ikinci = await stt.cevir(dosya.read_bytes())  # ilk çağrı ısınma içerir; ikincisi gerçek kullanıma yakın
    except SesHatasi as exc:
        print(f"[HATA] {model}: {exc}")
        return
    print(f"\n--- {model} ({ayar.stt_device}, {ayar.stt_compute_type}, beam {ayar.stt_beam_size}) ---")
    print(f"Yükleme: {yukleme:.1f} sn | Kayıt: {ilk.ses_sn} sn | Çeviri: {ilk.sure_sn} sn (ilk), "
          f"{ikinci.sure_sn} sn (ikinci)")
    print(f"Metin: {ikinci.metin}")


def main() -> int:
    ayar = get_settings()
    p = argparse.ArgumentParser(description="Sesli komut modelini indir ve dene")
    p.add_argument("--model", default=ayar.stt_model, help=f"Varsayılan: {ayar.stt_model}")
    p.add_argument("--dosya", type=Path, help="Denenecek ses dosyası (.m4a, .wav, .mp3 ...)")
    p.add_argument("--karsilastir", nargs="+", metavar="MODEL", help="Aynı dosyayı birden çok modelle dene")
    args = p.parse_args()

    modeller = args.karsilastir or [args.model]
    for model in modeller:
        if not indir(model, ayar.stt_device, ayar.stt_compute_type):
            return 1

    if args.dosya:
        if not args.dosya.is_file():
            print(f"[HATA] Dosya bulunamadı: {args.dosya}")
            return 1
        ipuclari = ses_ipuclari(load_app_config(ayar.config_dir))
        for model in modeller:
            asyncio.run(dene(model, args.dosya, ayar, ipuclari))
        if len(modeller) > 1:
            print("\nBeğendiğin modeli backend/.env içinde STT_MODEL= satırına yaz ve backend'i yeniden başlat.")
    elif ayar.stt_model not in modeller:
        print(f"\nNot: .env'deki model '{ayar.stt_model}'. Bu modeli kullanmak için STT_MODEL={modeller[0]} yap.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
