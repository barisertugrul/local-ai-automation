import json
import sys
from pathlib import Path

import httpx
import pytest

from patcher import attempt as loop
from patcher import test_runner
from patcher.model import make_client
from patcher.run_log import RunLog, read_log
from patcher.settings import Settings

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SAMPLE = SAMPLE_ROOT / "depo"
ISSUE_01 = SAMPLE_ROOT / "issues" / "issue-01.md"
SOLUTIONS = json.loads(
    (SAMPLE_ROOT / "solutions.json").read_text(encoding="utf-8")
)
SOLUTION_01 = {
    k: v for k, v in SOLUTIONS[0].items()
    if k in ("file", "old", "new", "reason")
}
WRONG_OLD = dict(SOLUTION_01, old="    return gun + 1")
SETTINGS = Settings(model="sahte:1b", max_attempts=3)
# Uygulanan ama dosyanın söz dizimini bozan bir öneri
BROKEN_SYNTAX = dict(SOLUTION_01, new="    return diff +")
# "old" alanı bitmeden kesilmiş, uzun bir yanıt
HALF = '{"file": "library/fines.py", "old": "' + "x = 1 " * 2000


class Cut(str):
    """Uzunluk sınırında kesilmiş bir model yanıtı."""


def docker_ready() -> bool:
    try:
        test_runner.check_engine()
    except test_runner.RunnerError:
        return False
    return True


def fake_runner(work: Path, targets: list[str]):
    """Docker yokken yerine geçer: hatanın düzelip
    düzelmediğine kaynak koda bakarak karar verir."""
    source = (work / "library" / "fines.py").read_text(
        encoding="utf-8"
    )
    fixed = "return diff + 1" not in source
    output = "" if fixed else "E   assert 1 == 0\n1 failed"
    code = 0 if fixed else 1
    return test_runner.TestResult(fixed, code, output, 0.1)


RUNNER = test_runner.run_tests if docker_ready() else fake_runner


class FakeOllama:
    """Sırayla verilen yanıtları döndürür, istekleri saklar."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request):
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": SETTINGS.model, "size": 2 * 1024**3}
            ]})
        self.requests.append(json.loads(request.content))
        content = self.replies.pop(0)
        cut = isinstance(content, Cut)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        return httpx.Response(200, json={
            "message": {
                "role": "assistant", "content": content,
                "thinking": "düşün " * 200,
            },
            "done_reason": "length" if cut else "stop",
            "prompt_eval_count": 900,
            "eval_count": 60,
            "total_duration": 3_000_000_000,
            "load_duration": 1_000_000_000,
        })

    def client(self):
        transport = httpx.MockTransport(self)
        return make_client(SETTINGS, transport)


def last_user_message(request: dict) -> str:
    return request["messages"][-1]["content"]


def echoed_reply(request: dict) -> str:
    """Önceki yanıtın konuşmaya eklenen hâli."""
    message = request["messages"][-2]
    assert message["role"] == "assistant"
    return message["content"]


def test_second_attempt_fixes_the_issue(tmp_path):
    ollama = FakeOllama(WRONG_OLD, SOLUTION_01)
    log = RunLog(tmp_path / "run.jsonl")

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(),
        RUNNER, log,
    )

    assert result.solved
    outcomes = [a.outcome for a in result.attempts]
    assert outcomes == [loop.PATCH_ERROR, loop.TESTS_PASSED]
    second_prompt = last_user_message(ollama.requests[1])
    assert "bulunamadı" in second_prompt
    echoed = echoed_reply(ollama.requests[1])
    assert json.loads(echoed) == WRONG_OLD
    assert "-    return diff + 1" in result.attempts[1].diff

    records = read_log(log.path)
    assert [r["attempt"] for r in records] == [1, 2]
    assert records[1]["outcome"] == "tests_passed"
    assert records[1]["prompt_tokens"] == 900
    assert records[1]["proposal"]["file"] == "library/fines.py"
    assert records[1]["model_gb"] == 2.0
    assert records[0]["match"] is None
    assert records[1]["match"] == "exact"
    assert records[1]["num_ctx"] == SETTINGS.num_ctx
    assert records[1]["think"] is SETTINGS.think
    assert records[1]["seed"] == SETTINGS.seed
    assert records[1]["done_reason"] == "stop"
    assert records[1]["thinking_chars"] == 1200
    tail = records[1]["thinking_tail"]
    assert len(tail) == loop.THINKING_TAIL
    assert tail.endswith("düşün ")
    if sys.platform in ("win32", "linux"):
        assert records[1]["free_gb_before"] > 0
        assert records[1]["free_gb_after"] > 0


def test_test_files_are_refused():
    bad = dict(SOLUTION_01, file="tests/issues/test_issue_01.py")
    ollama = FakeOllama(bad)
    settings = Settings(model="sahte:1b", max_attempts=1)

    result = loop.run_issue(
        SAMPLE, ISSUE_01, settings, ollama.client(), RUNNER
    )

    assert not result.solved
    assert result.attempts[0].outcome == loop.PATCH_ERROR
    assert "Test dosyaları" in result.attempts[0].detail


def test_failed_tests_output_goes_back_to_model():
    no_fix = dict(
        SOLUTION_01,
        new="    return diff + 1  # değişmedi",
    )
    ollama = FakeOllama(no_fix, SOLUTION_01)

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), RUNNER
    )

    assert result.solved
    assert result.attempts[0].outcome == loop.TESTS_FAILED
    second_prompt = last_user_message(ollama.requests[1])
    assert "testler geçmedi" in second_prompt
    assert "test_issue_01" not in ollama.requests[0][
        "messages"
    ][1]["content"]


def test_schema_error_is_retried_and_limited():
    ollama = FakeOllama("tamam", "{}", '{"file": 1}')

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), RUNNER
    )

    assert len(result.attempts) == 3
    assert {a.outcome for a in result.attempts} == {
        loop.SCHEMA_ERROR
    }
    assert "JSON" in last_user_message(ollama.requests[1])


def test_cut_reply_is_recorded_and_shortened(tmp_path):
    ollama = FakeOllama(Cut(HALF), SOLUTION_01)
    log = RunLog(tmp_path / "run.jsonl")

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(),
        RUNNER, log,
    )

    assert result.solved
    outcomes = [a.outcome for a in result.attempts]
    assert outcomes == [loop.LENGTH_LIMIT, loop.TESTS_PASSED]
    detail = result.attempts[0].detail
    assert "düşünme 1200" in detail
    assert f"yanıt {len(HALF)} karakter" in detail
    second = ollama.requests[1]
    assert echoed_reply(second) == (
        HALF[:loop.ECHO_LIMIT] + loop.CUT_MARK
    )
    assert "uzunluk sınırında" in last_user_message(second)
    records = read_log(log.path)
    assert records[0]["outcome"] == "length_limit"
    assert [r["done_reason"] for r in records] == [
        "length", "stop"
    ]


def test_cut_replies_do_not_fill_the_next_prompts():
    ollama = FakeOllama(Cut(HALF), Cut(HALF), Cut(HALF))

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), RUNNER
    )

    assert [a.outcome for a in result.attempts] == [
        loop.LENGTH_LIMIT
    ] * 3
    sizes = [
        sum(len(m["content"]) for m in request["messages"])
        for request in ollama.requests
    ]
    added = (
        loop.ECHO_LIMIT + len(loop.CUT_MARK)
        + len(loop.feedback(result.attempts[0]))
    )
    assert added < len(HALF) / 10
    assert sizes[1] == sizes[0] + added
    assert sizes[2] == sizes[0] + 2 * added


def test_thinking_that_fills_the_context_is_length_limit():
    ollama = FakeOllama(Cut(""), SOLUTION_01)

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), RUNNER
    )

    outcomes = [a.outcome for a in result.attempts]
    assert outcomes == [loop.LENGTH_LIMIT, loop.TESTS_PASSED]
    assert "yanıt 0 karakter" in result.attempts[0].detail
    assert echoed_reply(ollama.requests[1]) == ""


def test_cut_reply_that_still_parses_is_used():
    whole = json.dumps(SOLUTION_01, ensure_ascii=False)
    ollama = FakeOllama(Cut(whole + "\n" * 50))

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), RUNNER
    )

    assert [a.outcome for a in result.attempts] == [
        loop.TESTS_PASSED
    ]


def test_long_unusable_reply_is_shortened():
    junk = "tamam " * 1000
    ollama = FakeOllama(junk, SOLUTION_01)

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), RUNNER
    )

    assert result.attempts[0].outcome == loop.SCHEMA_ERROR
    assert echoed_reply(ollama.requests[1]) == (
        junk[:loop.ECHO_LIMIT] + loop.CUT_MARK
    )


def test_model_error_stops_the_loop():
    def handler(request):
        raise httpx.ConnectError("kapalı", request=request)

    client = make_client(SETTINGS, httpx.MockTransport(handler))
    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, client, RUNNER
    )

    assert [a.outcome for a in result.attempts] == [
        loop.MODEL_ERROR
    ]


def test_without_runner_only_the_reply_is_checked():
    ollama = FakeOllama(SOLUTION_01)
    settings = Settings(model="sahte:1b", max_attempts=1)

    result = loop.run_issue(
        SAMPLE, ISSUE_01, settings, ollama.client(), None
    )

    assert result.attempts[0].outcome == loop.NOT_TESTED
    assert result.attempts[0].test_seconds is None


@pytest.mark.parametrize("name, number", [
    ("issue-01.md", 1), ("issue-10.md", 10),
])
def test_issue_number(name, number):
    assert loop.issue_number(Path(name)) == number


def test_local_runner_retries_with_test_output(tmp_path):
    no_fix = dict(
        SOLUTION_01,
        new="    return diff + 1  # değişmedi",
    )
    ollama = FakeOllama(no_fix, SOLUTION_01)
    log = RunLog(tmp_path / "run.jsonl")

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(),
        test_runner.run_tests_local, log,
    )

    assert result.solved
    assert result.attempts[0].outcome == loop.TESTS_FAILED
    assert "test_delay" in last_user_message(ollama.requests[1])
    records = read_log(log.path)
    assert {r["runner"] for r in records} == {"local"}


@pytest.mark.parametrize("runner", [
    test_runner.run_tests_local,
    pytest.param(
        test_runner.run_tests,
        marks=pytest.mark.skipif(
            not docker_ready(), reason="Docker çalışmıyor"
        ),
    ),
])
def test_patch_that_breaks_syntax_is_retried(runner, tmp_path):
    ollama = FakeOllama(BROKEN_SYNTAX, SOLUTION_01)
    log = RunLog(tmp_path / "run.jsonl")

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(), runner, log
    )

    assert result.solved
    outcomes = [a.outcome for a in result.attempts]
    assert outcomes == [loop.TESTS_FAILED, loop.TESTS_PASSED]
    second_prompt = last_user_message(ollama.requests[1])
    assert "SyntaxError" in second_prompt
    assert len(read_log(log.path)) == 2


def test_runner_error_is_recorded_and_stops_the_loop(tmp_path):
    def broken_runner(work, targets):
        raise test_runner.RunnerError("Docker çalışmıyor.")

    ollama = FakeOllama(SOLUTION_01, SOLUTION_01)
    log = RunLog(tmp_path / "run.jsonl")

    result = loop.run_issue(
        SAMPLE, ISSUE_01, SETTINGS, ollama.client(),
        broken_runner, log,
    )

    assert not result.solved
    assert [a.outcome for a in result.attempts] == [
        loop.RUNNER_ERROR
    ]
    assert len(ollama.requests) == 1
    [record] = read_log(log.path)
    assert record["outcome"] == "runner_error"
    assert record["detail"] == "Docker çalışmıyor."
    assert record["proposal"]["file"] == "library/fines.py"
    assert record["runner"] == "broken_runner"


@pytest.mark.parametrize("runner, name", [
    (None, None),
    (test_runner.run_tests, "docker"),
    (test_runner.run_tests_local, "local"),
    (fake_runner, "fake_runner"),
])
def test_runner_name(runner, name):
    assert loop.runner_name(runner) == name
