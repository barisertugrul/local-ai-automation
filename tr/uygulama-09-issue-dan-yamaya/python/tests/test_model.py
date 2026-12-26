import json

import httpx
import pytest

from patcher.model import (
    ModelError,
    SchemaError,
    chat,
    make_client,
    parse_reply,
)
from patcher.settings import Settings, load_settings

SETTINGS = Settings(model="deneme:1b", timeout_seconds=5)
MESSAGES = [{"role": "user", "content": "merhaba"}]
GOOD = {
    "file": "library/fines.py",
    "old": "    return diff + 1",
    "new": "    return diff",
    "reason": "Son gün gecikme sayılmamalı.",
}


def ollama_reply(
    content: str, done_reason: str | None = "stop"
) -> dict:
    return {
        "message": {
            "role": "assistant", "content": content,
            "thinking": "Önce fines.py dosyasına bakayım.",
        },
        "done_reason": done_reason,
        "prompt_eval_count": 120,
        "eval_count": 30,
        "total_duration": 2_500_000_000,
        "load_duration": 500_000_000,
    }


def fake_ollama(handler) -> httpx.Client:
    return make_client(SETTINGS, httpx.MockTransport(handler))


def test_valid_reply_becomes_proposal_with_metrics():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json=ollama_reply(json.dumps(GOOD))
        )

    reply = chat(fake_ollama(handler), SETTINGS, MESSAGES)
    proposal = parse_reply(reply.content)

    assert proposal.file == "library/fines.py"
    assert proposal.old == GOOD["old"]
    assert reply.prompt_tokens == 120
    assert reply.output_tokens == 30
    assert reply.total_seconds == 2.5
    assert reply.load_seconds == 0.5
    body = seen["body"]
    assert body["stream"] is False
    assert body["think"] is True
    assert body["format"]["required"] == [
        "file", "old", "new", "reason"
    ]
    assert body["options"] == {
        "temperature": 0.6, "top_p": 0.95, "top_k": 20,
        "seed": 42, "num_ctx": 8192,
    }
    assert reply.thinking.startswith("Önce fines.py")
    assert reply.done_reason == "stop"
    assert reply.cut_off is False


def test_thinking_off_is_sent_to_ollama():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json=ollama_reply(json.dumps(GOOD))
        )

    settings = Settings(model="deneme:1b", think=False)
    chat(fake_ollama(handler), settings, MESSAGES)

    assert seen["body"]["think"] is False


@pytest.mark.parametrize("done_reason, cut_off", [
    ("length", True), ("stop", False), (None, False),
])
def test_length_limit_is_reported(done_reason, cut_off):
    half = '{"file": "library/fines.py", "old": "    ret'

    def handler(request):
        return httpx.Response(
            200, json=ollama_reply(half, done_reason)
        )

    reply = chat(fake_ollama(handler), SETTINGS, MESSAGES)

    assert reply.content == half
    assert reply.done_reason == done_reason
    assert reply.cut_off is cut_off


def test_broken_json_is_schema_error():
    with pytest.raises(SchemaError, match="geçerli bir JSON"):
        parse_reply('{"file": "library/fines.py", "old": ')


def test_missing_field_is_schema_error():
    content = json.dumps({"file": "library/fines.py"})
    with pytest.raises(SchemaError, match="'old' alanı eksik"):
        parse_reply(content)


def test_timeout_is_model_error():
    def handler(request):
        raise httpx.ReadTimeout("yavaş", request=request)

    with pytest.raises(ModelError, match="5 saniyede"):
        chat(fake_ollama(handler), SETTINGS, MESSAGES)


def test_unreachable_ollama_is_model_error():
    def handler(request):
        raise httpx.ConnectError("kapalı", request=request)

    with pytest.raises(ModelError, match="ulaşılamadı"):
        chat(fake_ollama(handler), SETTINGS, MESSAGES)


def test_missing_model_is_model_error():
    def handler(request):
        return httpx.Response(
            404, json={"error": "model not found"}
        )

    with pytest.raises(ModelError, match="ollama pull"):
        chat(fake_ollama(handler), SETTINGS, MESSAGES)


def test_environment_overrides_model_and_url(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text('model = "a:1b"\n', encoding="utf-8")
    env = {
        "PATCHER_MODEL": "b:2b",
        "PATCHER_OLLAMA_URL": "http://ollama:11434",
        "PATCHER_TIMEOUT_SECONDS": "1800",
        "PATCHER_NUM_CTX": "16384",
        "PATCHER_SEED": "7",
    }
    settings = load_settings(path, env)
    assert settings.model == "b:2b"
    assert settings.ollama_url == "http://ollama:11434"
    assert settings.timeout_seconds == 1800
    assert settings.num_ctx == 16384
    assert settings.seed == 7


@pytest.mark.parametrize("name", [
    "PATCHER_TIMEOUT_SECONDS", "PATCHER_NUM_CTX",
    "PATCHER_SEED",
])
@pytest.mark.parametrize("value", ["0", "-5", "30dk"])
def test_bad_integer_is_reported(tmp_path, name, value):
    path = tmp_path / "settings.toml"
    path.write_text('model = "a:1b"\n', encoding="utf-8")
    env = {name: value}
    with pytest.raises(ValueError, match="pozitif"):
        load_settings(path, env)


@pytest.mark.parametrize("in_file, value, expected", [
    ("true", "false", False),
    ("false", "true", True),
    ("true", "False", False),
    ("false", "", False),  # boş değişken dosyadaki ayarı bırakır
])
def test_environment_overrides_thinking(
    tmp_path, in_file, value, expected
):
    path = tmp_path / "settings.toml"
    path.write_text(
        f'model = "a:1b"\nthink = {in_file}\n', encoding="utf-8"
    )
    settings = load_settings(path, {"PATCHER_THINK": value})
    assert settings.think is expected


@pytest.mark.parametrize("value", ["0", "off", "kapalı"])
def test_bad_thinking_value_is_reported(tmp_path, value):
    path = tmp_path / "settings.toml"
    path.write_text('model = "a:1b"\n', encoding="utf-8")
    env = {"PATCHER_THINK": value}
    with pytest.raises(ValueError, match="true ya da false"):
        load_settings(path, env)


def test_unknown_setting_is_reported(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text(
        'model = "a:1b"\ntempratur = 0\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="tempratur"):
        load_settings(path, {})


def test_settings_file_keeps_thinking_on():
    settings = load_settings(env={})
    assert settings.think is True
    assert settings.num_ctx == 8192
