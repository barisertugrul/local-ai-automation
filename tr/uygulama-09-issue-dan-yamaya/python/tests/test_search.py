import json
from pathlib import Path

import pytest

from patcher.search import (
    rank_files,
    search,
    split_identifier,
    to_words,
)

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SAMPLE = SAMPLE_ROOT / "depo"
SOLUTIONS = json.loads(
    (SAMPLE_ROOT / "solutions.json").read_text(encoding="utf-8")
)


def test_turkish_capitals_are_lowered_correctly():
    assert to_words("IŞIK İPEK") == ["ışık", "ipek"]


def test_identifiers_are_split():
    assert split_identifier("take_from_shelf") == "take from shelf"
    assert split_identifier("LoanLedger") == "Loan Ledger"


def test_words_are_stemmed_and_filler_removed():
    assert to_words("Gecikme cezası ve teslim") == [
        "gecik", "cezas", "tesli",
    ]


def test_tests_are_not_searched():
    hits = search(SAMPLE, "gecikme ceza teslim", limit=20)
    assert all(not hit.file.startswith("tests/") for hit in hits)


@pytest.mark.parametrize(
    "fix", SOLUTIONS, ids=lambda fix: f"issue-{fix['issue']:02}"
)
def test_issue_finds_the_buggy_file_first(fix):
    issue = SAMPLE_ROOT / "issues" / f"issue-{fix['issue']:02}.md"
    query = issue.read_text(encoding="utf-8")
    files = rank_files(search(SAMPLE, query, limit=10))
    assert files[0] == fix["file"]
