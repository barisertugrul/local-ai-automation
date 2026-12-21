"""Çalışma kayıtlarından model karşılaştırma tablosu üretir.

GitHub Actions'ta ölçüm bitince job summary'ye yazılır.
"""

from collections import defaultdict
from pathlib import Path

from patcher.run_log import read_log

SOLVED = "tests_passed"
NOT_TESTED = "not_tested"


def summarize(records: list[dict]) -> list[dict]:
    """Kayıtları model başına özetler."""
    by_model = defaultdict(list)
    for record in sorted(records, key=lambda r: r["time"]):
        by_model[record["model"]].append(record)

    rows = []
    for model, items in by_model.items():
        issues = defaultdict(list)
        for record in items:
            issues[record["issue"]].append(record)
        tested = all(r["outcome"] != NOT_TESTED for r in items)
        solved = sum(
            any(r["outcome"] == SOLVED for r in group)
            for group in issues.values()
        )
        seconds = [
            sum(
                (r["model_seconds"] or 0)
                + (r["test_seconds"] or 0)
                for r in group
            )
            for group in issues.values()
        ]
        rows.append({
            "model": model,
            "issues": len(issues),
            "solved": solved if tested else None,
            "attempts": len(items) / len(issues),
            "seconds": sum(seconds) / len(seconds),
            "load": items[0]["load_seconds"],
            "model_gb": _max(items, "model_gb"),
            "free_gb": _min(items, "free_gb_after"),
        })
    return rows


def to_markdown(rows: list[dict], title: str) -> str:
    lines = [
        f"### {title}",
        "",
        "| Model | Çözülen | Ort. deneme | Issue başına süre"
        " | İlk yükleme | Model belleği | En az boş bellek |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        solved = (
            "-" if row["solved"] is None
            else f"{row['solved']}/{row['issues']}"
        )
        load = (
            "-" if row["load"] is None
            else f"{row['load']:.1f} sn"
        )
        lines.append(
            f"| {row['model']} | {solved} "
            f"| {row['attempts']:.1f} "
            f"| {row['seconds']:.1f} sn | {load} "
            f"| {_gb(row['model_gb'])} | {_gb(row['free_gb'])} |"
        )
    return "\n".join(lines) + "\n"


def _values(items: list[dict], key: str) -> list[float]:
    return [r[key] for r in items if r.get(key) is not None]


def _max(items: list[dict], key: str) -> float | None:
    values = _values(items, key)
    return max(values) if values else None


def _min(items: list[dict], key: str) -> float | None:
    values = _values(items, key)
    return min(values) if values else None


def _gb(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f} GB"


def main() -> int:
    import argparse
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Çalışma kayıtlarını özetler."
    )
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--title", default="Ölçüm")
    args = parser.parse_args()
    records = []
    for path in args.logs:
        records += read_log(path)
    if not records:
        print("Kayıt yok.")
        return 1
    print(to_markdown(summarize(records), args.title))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
