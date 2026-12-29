"""Ayarları settings.toml dosyasından okur.

Model adı, Ollama adresi, yanıt süresi sınırı, bağlam
penceresi, düşünme ve seed ortam değişkeniyle değiştirilebilir.
GitHub Actions'ta farklı modeller ve ayarlar bu yolla denenir.
"""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

SETTINGS_FILE = (
    Path(__file__).resolve().parent.parent / "settings.toml"
)
ENV_MODEL = "PATCHER_MODEL"
ENV_OLLAMA_URL = "PATCHER_OLLAMA_URL"
ENV_THINK = "PATCHER_THINK"
# Tam sayı ayarlar: ortam değişkeni -> ayar adı
ENV_INTEGERS = {
    "PATCHER_TIMEOUT_SECONDS": "timeout_seconds",
    "PATCHER_NUM_CTX": "num_ctx",
    "PATCHER_SEED": "seed",
}
# Açık/kapalı bir ayarın ortam değişkenindeki yazımı
BOOLEANS = {"true": True, "false": False}


@dataclass(frozen=True)
class Settings:
    model: str
    ollama_url: str = "http://localhost:11434"
    num_ctx: int = 8192
    think: bool = False
    temperature: float = 0.6
    top_p: float = 0.95
    top_k: int = 20
    seed: int = 42
    timeout_seconds: int = 600
    max_attempts: int = 3
    context_files: int = 2
    context_chars: int = 12000


def load_settings(
    path: Path = SETTINGS_FILE, env: dict | None = None
) -> Settings:
    """Ayar dosyasını okur, ortam değişkenlerini uygular."""
    env = os.environ if env is None else env
    with open(path, "rb") as file:
        data = tomllib.load(file)
    if env.get(ENV_MODEL):
        data["model"] = env[ENV_MODEL]
    if env.get(ENV_OLLAMA_URL):
        data["ollama_url"] = env[ENV_OLLAMA_URL]
    for name, key in ENV_INTEGERS.items():
        value = env.get(name)
        if not value:
            continue
        if not value.isdigit() or int(value) == 0:
            raise ValueError(
                f"{name} pozitif bir tam sayı olmalı: {value!r}"
            )
        data[key] = int(value)
    think = env.get(ENV_THINK)
    if think:
        if think.lower() not in BOOLEANS:
            raise ValueError(
                f"{ENV_THINK} true ya da false olmalı: {think!r}"
            )
        data["think"] = BOOLEANS[think.lower()]
    known = Settings.__dataclass_fields__
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise ValueError(
            f"{path.name} içinde bilinmeyen ayar: "
            + ", ".join(unknown)
        )
    return Settings(**data)
