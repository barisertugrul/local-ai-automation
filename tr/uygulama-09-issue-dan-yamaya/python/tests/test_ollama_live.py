"""Gerçek Ollama ile bağlantı denemesi.

Ollama çalışmıyorsa atlanır. Model, settings.toml'dan ya da
PATCHER_MODEL ortam değişkeninden alınır.
"""

from pathlib import Path

import httpx
import pytest

from patcher.model import SchemaError, chat, make_client
from patcher.model import parse_reply
from patcher.prompt import build_messages
from patcher.settings import load_settings

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SETTINGS = load_settings()


def model_ready() -> bool:
    try:
        response = httpx.get(
            f"{SETTINGS.ollama_url}/api/tags", timeout=2
        )
    except httpx.HTTPError:
        return False
    names = [m["name"] for m in response.json()["models"]]
    return SETTINGS.model in names


@pytest.mark.skipif(
    not model_ready(),
    reason=f"Ollama'da {SETTINGS.model} çalışmıyor",
)
def test_real_model_answers_in_schema():
    issue = (SAMPLE_ROOT / "issues" / "issue-01.md").read_text(
        encoding="utf-8"
    )
    messages, _ = build_messages(
        SAMPLE_ROOT / "depo", issue, SETTINGS
    )
    with make_client(SETTINGS) as client:
        reply = chat(client, SETTINGS, messages)
    assert reply.output_tokens
    try:
        proposal = parse_reply(reply.content)
    except SchemaError:
        pytest.fail("Ollama şemaya uymayan yanıt verdi")
    assert proposal.file
