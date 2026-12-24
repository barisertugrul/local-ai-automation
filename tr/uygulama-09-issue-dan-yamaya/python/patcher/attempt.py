"""Bir issue için yama döngüsünü çalıştırır.

arama -> model -> öneri denetimi -> kopyaya uygulama -> testler

Başarısız denemede hata, konuşmaya yeni bir kullanıcı mesajı
olarak eklenir ve model yeniden denenir. Test kodu modele
gösterilmez; yalnızca kırpılmış hata çıktısı gider. Her öneri
deponun ilk hâline uygulanır, öneriler üst üste binmez.
"""

import dataclasses
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from patcher.memory import available_gb, model_memory_gb
from patcher.model import (
    ModelError,
    SchemaError,
    chat,
    make_client,
    parse_reply,
)
from patcher.patch import (
    INDENT,
    PatchError,
    PatchProposal,
    apply_patch,
    copy_repo,
)
from patcher.prompt import build_messages
from patcher.run_log import RunLog, log_path
from patcher.settings import Settings, load_settings
from patcher.test_runner import (
    RunnerError,
    TestResult,
    run_tests,
    run_tests_local,
)

SCHEMA_ERROR = "schema_error"
PATCH_ERROR = "patch_error"
TESTS_FAILED = "tests_failed"
TESTS_PASSED = "tests_passed"
MODEL_ERROR = "model_error"
NOT_TESTED = "not_tested"  # yalnızca yanıt süresi ölçülürken

# Kayda yazılan düşünme metninin sonu (karakter). Düşünme
# tekrara girdiyse bu kısımda görünür.
THINKING_TAIL = 500

Runner = Callable[[Path, list[str]], TestResult]

# Komut satırındaki --runner seçenekleri
RUNNERS: dict[str, Runner] = {
    "docker": run_tests,
    "local": run_tests_local,
}
LOCAL_WARNING = (
    "Uyarı: testler Docker olmadan çalışıyor. Modelin yazdığı "
    "kod bu bilgisayarda yalıtımsız çalışacak."
)


@dataclass
class Attempt:
    number: int
    outcome: str
    detail: str = ""
    proposal: PatchProposal | None = None
    diff: str = ""
    model_seconds: float = 0.0
    test_seconds: float | None = None
    free_gb_before: float | None = None
    free_gb_after: float | None = None
    model_gb: float | None = None
    match: str | None = None  # patch.EXACT ya da patch.INDENT


@dataclass
class IssueResult:
    issue: int
    files: list[str]
    attempts: list[Attempt]

    @property
    def solved(self) -> bool:
        last = self.attempts[-1] if self.attempts else None
        return last is not None and last.outcome == TESTS_PASSED


def issue_number(path: Path) -> int:
    """issue-07.md gibi bir dosya adından numarayı alır."""
    digits = "".join(ch for ch in path.stem if ch.isdigit())
    if not digits:
        raise ValueError(f"{path.name} adında numara yok.")
    return int(digits)


def test_targets(issue: int) -> list[str]:
    """Döngüde çalışan testler: temel testler ve issue testi."""
    return [
        "tests/core",
        f"tests/issues/test_issue_{issue:02d}.py",
    ]


def feedback(attempt: Attempt) -> str:
    """Başarısız denemeyi modele anlatan mesajı yazar."""
    if attempt.outcome == SCHEMA_ERROR:
        return (
            f"Yanıtın kullanılamadı: {attempt.detail}\n"
            "Aynı kurallarla yeni bir yanıt ver."
        )
    if attempt.outcome == PATCH_ERROR:
        return (
            f"Önerin uygulanamadı: {attempt.detail}\n"
            "Dosyayı yeniden incele ve yeni bir öneri ver."
        )
    return (
        "Önerin uygulandı ama testler geçmedi. Test "
        "çıktısının sonu:\n\n"
        f"```\n{attempt.detail.strip()}\n```\n\n"
        "Öneriler her seferinde dosyanın ilk hâline "
        "uygulanır. Yeni bir öneri ver."
    )


def evaluate(
    repo: Path, content: str, issue: int,
    runner: Runner | None,
) -> Attempt:
    """Model yanıtını denetler, uygular ve test eder.

    runner None ise testler çalıştırılmaz.
    """
    try:
        proposal = parse_reply(content)
    except SchemaError as error:
        return Attempt(0, SCHEMA_ERROR, str(error))
    with tempfile.TemporaryDirectory() as tmp:
        work = copy_repo(repo, Path(tmp) / "repo")
        try:
            applied = apply_patch(work, proposal)
        except PatchError as error:
            return Attempt(0, PATCH_ERROR, str(error), proposal)
        diff, match = applied.diff, applied.match
        if runner is None:
            return Attempt(
                0, NOT_TESTED, "", proposal, diff, match=match
            )
        result = runner(work, test_targets(issue))
    outcome = TESTS_PASSED if result.passed else TESTS_FAILED
    detail = "" if result.passed else result.output
    return Attempt(
        0, outcome, detail, proposal, diff,
        test_seconds=round(result.seconds, 3), match=match,
    )


def run_issue(
    repo: Path, issue_path: Path, settings: Settings,
    client: httpx.Client, runner: Runner | None = run_tests,
    log: RunLog | None = None,
) -> IssueResult:
    """Bir issue'yu en çok max_attempts denemede çözmeye çalışır."""
    issue_text = issue_path.read_text(encoding="utf-8")
    issue = issue_number(issue_path)
    messages, files = build_messages(repo, issue_text, settings)
    result = IssueResult(issue, files, [])

    for number in range(1, settings.max_attempts + 1):
        prompt_chars = sum(len(m["content"]) for m in messages)
        free_before = available_gb()
        started = time.monotonic()
        reply = None
        try:
            reply = chat(client, settings, messages)
        except ModelError as error:
            attempt = Attempt(number, MODEL_ERROR, str(error))
        model_seconds = round(time.monotonic() - started, 3)
        if reply is not None:
            # Model hâlâ bellekteyken ölçülür.
            free_after = available_gb()
            model_gb = model_memory_gb(client, settings.model)
            messages.append(
                {"role": "assistant", "content": reply.content}
            )
            attempt = evaluate(
                repo, reply.content, issue, runner
            )
            attempt.number = number
            attempt.free_gb_after = free_after
            attempt.model_gb = model_gb
        attempt.free_gb_before = free_before
        attempt.model_seconds = model_seconds
        result.attempts.append(attempt)
        if log:
            log.write(_record(
                settings, issue, files, prompt_chars,
                reply, attempt, runner,
            ))
        if attempt.outcome in (
            TESTS_PASSED, NOT_TESTED, MODEL_ERROR
        ):
            break
        messages.append(
            {"role": "user", "content": feedback(attempt)}
        )
    return result


def runner_name(runner: Runner | None) -> str | None:
    """Kayıt için çalıştırıcının adını verir."""
    if runner is None:
        return None
    for name, known in RUNNERS.items():
        if runner is known:
            return name
    return getattr(runner, "__name__", "other")


def _record(
    settings: Settings, issue: int, files: list[str],
    prompt_chars: int, reply, attempt: Attempt,
    runner: Runner | None,
) -> dict:
    proposal = attempt.proposal
    return {
        "model": settings.model,
        "runner": runner_name(runner),
        "num_ctx": settings.num_ctx,
        "think": settings.think,
        "temperature": settings.temperature,
        "issue": issue,
        "attempt": attempt.number,
        "files": files,
        "prompt_chars": prompt_chars,
        "prompt_tokens": reply and reply.prompt_tokens,
        "output_tokens": reply and reply.output_tokens,
        "total_seconds": reply and reply.total_seconds,
        "load_seconds": reply and reply.load_seconds,
        "model_seconds": attempt.model_seconds,
        "test_seconds": attempt.test_seconds,
        "free_gb_before": attempt.free_gb_before,
        "free_gb_after": attempt.free_gb_after,
        "model_gb": attempt.model_gb,
        "proposal": (
            dataclasses.asdict(proposal) if proposal else None
        ),
        "match": attempt.match,
        "outcome": attempt.outcome,
        "detail": attempt.detail,
        "thinking_chars": reply and len(reply.thinking),
        "thinking_tail": reply and reply.thinking[-THINKING_TAIL:],
    }


def main() -> int:
    import argparse
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Bir issue için yama önerir ve dener."
    )
    parser.add_argument("repo", type=Path)
    parser.add_argument("issue", type=Path)
    parser.add_argument("--model", help="settings.toml yerine")
    parser.add_argument("--log", type=Path, help="JSONL dosyası")
    parser.add_argument(
        "--no-tests", action="store_true",
        help="Tek deneme, test yok: yalnızca yanıt süresi",
    )
    parser.add_argument(
        "--runner", choices=sorted(RUNNERS), default="docker",
        help="Testlerin çalıştığı yer (local: yalıtımsız)",
    )
    args = parser.parse_args()

    settings = load_settings()
    if args.model:
        settings = dataclasses.replace(settings, model=args.model)
    if args.no_tests:
        settings = dataclasses.replace(settings, max_attempts=1)
    log = RunLog(args.log or log_path(settings.model))
    runner = None if args.no_tests else RUNNERS[args.runner]
    if runner is run_tests_local:
        print(LOCAL_WARNING)

    client = make_client(settings)
    try:
        result = run_issue(
            args.repo, args.issue, settings, client, runner, log
        )
    except RunnerError as error:
        print(error)
        return 2
    finally:
        client.close()

    print(f"Model: {settings.model}  Issue: {result.issue}")
    print("Dosyalar: " + ", ".join(result.files))
    for attempt in result.attempts:
        print(_describe(attempt))
    print(f"Kayıt: {log.path}")
    last = result.attempts[-1]
    if last.diff:
        print("\nSon fark:\n" + last.diff)
    if last.outcome == MODEL_ERROR:
        return 2
    if last.outcome == NOT_TESTED:
        print("Sonuç: test çalıştırılmadı")
        return 0
    status = "çözüldü" if result.solved else "çözülemedi"
    count = len(result.attempts)
    print(f"Sonuç: {status} ({count} deneme)")
    return 0 if result.solved else 1


def _describe(attempt: Attempt) -> str:
    times = f"model {attempt.model_seconds:.1f} sn"
    if attempt.test_seconds is not None:
        times += f", test {attempt.test_seconds:.1f} sn"
    if attempt.model_gb is not None:
        times += f", model belleği {attempt.model_gb:.1f} GB"
    if attempt.free_gb_after is not None:
        times += f", boş bellek {attempt.free_gb_after:.1f} GB"
    if attempt.match == INDENT:
        times += ", girinti düzeltildi"
    line = f"Deneme {attempt.number}: {attempt.outcome} ({times})"
    if attempt.detail and attempt.outcome != TESTS_FAILED:
        line += "\n  " + attempt.detail.splitlines()[0]
    return line


if __name__ == "__main__":
    raise SystemExit(main())
