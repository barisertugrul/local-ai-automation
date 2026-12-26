"""Ollama'da çalışan yerel modelden yama önerisi ister.

Yanıtın biçimi JSON şemasıyla zorlanır: Ollama, şemayı
`format` alanında alır ve modelin çıktısını ona uydurur.
Yine de yanıt Pydantic ile ayrıca denetlenir; küçük modeller
şemaya uygun ama anlamsız değerler üretebilir.
"""

from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError

from patcher.patch import PatchProposal
from patcher.settings import Settings

NANOSECONDS = 1_000_000_000
# Bağlam penceresi dolunca Ollama üretimi yarıda keser ve
# done_reason alanına bunu yazar. Olağan bitişte "stop" yazar.
LENGTH = "length"


class ModelError(Exception):
    """Modelden yanıt alınamadığında yükseltilir.

    Bu hatada yeniden denemenin anlamı yoktur; mesaj
    kullanıcıya ne yapması gerektiğini söyler.
    """


class SchemaError(Exception):
    """Yanıt şemaya uymadığında yükseltilir.

    Mesaj, yeniden denemede modele gösterilir.
    """


class PatchResponse(BaseModel):
    file: str
    old: str
    new: str
    reason: str

    def to_proposal(self) -> PatchProposal:
        return PatchProposal(
            file=self.file, old=self.old,
            new=self.new, reason=self.reason,
        )


@dataclass
class ModelReply:
    content: str
    prompt_tokens: int | None
    output_tokens: int | None
    total_seconds: float | None
    load_seconds: float | None
    thinking: str = ""  # düşünen modellerde yanıttan önceki metin
    done_reason: str | None = None  # üretimin bitiş nedeni

    @property
    def cut_off(self) -> bool:
        """Yanıt uzunluk sınırında kesildiyse True verir.

        İstem, düşünme ve yanıt birlikte bağlam penceresine
        sığmamıştır.
        """
        return self.done_reason == LENGTH


def make_client(
    settings: Settings,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    """Ollama'ya bağlanacak istemciyi hazırlar.

    Testlerde `transport` ile sahte bir Ollama verilir.
    """
    return httpx.Client(
        base_url=settings.ollama_url,
        timeout=settings.timeout_seconds,
        transport=transport,
    )


def build_request(
    settings: Settings, messages: list[dict]
) -> dict:
    """Ollama /api/chat isteğinin gövdesini hazırlar."""
    return {
        "model": settings.model,
        "messages": messages,
        "stream": False,
        "think": settings.think,
        "format": PatchResponse.model_json_schema(),
        "options": {
            "temperature": settings.temperature,
            "top_p": settings.top_p,
            "top_k": settings.top_k,
            "seed": settings.seed,
            "num_ctx": settings.num_ctx,
        },
    }


def chat(
    client: httpx.Client, settings: Settings,
    messages: list[dict],
) -> ModelReply:
    """Konuşmayı modele gönderir, yanıtı ve ölçümleri verir."""
    body = build_request(settings, messages)
    try:
        response = client.post("/api/chat", json=body)
    except httpx.TimeoutException as error:
        raise ModelError(
            f"Model {settings.timeout_seconds} saniyede yanıt "
            "vermedi. timeout_seconds değerini artırın ya da "
            "daha küçük bir model deneyin."
        ) from error
    except httpx.TransportError as error:
        raise ModelError(
            f"Ollama'ya ulaşılamadı ({settings.ollama_url}). "
            "Ollama çalışıyor mu?"
        ) from error

    if response.status_code == 404:
        raise ModelError(
            f"'{settings.model}' modeli yüklü değil. Önce "
            f"şunu çalıştırın: ollama pull {settings.model}"
        )
    if response.status_code != 200:
        raise ModelError(
            f"Ollama hata verdi ({response.status_code}): "
            f"{response.text[:300]}"
        )
    try:
        data = response.json()
    except ValueError as error:
        raise ModelError(
            "Ollama'nın yanıtı okunamadı."
        ) from error
    message = data.get("message", {})
    return ModelReply(
        content=message.get("content", ""),
        thinking=message.get("thinking") or "",
        done_reason=data.get("done_reason"),
        prompt_tokens=data.get("prompt_eval_count"),
        output_tokens=data.get("eval_count"),
        total_seconds=_seconds(data.get("total_duration")),
        load_seconds=_seconds(data.get("load_duration")),
    )


def parse_reply(content: str) -> PatchProposal:
    """Model yanıtını şemaya göre denetler, öneriye çevirir."""
    try:
        response = PatchResponse.model_validate_json(content)
    except ValidationError as error:
        raise SchemaError(_describe(error)) from error
    return response.to_proposal()


def _describe(error: ValidationError) -> str:
    """Pydantic hatasını modelin anlayacağı Türkçeye çevirir."""
    problems = error.errors()
    if any(p["type"] == "json_invalid" for p in problems):
        return (
            "Yanıt geçerli bir JSON değil. Yalnızca şemaya "
            "uygun JSON verin."
        )
    parts = []
    for problem in problems:
        field = ".".join(str(x) for x in problem["loc"])
        if problem["type"] == "missing":
            parts.append(f"'{field}' alanı eksik")
        else:
            parts.append(f"'{field}' alanı metin olmalı")
    return "Yanıt şemaya uymuyor: " + ", ".join(parts) + "."


def _seconds(value: int | None) -> float | None:
    if value is None:
        return None
    return round(value / NANOSECONDS, 3)
