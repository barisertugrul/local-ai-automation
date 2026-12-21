"""Ölçüm anındaki bellek durumunu okur.

Kitaptaki süreler, ölçüm anındaki boş bellekle birlikte
verilir. Ek paket gerektirmemek için işletim sisteminden
doğrudan okunur: Windows'ta GlobalMemoryStatusEx, Linux'ta
/proc/meminfo. Başka sistemlerde değer None olur.
"""

import ctypes
import sys
from pathlib import Path

import httpx

GB = 1024 ** 3
MEMINFO = Path("/proc/meminfo")


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def available_gb() -> float | None:
    """Kullanılabilir fiziksel belleği GB olarak verir."""
    if sys.platform == "win32":
        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(_MemoryStatus)
        kernel32 = ctypes.windll.kernel32
        if not kernel32.GlobalMemoryStatusEx(
            ctypes.byref(status)
        ):
            return None
        return round(status.ullAvailPhys / GB, 2)
    if MEMINFO.exists():
        return _from_meminfo(MEMINFO.read_text())
    return None


def _from_meminfo(text: str) -> float | None:
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            kilobytes = int(line.split()[1])
            return round(kilobytes * 1024 / GB, 2)
    return None


def model_memory_gb(
    client: httpx.Client, model: str
) -> float | None:
    """Ollama'ya göre modelin bellekte kapladığı alan.

    Ölçüm, döngüyü durdurmamalı: Ollama yanıt vermezse
    değer None olur.
    """
    try:
        response = client.get("/api/ps", timeout=5)
        models = response.json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return None
    for item in models:
        if model in (item.get("name"), item.get("model")):
            return round(item.get("size", 0) / GB, 2)
    return None
