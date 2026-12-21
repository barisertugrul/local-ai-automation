import sys

import httpx
import pytest

from patcher import memory
from patcher.model import make_client
from patcher.settings import Settings

SETTINGS = Settings(model="qwen3.5:0.8b")
GB = 1024 ** 3


def test_meminfo_available_is_read():
    text = (
        "MemTotal:       16000000 kB\n"
        "MemFree:         1000000 kB\n"
        "MemAvailable:    3145728 kB\n"
    )
    assert memory._from_meminfo(text) == 3.0


@pytest.mark.skipif(
    sys.platform not in ("win32", "linux"),
    reason="Yalnızca Windows ve Linux'ta okunur",
)
def test_available_memory_is_positive():
    assert memory.available_gb() > 0


def test_model_memory_from_ollama_ps():
    def handler(request):
        assert request.url.path == "/api/ps"
        return httpx.Response(200, json={"models": [
            {"name": "baska:1b", "size": 1 * GB},
            {"name": "qwen3.5:0.8b", "size": int(1.5 * GB)},
        ]})

    client = make_client(SETTINGS, httpx.MockTransport(handler))
    assert memory.model_memory_gb(client, SETTINGS.model) == 1.5


def test_model_memory_is_none_when_ollama_is_down():
    def handler(request):
        raise httpx.ConnectError("kapalı", request=request)

    client = make_client(SETTINGS, httpx.MockTransport(handler))
    assert memory.model_memory_gb(client, SETTINGS.model) is None
