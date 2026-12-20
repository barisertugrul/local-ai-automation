"""Örnek depoyu doğrular.

Her issue için geçici bir kopyada şunları denetler:
  1. Temel testler hatalı kodda geçiyor.
  2. Issue testi hatalı kodda kalıyor.
  3. Referans çözümden sonra temel testler ve issue testi
     geçiyor.
Son olarak on çözüm birlikte uygulanır ve bütün testler
çalıştırılır.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "depo"
PASSED, FAILED = 0, 1  # pytest çıkış kodları


def copy_repo(target: Path) -> Path:
    ignore = shutil.ignore_patterns(
        "__pycache__", ".pytest_cache", ".git"
    )
    return Path(shutil.copytree(REPO, target, ignore=ignore))


def apply_fix(repo: Path, fix: dict) -> None:
    path = repo / fix["file"]
    text = path.read_text(encoding="utf-8")
    count = text.count(fix["old"])
    if count != 1:
        raise ValueError(
            f"{fix['file']}: eski metin {count} kez bulundu"
        )
    new_text = text.replace(fix["old"], fix["new"])
    path.write_text(new_text, encoding="utf-8", newline="\n")


def run_tests(repo: Path, *targets: str) -> int:
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
    }
    command = [
        sys.executable, "-m", "pytest", "-q",
        "-p", "no:cacheprovider", *targets,
    ]
    result = subprocess.run(
        command, cwd=repo, env=env,
        capture_output=True, timeout=60,
    )
    if result.returncode not in (PASSED, FAILED):
        output = result.stdout + result.stderr
        text = output.decode("utf-8", errors="replace")
        raise RuntimeError(f"pytest çalışmadı:\n{text}")
    return result.returncode


def check_issue(fix: dict, workdir: Path) -> list[str]:
    """Bir issue'yu denetler, başarısız denetimleri verir."""
    number = f"{fix['issue']:02}"
    issue_test = f"tests/issues/test_issue_{number}.py"
    repo = copy_repo(workdir / number)
    checks = {
        "temel testler önce geçiyor":
            run_tests(repo, "tests/core") == PASSED,
        "issue testi önce kalıyor":
            run_tests(repo, issue_test) == FAILED,
    }
    apply_fix(repo, fix)
    checks["çözümden sonra geçiyor"] = (
        run_tests(repo, "tests/core", issue_test) == PASSED
    )
    return [name for name, ok in checks.items() if not ok]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    solutions_file = ROOT / "solutions.json"
    fixes = json.loads(solutions_file.read_text(encoding="utf-8"))
    errors = 0

    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        for fix in fixes:
            problems = check_issue(fix, workdir)
            errors += bool(problems)
            status = "tamam"
            if problems:
                status = "HATA: " + ", ".join(problems)
            label = f"issue-{fix['issue']:02} ({fix['difficulty']})"
            print(f"{label}: {status}")

        repo = copy_repo(workdir / "hepsi")
        for fix in fixes:
            apply_fix(repo, fix)
        all_passed = run_tests(repo) == PASSED
        errors += not all_passed
        status = "tamam" if all_passed else "HATA"
        print(f"on çözüm birlikte: {status}")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
