"""Sistem araçları: sabit sistem bilgisi, anlık kaynak kullanımı, ağ bilgisi."""

from __future__ import annotations

import ipaddress
import os
import platform
import re
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any

import psutil

from app.tools.base import Risk, ToolContext
from app.tools.registry import arac


def _cpu_name(ctx: ToolContext) -> str:
    if ctx.is_windows:
        try:
            import winreg  # type: ignore[import-not-found]

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            )
            value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return str(value).strip()
        except Exception:
            pass
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or "bilinmiyor"


def _gpu_info() -> list[dict[str, str]]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run(  # noqa: S603
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout
    except (subprocess.TimeoutExpired, OSError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        if "," in line:
            name, mem = (part.strip() for part in line.split(",", 1))
            gpus.append({"ad": name, "bellek": mem})
    return gpus


def _system_drive() -> str:
    if platform.system() == "Windows":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


@arac(
    etiket="Bilgisayarın donanım ve sistem özelliklerini gösterir",
    ornekler=("Bilgisayarımın özellikleri neler?", "kaç GB RAM var?", "ekran kartım ne?"),
    risk=Risk.OKUMA,
    kategori="sistem",
)
def sistem_bilgisi(ctx: ToolContext) -> dict[str, Any]:
    """Get the FIXED hardware and OS specs of this computer.

    Use for questions about what the computer has: CPU model, core count,
    total RAM, GPU, disk size, Windows version
    (e.g. "Bilgisayarımın özellikleri neler?", "kaç GB RAM var?").
    Do NOT use for current usage / load percentages -> use `kaynak_kullanimi`.

    Returns:
        OS, CPU model, core counts, total RAM in GB, GPUs and system disk size.
    """
    disk = psutil.disk_usage(_system_drive())
    return {
        "isletim_sistemi": f"{platform.system()} {platform.release()}",
        "surum": platform.version(),
        "mimari": platform.machine(),
        "islemci": _cpu_name(ctx),
        "fiziksel_cekirdek": psutil.cpu_count(logical=False),
        "mantiksal_cekirdek": psutil.cpu_count(logical=True),
        "toplam_ram_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "ekran_kartlari": _gpu_info(),
        "sistem_diski_toplam_gb": round(disk.total / 1024**3, 1),
        "ozet": "Sistem bilgileri alındı",
    }


@arac(
    etiket="Anlık işlemci, RAM, disk ve pil durumunu gösterir",
    ornekler=("Bilgisayar ne durumda?", "RAM ne kadar dolu?", "diskte ne kadar yer var?", "pil kaç?"),
    risk=Risk.OKUMA,
    kategori="sistem",
)
def kaynak_kullanimi(ctx: ToolContext) -> dict[str, Any]:
    """Get the CURRENT CPU, RAM, disk and battery status of this computer.

    Use for questions about how busy/full the computer is right now
    (e.g. "İşlemci kullanımı ne kadar?", "RAM ne kadar dolu?", "diskte ne kadar yer var?", "pil kaç?").
    Do NOT use for fixed specs like CPU model or total RAM -> use `sistem_bilgisi`.
    Do NOT use to find which programs use the most -> use `calisan_surecleri_listele`.

    Returns:
        CPU percent, RAM used/total in GB and percent, free space on each drive, battery if any.
    """
    vm = psutil.virtual_memory()
    diskler = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            continue
        diskler.append({"surucu": part.mountpoint, "bos_gb": round(usage.free / 1024**3, 1),
                        "toplam_gb": round(usage.total / 1024**3, 1), "dolu_yuzde": usage.percent})
    result: dict[str, Any] = {
        "cpu_yuzde": psutil.cpu_percent(interval=0.5),
        "ram_kullanilan_gb": round(vm.used / 1024**3, 1),
        "ram_toplam_gb": round(vm.total / 1024**3, 1),
        "ram_yuzde": vm.percent,
        "diskler": diskler[:8],
    }
    try:
        battery = psutil.sensors_battery()
    except Exception:
        battery = None
    if battery is not None:
        result["pil_yuzde"] = round(battery.percent)
        result["sarjda"] = bool(battery.power_plugged)
    result["ozet"] = f"CPU %{result['cpu_yuzde']}, RAM %{result['ram_yuzde']}"
    return result


def _wifi_adi() -> str | None:
    if platform.system() != "Windows":
        return None
    try:  # pragma: no cover - Windows
        cikti = subprocess.run(  # noqa: S603,S607 - sabit komut
            ["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=5, check=False
        ).stdout.decode("oem", errors="replace")
    except (OSError, subprocess.TimeoutExpired, LookupError):
        return None
    eslesme = re.search(r"^\s*SSID\s*:\s*(.+)$", cikti, re.MULTILINE)  # pragma: no cover
    return eslesme.group(1).strip() if eslesme else None  # pragma: no cover


def _internet_var() -> bool:
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=2):
            return True
    except OSError:
        return False


@arac(
    etiket="Wi-Fi adını, yerel IP adresini ve internet bağlantısını gösterir",
    ornekler=("Bilgisayar hangi Wi-Fi'a bağlı?", "internet var mı?", "bilgisayarın IP adresi ne?"),
    risk=Risk.OKUMA,
    kategori="sistem",
)
def ag_bilgisi(ctx: ToolContext) -> dict[str, Any]:
    """Get the computer's network status: Wi-Fi name, local IP addresses and whether internet works.

    Use for questions like "Bilgisayar hangi Wi-Fi'a bağlı?", "internet var mı?", "IP adresi ne?".
    Do NOT use for CPU/RAM status -> use `kaynak_kullanimi`.

    Returns:
        Wi-Fi name (if any), local IPv4 addresses and internet reachability.
    """
    adresler = []
    for _ad, liste in psutil.net_if_addrs().items():
        for adres in liste:
            if getattr(adres, "family", None) == socket.AF_INET:
                try:
                    ip = ipaddress.ip_address(adres.address)
                except ValueError:
                    continue
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    adresler.append(adres.address)
    internet = _internet_var()
    wifi = _wifi_adi()
    return {
        "wifi": wifi,
        "yerel_ip": sorted(set(adresler)),
        "internet": internet,
        "ozet": f"{'İnternet var' if internet else 'İnternet yok'}" + (f", Wi-Fi: {wifi}" if wifi else ""),
    }
