"""Okurun çalıştırdığı komut: issue'dan onaylı commit'e.

arama -> model -> yama -> testler -> onay -> dal ve commit

Yeniden deneme döngüsü attempt.py'dedir; burada adımlar sıraya
konur. Onayın ve testlerin ön koşulları (git deposu, Docker)
model çağrılmadan önce denetlenir. Onay verilmezse depo
olduğu gibi kalır.

Kullanım:
    python -m patcher.cli <proje klasörü> <issue.md>
"""

import argparse
import dataclasses
import sys
from pathlib import Path

import httpx

from patcher import approval
from patcher.attempt import (
    LENGTH_LIMIT,
    LOCAL_WARNING,
    MODEL_ERROR,
    PATCH_ERROR,
    RUNNER_ERROR,
    RUNNERS,
    SCHEMA_ERROR,
    TESTS_FAILED,
    TESTS_PASSED,
    Attempt,
    Runner,
    issue_number,
    run_issue,
)
from patcher.model import make_client
from patcher.run_log import RunLog, log_path
from patcher.settings import Settings, load_settings
from patcher.test_runner import (
    RunnerError,
    check_engine,
    run_tests,
    run_tests_local,
)

# Deneme sonuçlarının okura gösterilen karşılıkları
LABELS = {
    SCHEMA_ERROR: "yanıt şemaya uymadı",
    LENGTH_LIMIT: "yanıt uzunluk sınırında kesildi",
    PATCH_ERROR: "yama uygulanamadı",
    TESTS_FAILED: "testler geçmedi",
    TESTS_PASSED: "testler geçti",
    MODEL_ERROR: "model yanıt vermedi",
    RUNNER_ERROR: "testler çalıştırılamadı",
}
WAIT = (
    "Model çalışıyor. Ekran kartı olmayan bilgisayarda bir "
    "deneme birkaç dakika sürebilir."
)
# Model çağrılmadan önce akışı durduran hatalar
BLOCKERS = (ValueError, RunnerError, approval.ApprovalError)
NOT_COMMITTED = "Yama commit edilmedi. Depo olduğu gibi duruyor."
UNCHANGED = (
    "Bulunduğunuz dal ve çalışma klasörünüz değişmedi."
)


def run(
    repo: Path, issue_path: Path, settings: Settings,
    client: httpx.Client, runner: Runner,
    log: RunLog | None = None,
) -> int:
    """Akışı baştan sona yürütür, çıkış kodunu verir.

    0: yama commit edildi ya da onay verilmedi
    1: issue çözülemedi
    2: akış tamamlanamadı (ön koşul, model, test ortamı, git)
    """
    if not issue_path.is_file():
        print(f"{issue_path} bulunamadı.")
        return 2
    try:
        issue = issue_number(issue_path)
        target = approval.prepare(repo, issue)
        if runner is run_tests:
            check_engine()
    except BLOCKERS as error:
        print(error)
        return 2

    print(WAIT)
    result = run_issue(
        repo, issue_path, settings, client, runner, log
    )
    print(f"Model: {settings.model}  Issue: {result.issue}")
    print("Dosyalar: " + ", ".join(result.files))
    for attempt in result.attempts:
        print(describe(attempt))
    if log:
        print(f"Kayıt: {log.path}")
    last = result.attempts[-1]
    if last.outcome == RUNNER_ERROR:
        print(last.detail)
    if last.outcome in (MODEL_ERROR, RUNNER_ERROR):
        return 2
    if not result.solved:
        count = len(result.attempts)
        print(f"Sonuç: çözülemedi ({count} deneme)")
        return 1

    print()
    reason = last.proposal.reason
    if not approval.ask(last.diff, reason):
        print(NOT_COMMITTED)
        return 0
    message = approval.commit_message(
        issue, settings.model, reason
    )
    try:
        commit = approval.commit_patch(
            target, last.proposal, last.diff, message
        )
    except approval.ApprovalError as error:
        print(error)
        print(NOT_COMMITTED)
        return 2
    branch = target.branch
    print(f"Yama {branch} dalına commit edildi ({commit}).")
    print(UNCHANGED)
    print(f"Bakmak için: git show {branch}")
    print(f"Almak için:  git merge {branch}")
    return 0


def describe(attempt: Attempt) -> str:
    """Bir denemeyi okur için özetler."""
    label = LABELS.get(attempt.outcome, attempt.outcome)
    times = f"model {attempt.model_seconds:.0f} sn"
    if attempt.test_seconds is not None:
        times += f", test {attempt.test_seconds:.0f} sn"
    line = f"Deneme {attempt.number}: {label} ({times})"
    # Test çıktısı uzundur; çalıştırma hatasını run() yazar.
    quiet = (TESTS_FAILED, RUNNER_ERROR)
    if attempt.detail and attempt.outcome not in quiet:
        line += "\n  " + attempt.detail.splitlines()[0]
    return line


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        prog="python -m patcher.cli",
        description=(
            "Bir issue için yama önerir, test eder ve "
            "onayınızla yeni bir dala commit eder."
        ),
    )
    parser.add_argument("repo", type=Path, help="proje klasörü")
    parser.add_argument("issue", type=Path, help="issue dosyası")
    parser.add_argument("--model", help="settings.toml yerine")
    parser.add_argument("--log", type=Path, help="JSONL dosyası")
    parser.add_argument(
        "--runner", choices=sorted(RUNNERS), default="docker",
        help="Testlerin çalıştığı yer (local: yalıtımsız)",
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    if args.model:
        settings = dataclasses.replace(settings, model=args.model)
    runner = RUNNERS[args.runner]
    if runner is run_tests_local:
        print(LOCAL_WARNING)
    log = RunLog(args.log or log_path(settings.model))
    client = make_client(settings)
    try:
        return run(
            args.repo, args.issue, settings, client, runner, log
        )
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
