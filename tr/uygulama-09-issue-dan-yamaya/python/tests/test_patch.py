import json
from pathlib import Path

import pytest

from patcher.patch import (
    PatchError,
    PatchProposal,
    apply_patch,
    copy_repo,
)

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SAMPLE = SAMPLE_ROOT / "depo"
SOLUTIONS = json.loads(
    (SAMPLE_ROOT / "solutions.json").read_text(encoding="utf-8")
)


@pytest.fixture
def repo(tmp_path):
    return copy_repo(SAMPLE, tmp_path / "repo")


def proposal(**changes):
    base = {
        "file": "library/fines.py",
        "old": "    return diff + 1",
        "new": "    return diff",
    }
    return PatchProposal(**{**base, **changes})


@pytest.mark.parametrize(
    "fix", SOLUTIONS, ids=lambda fix: f"issue-{fix['issue']:02}"
)
def test_reference_solutions_apply(repo, fix):
    patch = PatchProposal(fix["file"], fix["old"], fix["new"])
    diff = apply_patch(repo, patch)
    assert diff.startswith(f"--- a/{fix['file']}")
    text = (repo / fix["file"]).read_text(encoding="utf-8")
    assert fix["new"] in text


def test_original_repo_is_not_changed(repo):
    original = (SAMPLE / "library/fines.py").read_bytes()
    apply_patch(repo, proposal())
    assert (SAMPLE / "library/fines.py").read_bytes() == original


def test_windows_style_path_is_accepted(repo):
    apply_patch(repo, proposal(file="library\\fines.py"))


def test_windows_line_endings_are_kept(repo):
    path = repo / "library/fines.py"
    text = path.read_text(encoding="utf-8")
    path.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    apply_patch(repo, proposal())
    assert b"    return diff\r\n" in path.read_bytes()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"file": "tests/core/test_core.py"}, "Test dosyaları"),
        ({"file": "../verify.py"}, "depo dışını"),
        ({"file": "/etc/passwd"}, "geçersiz"),
        ({"file": "C:/Windows/x.py"}, "depo dışını"),
        ({"file": "pyproject.toml"}, "Python dosyası değil"),
        ({"file": "library/yok.py"}, "depoda yok"),
        ({"old": ""}, "boş olamaz"),
        ({"new": "    return diff + 1"}, "aynı"),
        ({"old": "return diff - 1"}, "bulunamadı"),
        ({"old": "return"}, "kez"),
    ],
)
def test_invalid_proposals_are_refused(repo, changes, message):
    with pytest.raises(PatchError, match=message):
        apply_patch(repo, proposal(**changes))
