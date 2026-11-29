"""Sunucuyu başlatır: ``python -m app``

``--reload`` kullanılmaz: Windows'ta yeniden yükleme modu, MCP sunucularını
başlatan alt süreç desteğini bozabiliyor.
"""

from __future__ import annotations

import ipaddress
import sys

import psutil
import uvicorn

from app.main import create_app
from app.settings import get_settings


def _lan_addresses() -> list[str]:
    """Bilgisayarın yerel ağdaki (özel) IPv4 adresleri."""
    found = []
    for _iface, addrs in psutil.net_if_addrs().items():
        for addr in addrs:
            if getattr(addr, "family", None) and addr.family.name == "AF_INET":
                try:
                    ip = ipaddress.ip_address(addr.address)
                except ValueError:
                    continue
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    found.append(addr.address)
    return sorted(set(found))


def main() -> None:
    try:
        settings = get_settings()
    except Exception as exc:  # .env hatalıysa anlaşılır mesaj
        print(f"Ayarlar okunamadı (.env): {exc}", file=sys.stderr)
        raise SystemExit(1) from None

    print("\n=== Yerel Yapay Zekâ Ajanı ===")
    print(f"Model : {settings.ollama_model}  (Ollama: {settings.ollama_url})")
    addresses = _lan_addresses()
    if addresses:
        print("Telefonda girilecek sunucu adresi:")
        for ip in addresses:
            print(f"   http://{ip}:{settings.port}")
    else:
        print("Yerel ağ adresi bulunamadı. Wi-Fi / hotspot bağlantısını kontrol edin.")
    print("Durdurmak için Ctrl + C\n")

    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)


if __name__ == "__main__":
    main()
