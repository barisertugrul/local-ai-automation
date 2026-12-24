import json
from pathlib import Path

import pytest

from patcher.patch import (
    EXACT,
    INDENT,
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
    applied = apply_patch(repo, patch)
    assert applied.match == EXACT
    assert applied.diff.startswith(f"--- a/{fix['file']}")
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


# Windows'taki 2b ölçümünde modelin verdiği girintisi bozuk metin
BROKEN_OLD = (
    "diff = (returned_on - due_on).days\n"
    "if diff < 0:\n"
    "        return 0\n"
    "return diff + 1"
)
BROKEN_NEW = (
    "diff = (returned_on - due_on).days\n"
    "if diff < 0:\n"
    "        return 0\n"
    "return diff"
)


def test_broken_indent_is_matched_and_fixed(repo):
    patch = proposal(old=BROKEN_OLD, new=BROKEN_NEW)
    applied = apply_patch(repo, patch)
    assert applied.match == INDENT
    text = (repo / "library/fines.py").read_text(encoding="utf-8")
    assert "    if diff < 0:\n        return 0\n" in text
    assert "    return diff\n" in text
    assert "return diff + 1" not in text


def test_longer_new_text_is_shifted(repo):
    patch = proposal(
        old="return diff + 1",
        new="if diff == 0:\n    return 0\nreturn diff",
    )
    applied = apply_patch(repo, patch)
    assert applied.match == INDENT
    text = (repo / "library/fines.py").read_text(encoding="utf-8")
    assert (
        "    if diff == 0:\n        return 0\n    return diff\n"
        in text
    )


def test_indent_only_change_is_refused(repo):
    with pytest.raises(PatchError, match="aynı"):
        apply_patch(repo, proposal(new="return diff + 1"))


def test_repeated_lines_are_refused_without_indent(repo):
    with pytest.raises(PatchError, match="2 kez"):
        apply_patch(repo, proposal(old="  return 0", new="x"))


def test_crlf_file_is_matched_without_indent(repo):
    path = repo / "library/fines.py"
    text = path.read_text(encoding="utf-8")
    path.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    patch = proposal(old=BROKEN_OLD, new=BROKEN_NEW)
    applied = apply_patch(repo, patch)
    assert applied.match == INDENT
    assert b"\r\n    return diff\r\n" in path.read_bytes()


def test_part_of_line_with_one_line_new_is_exact(repo):
    patch = proposal(old="diff + 1", new="diff")
    assert apply_patch(repo, patch).match == EXACT


# Linux'taki 2b ölçümünde modelin verdiği metin: fonksiyonlar
# arasındaki iki boş satır teke inmiş, belge metninin son iki
# satırı girintisini yitirmiş.
SKIPPED_OLD = (
    "def days_late(due_on: date, returned_on: date) -> int:\n"
    '    """Son teslim gününden sonra geçen gün sayısını '
    'verir."""\n'
    "    diff = (returned_on - due_on).days\n"
    "    if diff < 0:\n"
    "        return 0\n"
    "    return diff + 1\n"
    "\n"
    "def calculate_fine(days: int) -> int:\n"
    '    """Gecikme gününe göre cezayı hesaplar.\n'
    "\n"
    "Ceza, tavan tutarı aşmaz.\n"
    '"""\n'
    "    if days <= 0:\n"
    "        return 0\n"
    "    return max(days * DAILY_FINE, FINE_CAP)"
)
SKIPPED_NEW = SKIPPED_OLD.replace("diff + 1", "diff")


def test_skipped_blank_lines_are_matched(repo):
    path = repo / "library/fines.py"
    before = path.read_text(encoding="utf-8")
    patch = proposal(old=SKIPPED_OLD, new=SKIPPED_NEW)
    applied = apply_patch(repo, patch)
    assert applied.match == INDENT
    after = path.read_text(encoding="utf-8")
    assert after == before.replace("diff + 1", "diff")


def test_blank_line_only_change_is_refused(repo):
    with pytest.raises(PatchError, match="aynı"):
        apply_patch(
            repo,
            proposal(
                old="    return 0\n    return diff + 1",
                new="    return 0\n\n    return diff + 1",
            ),
        )
