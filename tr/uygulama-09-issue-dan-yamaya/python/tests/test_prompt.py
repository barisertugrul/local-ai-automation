from pathlib import Path

from patcher.prompt import build_messages
from patcher.settings import Settings

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SAMPLE = SAMPLE_ROOT / "depo"
ISSUE = (SAMPLE_ROOT / "issues" / "issue-01.md").read_text(
    encoding="utf-8"
)


def test_prompt_has_rules_issue_and_whole_files():
    settings = Settings(model="x", context_chars=100_000)
    messages, files = build_messages(SAMPLE, ISSUE, settings)

    system, user = messages
    assert system["role"] == "system"
    assert "tests/ altındaki" in system["content"]
    assert "harfi harfine" in system["content"]
    assert len(files) == 2
    assert files[0] == "library/fines.py"
    assert ISSUE.strip() in user["content"]
    whole = (SAMPLE / files[0]).read_text(encoding="utf-8")
    assert whole.rstrip() in user["content"]
    assert f"### {files[0]}" in user["content"]


def test_prompt_has_no_line_numbers():
    settings = Settings(model="x")
    messages, files = build_messages(SAMPLE, ISSUE, settings)
    user = messages[1]["content"]
    first_line = (SAMPLE / files[0]).read_text(
        encoding="utf-8"
    ).splitlines()[0]
    assert f"1: {first_line}" not in user
    assert f"1 | {first_line}" not in user


def test_next_file_is_dropped_over_the_limit():
    settings = Settings(model="x", context_chars=10)
    messages, files = build_messages(SAMPLE, ISSUE, settings)
    assert files == ["library/fines.py"]
    assert "### library/fines.py" in messages[1]["content"]
