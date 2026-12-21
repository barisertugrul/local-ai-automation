from patcher.summary import summarize, to_markdown


def record(issue, attempt, outcome, load=None):
    return {
        "time": f"2026-12-21T10:{issue:02d}:{attempt:02d}+00:00",
        "model": "sahte:1b",
        "issue": issue,
        "attempt": attempt,
        "outcome": outcome,
        "model_seconds": 10.0,
        "test_seconds": 2.0,
        "load_seconds": load,
        "model_gb": 2.5,
        "free_gb_after": 4.0 - attempt,
    }


def test_summary_counts_solved_issues_and_attempts():
    records = [
        record(1, 1, "patch_error", load=4.0),
        record(1, 2, "tests_passed"),
        record(2, 1, "tests_failed"),
        record(2, 2, "tests_failed"),
        record(2, 3, "tests_failed"),
    ]
    [row] = summarize(records)
    assert row["solved"] == 1
    assert row["issues"] == 2
    assert row["attempts"] == 2.5
    assert row["seconds"] == 30.0
    assert row["load"] == 4.0
    table = to_markdown([row], "Linux")
    assert row["model_gb"] == 2.5
    assert row["free_gb"] == 1.0
    assert (
        "| sahte:1b | 1/2 | 2.5 | 30.0 sn | 4.0 sn "
        "| 2.5 GB | 1.0 GB |"
    ) in table


def test_response_only_runs_have_no_solved_count():
    records = [record(1, 1, "not_tested", load=3.0)]
    [row] = summarize(records)
    assert row["solved"] is None
    assert "| sahte:1b | - |" in to_markdown([row], "Windows")
