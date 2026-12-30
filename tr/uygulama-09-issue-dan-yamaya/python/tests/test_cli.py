import dataclasses
import json
import shutil

import httpx
import pytest
from git_helpers import (
    BRANCH,
    FIX,
    FIXED_FILE,
    ISSUE_01,
    PREFIX,
    git,
    make_book,
    state,
)

from patcher import cli, test_runner
from patcher.attempt import PATCH_ERROR, TESTS_FAILED, Attempt
from patcher.model import make_client
from patcher.settings import Settings

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git kurulu değil"
)

SETTINGS = Settings(model="sahte:1b", max_attempts=3)
SOLUTION = dataclasses.asdict(FIX)
WRONG_OLD = dict(SOLUTION, old="    return gun + 1")


@pytest.fixture
def book(tmp_path):
    return make_book(tmp_path)


def fake_runner(work, targets):
    """Testlerin yerine geçer: hatanın düzelip düzelmediğine
    kaynak koda bakarak karar verir."""
    source = (work / FIXED_FILE).read_text(encoding="utf-8")
    fixed = "return diff + 1" not in source
    output = "" if fixed else "E   assert 1 == 0\n1 failed"
    code = 0 if fixed else 1
    return test_runner.TestResult(fixed, code, output, 0.1)


class FakeOllama:
    """Sırayla verilen yanıtları döndürür, çağrıları sayar.

    Sayı verilirse o durum koduyla hata döner.
    """

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    def __call__(self, request):
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, text="hata")
        content = json.dumps(reply, ensure_ascii=False)
        return httpx.Response(200, json={
            "message": {"role": "assistant", "content": content},
            "done_reason": "stop",
            "prompt_eval_count": 900,
            "eval_count": 60,
            "total_duration": 3_000_000_000,
            "load_duration": 1_000_000_000,
        })

    def client(self):
        transport = httpx.MockTransport(self)
        return make_client(SETTINGS, transport)


def answer(monkeypatch, text):
    """Onay sorusuna verilecek yanıtı ayarlar.

    Sorulan soruların listesini verir.
    """
    asked = []

    def read(prompt):
        asked.append(prompt)
        return text

    monkeypatch.setattr("builtins.input", read)
    return asked


def run(book, ollama, runner=fake_runner, issue=ISSUE_01):
    return cli.run(
        book.project, issue, SETTINGS, ollama.client(), runner
    )


def test_approved_patch_is_committed_to_a_new_branch(
    book, monkeypatch, capsys
):
    asked = answer(monkeypatch, "e")
    ollama = FakeOllama(SOLUTION)
    before = state(book)

    code = run(book, ollama)

    assert code == 0
    assert len(asked) == 1
    after = state(book)
    assert after["branches"] == ["main", BRANCH]
    assert dict(after, branches=["main"]) == before
    root = book.root
    changed = git(root, "diff", "--name-only", "main", BRANCH)
    assert changed == PREFIX + FIXED_FILE
    body = git(root, "log", "-1", "--format=%B", BRANCH)
    assert body.splitlines()[0] == (
        "Issue 01: modelin önerdiği yama"
    )
    assert FIX.reason in body
    assert "Model: sahte:1b." in body
    out = capsys.readouterr().out
    assert "--- a/library/fines.py" in out
    assert "Modelin gerekçesi: " + FIX.reason in out
    assert f"Yama {BRANCH} dalına commit edildi" in out


@pytest.mark.parametrize("reply", ["h", "", "hayır"])
def test_without_approval_the_repo_stays_untouched(
    book, monkeypatch, capsys, reply
):
    asked = answer(monkeypatch, reply)
    ollama = FakeOllama(SOLUTION)
    before = state(book)

    code = run(book, ollama)

    assert code == 0
    assert len(asked) == 1
    assert state(book) == before
    assert cli.NOT_COMMITTED in capsys.readouterr().out


def test_patch_from_a_later_attempt_is_the_one_offered(
    book, monkeypatch, capsys
):
    answer(monkeypatch, "e")
    ollama = FakeOllama(WRONG_OLD, SOLUTION)

    code = run(book, ollama)

    assert code == 0
    assert ollama.calls == 2
    out = capsys.readouterr().out
    assert "Deneme 1: yama uygulanamadı" in out
    assert "Deneme 2: testler geçti" in out
    assert state(book)["branches"] == ["main", BRANCH]


def test_unsolved_issue_is_never_offered(
    book, monkeypatch, capsys
):
    asked = answer(monkeypatch, "e")
    ollama = FakeOllama(WRONG_OLD, WRONG_OLD, WRONG_OLD)
    before = state(book)

    code = run(book, ollama)

    assert code == 1
    assert asked == []
    assert state(book) == before
    assert "çözülemedi (3 deneme)" in capsys.readouterr().out


def test_model_error_ends_without_a_question(
    book, monkeypatch, capsys
):
    asked = answer(monkeypatch, "e")
    ollama = FakeOllama(500)
    before = state(book)

    code = run(book, ollama)

    assert code == 2
    assert asked == []
    assert state(book) == before
    out = capsys.readouterr().out
    assert "Deneme 1: model yanıt vermedi" in out


def test_runner_error_is_shown_in_full(book, monkeypatch, capsys):
    asked = answer(monkeypatch, "e")
    message = "Konteyner başlatılamadı.\nAyrıntı: bellek yok."

    def broken_runner(work, targets):
        raise test_runner.RunnerError(message)

    code = run(book, FakeOllama(SOLUTION), broken_runner)

    assert code == 2
    assert asked == []
    assert message in capsys.readouterr().out


def test_uncommitted_changes_stop_before_the_model(
    book, monkeypatch, capsys
):
    asked = answer(monkeypatch, "e")
    path = book.project / FIXED_FILE
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text + "# not\n", encoding="utf-8", newline="\n"
    )
    ollama = FakeOllama(SOLUTION)

    code = run(book, ollama)

    assert code == 2
    assert ollama.calls == 0
    assert asked == []
    assert "commit edilmemiş" in capsys.readouterr().out


def test_existing_branch_stops_before_the_model(book, capsys):
    git(book.root, "branch", BRANCH)
    ollama = FakeOllama(SOLUTION)

    code = run(book, ollama)

    assert code == 2
    assert ollama.calls == 0
    assert f"{BRANCH} dalı zaten var" in capsys.readouterr().out


def test_missing_git_identity_stops_before_the_model(
    book, monkeypatch, capsys
):
    # git, adı boş bir kimlikle commit yapmaz.
    monkeypatch.delenv("GIT_COMMITTER_NAME", raising=False)
    git(book.root, "config", "user.name", "")
    ollama = FakeOllama(SOLUTION)

    code = run(book, ollama)

    assert code == 2
    assert ollama.calls == 0
    out = capsys.readouterr().out
    assert "tanımlı değil" in out
    assert "git config --global user.name" in out


def test_missing_issue_file_stops_before_the_model(book, capsys):
    ollama = FakeOllama(SOLUTION)
    missing = book.root / "issue-99.md"

    code = run(book, ollama, issue=missing)

    assert code == 2
    assert ollama.calls == 0
    assert "issue-99.md bulunamadı" in capsys.readouterr().out


def test_docker_is_checked_before_the_model(
    book, monkeypatch, capsys
):
    def no_docker():
        raise test_runner.RunnerError("Docker çalışmıyor.")

    monkeypatch.setattr(cli, "check_engine", no_docker)
    ollama = FakeOllama(SOLUTION)

    code = run(book, ollama, cli.run_tests)

    assert code == 2
    assert ollama.calls == 0
    assert "Docker çalışmıyor." in capsys.readouterr().out


def test_failed_commit_is_reported_and_leaves_no_branch(
    book, monkeypatch, capsys
):
    monkeypatch.delenv("GIT_AUTHOR_NAME", raising=False)
    monkeypatch.delenv("GIT_COMMITTER_NAME", raising=False)

    def read(prompt):
        # Ön koşullar tutuyordu; kimlik, soru sorulurken
        # bozuldu. git, adı boş bir yazarla commit yapmaz.
        git(book.root, "config", "user.name", "")
        return "e"

    monkeypatch.setattr("builtins.input", read)
    before = state(book)

    code = run(book, FakeOllama(SOLUTION))

    assert code == 2
    assert state(book) == before
    out = capsys.readouterr().out
    assert "Commit yapılamadı" in out
    assert cli.NOT_COMMITTED in out


def test_describe_puts_the_outcome_in_the_readers_words():
    attempt = Attempt(
        2, PATCH_ERROR, "Eski metin bulunamadı.\nİkinci satır",
        model_seconds=41.4,
    )

    assert cli.describe(attempt) == (
        "Deneme 2: yama uygulanamadı (model 41 sn)\n"
        "  Eski metin bulunamadı."
    )


def test_describe_leaves_the_test_output_out():
    attempt = Attempt(
        1, TESTS_FAILED, "E   assert 1 == 0\n1 failed",
        model_seconds=30.0, test_seconds=2.4,
    )

    assert cli.describe(attempt) == (
        "Deneme 1: testler geçmedi (model 30 sn, test 2 sn)"
    )


def test_main_checks_the_folder_before_calling_the_model(
    tmp_path, monkeypatch, capsys
):
    # Geçici klasörün üstünde bir depo olsa bile oraya bakılmaz.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    plain = tmp_path / "plain"
    plain.mkdir()
    log = tmp_path / "run.jsonl"

    code = cli.main([
        str(plain), str(ISSUE_01), "--runner", "local",
        "--log", str(log),
    ])

    assert code == 2
    assert "git deposunda değil" in capsys.readouterr().out
    assert not log.exists()
