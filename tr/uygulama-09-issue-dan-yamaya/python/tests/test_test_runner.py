from pathlib import Path

import pytest

from patcher import test_runner
from patcher.test_runner import (
    build_command,
    run_tests,
    run_tests_local,
)

SAMPLE = Path(__file__).resolve().parents[2] / "ornek-veri" / "depo"
# first() gövdesiz kaldı: modül içe aktarılamaz
BROKEN_MODULE = "def first():\n\ndef second():\n    return 2\n"
TEST_MODULE = (
    "from lib import second\n\n\n"
    "def test_second():\n"
    "    assert second() == 2\n"
)


def broken_repo(path: Path) -> Path:
    """Söz dizimi bozuk bir modül ve onu kullanan bir test.

    pytest'in geçici klasörü yalnızca sahibine açıktır;
    konteynerdeki kullanıcı okuyabilsin diye depo, olağan
    izinlerle açılan bir alt klasöre kurulur.
    """
    repo = path / "repo"
    repo.mkdir()
    (repo / "lib.py").write_text(BROKEN_MODULE, encoding="utf-8")
    (repo / "test_lib.py").write_text(
        TEST_MODULE, encoding="utf-8"
    )
    return repo


def test_container_has_no_network_and_is_limited():
    command = build_command(Path("/tmp/x"), ["tests"], "deneme")
    joined = " ".join(command)
    assert "--network none" in joined
    assert "--memory 256m" in joined
    assert "--cap-drop ALL" in joined
    assert "--read-only" in joined
    assert "dst=/work,readonly" in joined
    assert command[-1] == "tests"


def test_long_output_keeps_the_end():
    text = "a" * 5000 + "SON"
    trimmed = test_runner._trim(text)
    assert trimmed.endswith("SON")
    assert len(trimmed) < len(text)


def docker_ready() -> bool:
    try:
        test_runner.check_engine()
    except test_runner.RunnerError:
        return False
    return True


needs_docker = pytest.mark.skipif(
    not docker_ready(), reason="Docker çalışmıyor"
)


@needs_docker
def test_core_tests_pass_in_container():
    result = run_tests(SAMPLE, ["tests/core"])
    assert result.passed, result.output


@needs_docker
def test_buggy_code_fails_in_container():
    result = run_tests(SAMPLE, ["tests/issues/test_issue_01.py"])
    assert not result.passed
    assert "test_delay_starts_after_due_date" in result.output


@needs_docker
def test_original_repo_is_not_changed(tmp_path):
    before = sorted(p.name for p in SAMPLE.rglob("*"))
    run_tests(SAMPLE, ["tests/core"])
    after = sorted(p.name for p in SAMPLE.rglob("*"))
    assert before == after


@needs_docker
def test_broken_module_fails_in_container(tmp_path):
    result = run_tests(broken_repo(tmp_path))
    assert not result.passed
    assert result.exit_code == 2
    assert "IndentationError" in result.output


def test_core_tests_pass_locally():
    result = run_tests_local(SAMPLE, ["tests/core"])
    assert result.passed, result.output


def test_buggy_code_fails_locally():
    result = run_tests_local(
        SAMPLE, ["tests/issues/test_issue_01.py"]
    )
    assert not result.passed
    assert result.exit_code == 1
    assert "test_delay_starts_after_due_date" in result.output


def test_broken_module_fails_locally(tmp_path):
    result = run_tests_local(broken_repo(tmp_path))
    assert not result.passed
    assert result.exit_code == 2
    assert "IndentationError" in result.output


def test_missing_test_file_is_runner_error():
    with pytest.raises(test_runner.RunnerError, match="kod 4"):
        run_tests_local(SAMPLE, ["tests/yok.py"])


def test_local_run_does_not_change_repo():
    before = sorted(p.name for p in SAMPLE.rglob("*"))
    run_tests_local(SAMPLE, ["tests/core"])
    after = sorted(p.name for p in SAMPLE.rglob("*"))
    assert before == after


def test_local_run_stops_at_timeout(tmp_path):
    (tmp_path / "test_slow.py").write_text(
        "import time\n\n"
        "def test_slow():\n"
        "    time.sleep(30)\n",
        encoding="utf-8",
    )
    result = run_tests_local(tmp_path, timeout=5)
    assert result.timed_out
    assert not result.passed
    assert "Süre aşıldı." in result.output
