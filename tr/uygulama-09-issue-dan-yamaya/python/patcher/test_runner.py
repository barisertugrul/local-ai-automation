"""Testleri ağı kapalı bir Docker konteynerinde çalıştırır.

Modelin yazdığı kod güvenilmez sayılır. Bu yüzden testler:
  - deponun geçici bir kopyasında,
  - ağı kapalı, belleği ve işlem sayısı sınırlı,
  - yetkisiz bir kullanıcıyla
çalışır. Asıl depoya hiçbir şey yazılmaz.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

IMAGE = "local-ai-automation/test-runner:0.1"
DOCKER_DIR = Path(__file__).resolve().parent.parent / "docker"
MEMORY_LIMIT = "256m"
CPU_LIMIT = "1"
PIDS_LIMIT = "128"
TIMEOUT_SECONDS = 120
OUTPUT_LIMIT = 4000  # modele gidecek çıktının en çok uzunluğu

PYTEST_PASSED = 0
PYTEST_FAILED = 1
# Testler toplanamadı: yama söz dizimini ya da bir import'u
# bozduysa pytest testleri içe aktaramaz ve 2 koduyla çıkar.
PYTEST_INTERRUPTED = 2
# Bu kodlar test sonucudur; ötekiler çalıştırma hatasıdır.
TEST_OUTCOMES = (
    PYTEST_PASSED, PYTEST_FAILED, PYTEST_INTERRUPTED
)


class RunnerError(Exception):
    """Testler hiç çalıştırılamadığında yükseltilir."""


@dataclass
class TestResult:
    passed: bool
    exit_code: int | None
    output: str
    seconds: float
    timed_out: bool = False


def build_command(
    workdir: Path, targets: list[str], name: str,
    engine: str = "docker",
) -> list[str]:
    """Konteyneri başlatacak komutu hazırlar."""
    return [
        engine, "run", "--rm",
        "--name", name,
        "--network", "none",
        "--memory", MEMORY_LIMIT,
        "--memory-swap", MEMORY_LIMIT,
        "--cpus", CPU_LIMIT,
        "--pids-limit", PIDS_LIMIT,
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--read-only",
        "--tmpfs", "/tmp",
        "--mount", f"type=bind,src={workdir},dst=/work,readonly",
        IMAGE,
        "python", "-m", "pytest", "-q", "--tb=short",
        "-p", "no:cacheprovider", *targets,
    ]


def check_engine(engine: str = "docker") -> None:
    """Docker'ın Linux konteyneri çalıştırabildiğini denetler.

    Windows'ta Docker Desktop "Windows containers" kipindeyse
    Linux imajı çalışmaz; bu durumda açık bir mesaj verilir.
    """
    if shutil.which(engine) is None:
        raise RunnerError(
            f"'{engine}' bulunamadı. Docker kurulu mu?"
        )
    info = subprocess.run(
        [engine, "info", "--format", "{{.OSType}}"],
        capture_output=True,
    )
    if info.returncode != 0:
        raise RunnerError(
            "Docker çalışmıyor. Docker Desktop'ı başlatın."
        )
    os_type = _decode(info.stdout).strip()
    if os_type != "linux":
        raise RunnerError(
            f"Docker '{os_type}' konteyneri çalıştırıyor. "
            "Linux konteynerlerine geçin."
        )


def ensure_image(engine: str = "docker") -> None:
    """Test imajı yoksa Dockerfile'dan oluşturur.

    İmaj bir kez oluşturulur; oluşturma sırasında ağ gerekir.
    """
    check = subprocess.run(
        [engine, "image", "inspect", IMAGE],
        capture_output=True,
    )
    if check.returncode == 0:
        return
    build = subprocess.run(
        [engine, "build", "-t", IMAGE, str(DOCKER_DIR)],
        capture_output=True,
    )
    if build.returncode != 0:
        detail = _decode(build.stdout + build.stderr)
        raise RunnerError(f"Test imajı oluşturulamadı:\n{detail}")


def run_tests(
    repo: Path, targets: list[str] | None = None,
    timeout: int = TIMEOUT_SECONDS, engine: str = "docker",
) -> TestResult:
    """Deponun kopyasında testleri çalıştırır."""
    check_engine(engine)
    ensure_image(engine)
    name = f"patcher-{uuid.uuid4().hex[:12]}"

    with tempfile.TemporaryDirectory() as tmp:
        workdir = _copy(repo, Path(tmp))
        command = build_command(
            workdir, targets or [], name, engine
        )
        started = time.monotonic()
        try:
            result = subprocess.run(
                command, capture_output=True, timeout=timeout
            )
        except subprocess.TimeoutExpired as error:
            _stop(engine, name)
            output = _decode((error.stdout or b"") + b"\n")
            return TestResult(
                passed=False, exit_code=None,
                output=_trim(output + "Süre aşıldı."),
                seconds=time.monotonic() - started,
                timed_out=True,
            )

    return _result(result, time.monotonic() - started)


def run_tests_local(
    repo: Path, targets: list[str] | None = None,
    timeout: int = TIMEOUT_SECONDS,
) -> TestResult:
    """Testleri Docker olmadan, bu bilgisayarda çalıştırır.

    Bellek Docker'a yetmediğinde kullanılır. Yalıtım yoktur:
    modelin yazdığı kod doğrudan bu bilgisayarda çalışır.
    Yalnızca güvendiğiniz bir depoda kullanın.
    """
    with tempfile.TemporaryDirectory() as tmp:
        workdir = _copy(repo, Path(tmp))
        command = [
            sys.executable, "-m", "pytest", "-q", "--tb=short",
            "-p", "no:cacheprovider", *(targets or []),
        ]
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        started = time.monotonic()
        try:
            result = subprocess.run(
                command, cwd=workdir, env=env,
                capture_output=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            output = _decode((error.stdout or b"") + b"\n")
            return TestResult(
                passed=False, exit_code=None,
                output=_trim(output + "Süre aşıldı."),
                seconds=time.monotonic() - started,
                timed_out=True,
            )
    return _result(result, time.monotonic() - started)


def _copy(repo: Path, tmp: Path) -> Path:
    """Depoyu geçici klasöre kopyalar; asıl depo değişmez."""
    workdir = tmp / "repo"
    ignore = shutil.ignore_patterns(
        ".git", ".venv", "__pycache__", ".pytest_cache"
    )
    shutil.copytree(repo, workdir, ignore=ignore)
    return workdir


def _result(
    result: subprocess.CompletedProcess, seconds: float,
) -> TestResult:
    """pytest çıkış kodunu TestResult'a çevirir.

    Toplanamayan testler de başarısız sonuçtur: hata çıktısı
    modele gösterilir, model yamasını düzeltebilir.
    """
    output = _decode(result.stdout + result.stderr)
    if result.returncode not in TEST_OUTCOMES:
        raise RunnerError(
            f"Testler çalıştırılamadı (kod {result.returncode}):"
            f"\n{_trim(output)}"
        )
    return TestResult(
        passed=result.returncode == PYTEST_PASSED,
        exit_code=result.returncode,
        output=_trim(output),
        seconds=seconds,
    )


def _stop(engine: str, name: str) -> None:
    """Süresi dolan konteyneri durdurur."""
    subprocess.run([engine, "kill", name], capture_output=True)


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def _trim(text: str) -> str:
    """Uzun çıktının sonunu tutar; hata özeti sondadır."""
    if len(text) <= OUTPUT_LIMIT:
        return text
    return "...\n" + text[-OUTPUT_LIMIT:]


def main() -> int:
    import argparse

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Testleri Docker içinde çalıştırır."
    )
    parser.add_argument("repo", type=Path)
    parser.add_argument("targets", nargs="*")
    args = parser.parse_args()
    try:
        result = run_tests(args.repo, args.targets)
    except RunnerError as error:
        print(error)
        return 2
    print(result.output)
    status = "geçti" if result.passed else "kaldı"
    if result.timed_out:
        status = "süre aşıldı"
    print(f"Sonuç: {status} ({result.seconds:.1f} sn)")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
