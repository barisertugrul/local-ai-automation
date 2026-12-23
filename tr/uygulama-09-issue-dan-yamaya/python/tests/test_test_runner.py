from pathlib import Path

import pytest

from patcher import test_runner
from patcher.test_runner import (
    build_command,
    run_tests,
    run_tests_local,
)

SAMPLE = Path(__file__).resolve().parents[2] / "ornek-veri" / "depo"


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
