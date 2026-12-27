from pathlib import Path

from patcher.prompt import (
    CLASSES_TITLE,
    build_messages,
    file_block,
)
from patcher.settings import Settings

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SAMPLE = SAMPLE_ROOT / "depo"
ISSUE = (SAMPLE_ROOT / "issues" / "issue-01.md").read_text(
    encoding="utf-8"
)
# stock.py, Book sınıfını models.py dosyasından içe aktarır.
ISSUE_04 = (SAMPLE_ROOT / "issues" / "issue-04.md").read_text(
    encoding="utf-8"
)

SERVICE = '''\
from .models import Item


def price_report(item: Item) -> str:
    """Fiyat raporu yazar."""
    return item.name
'''
MODELS = '''\
from dataclasses import dataclass


@dataclass
class Item:
    name: str
    price: int


class Other:
    pass
'''
LABEL = '''

def price_label(item: Item) -> str:
    """Fiyat etiketi yazar."""
    return str(item.price)
'''


def write_repo(root: Path, files: dict[str, str]) -> Path:
    """Verilen dosyalarla küçük bir depo oluşturur."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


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


def test_prompt_has_the_classes_the_files_import():
    settings = Settings(model="x")
    messages, files = build_messages(SAMPLE, ISSUE_04, settings)
    # models.py aramada çıkmaz; dosya listesine de girmez.
    assert files == [
        "library/stock.py", "library/reservations.py",
    ]
    classes = messages[1]["content"].split(CLASSES_TITLE)[1]
    assert "### library/models.py" in classes
    assert "@dataclass\nclass Book:" in classes
    assert "total: int" in classes
    assert "class Member" not in classes
    assert "class Loan" not in classes


def test_no_class_part_without_imported_classes():
    settings = Settings(model="x")
    messages, _ = build_messages(SAMPLE, ISSUE, settings)
    assert CLASSES_TITLE not in messages[1]["content"]


def test_classes_count_toward_the_limit():
    _, files = build_messages(SAMPLE, ISSUE_04, Settings(model="x"))
    # Sınır iki dosyaya tam yeter; sınıf tanımı sığmaz.
    room = sum(len(file_block(SAMPLE, file)) for file in files)
    settings = Settings(model="x", context_chars=room)
    messages, limited = build_messages(SAMPLE, ISSUE_04, settings)
    assert limited == files
    assert CLASSES_TITLE not in messages[1]["content"]


def test_relative_import_gives_only_the_imported_class(tmp_path):
    repo = write_repo(tmp_path, {
        "shop/service.py": SERVICE,
        "shop/models.py": MODELS,
    })
    messages, files = build_messages(
        repo, "fiyat raporu", Settings(model="x")
    )
    assert files == ["shop/service.py"]
    classes = messages[1]["content"].split(CLASSES_TITLE)[1]
    assert "### shop/models.py" in classes
    assert "@dataclass\nclass Item:" in classes
    assert "class Other" not in classes


def test_class_in_a_whole_file_is_not_repeated(tmp_path):
    repo = write_repo(tmp_path, {
        "shop/service.py": SERVICE,
        "shop/models.py": MODELS + LABEL,
    })
    messages, files = build_messages(
        repo, "fiyat raporu", Settings(model="x")
    )
    assert sorted(files) == ["shop/models.py", "shop/service.py"]
    assert CLASSES_TITLE not in messages[1]["content"]


def test_classes_under_tests_are_not_shown(tmp_path):
    service = SERVICE.replace(".models", "tests.helpers")
    repo = write_repo(tmp_path, {
        "shop/service.py": service,
        "tests/helpers.py": MODELS,
    })
    messages, files = build_messages(
        repo, "fiyat raporu", Settings(model="x")
    )
    assert files == ["shop/service.py"]
    assert CLASSES_TITLE not in messages[1]["content"]


def test_import_above_the_repo_is_ignored(tmp_path):
    repo = write_repo(tmp_path, {
        "service.py": SERVICE.replace(".models", "...models"),
        "models.py": MODELS,
    })
    messages, files = build_messages(
        repo, "fiyat raporu", Settings(model="x")
    )
    assert files == ["service.py"]
    assert CLASSES_TITLE not in messages[1]["content"]
