"""Onay adımının testleri için geçici git depoları kurar.

Testler kitabın deposunda git çalıştırmaz; her test kendi
geçici deposunu kullanır.
"""

import os
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

from patcher.patch import PatchProposal, apply_patch, copy_repo

SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "ornek-veri"
SAMPLE = SAMPLE_ROOT / "depo"
ISSUE_01 = SAMPLE_ROOT / "issues" / "issue-01.md"
FIX = PatchProposal(
    file="library/fines.py",
    old="    return diff + 1",
    new="    return diff",
    reason="Son teslim günü gecikmeye dahil edilmemeli.",
)
# Projenin test deposundaki yeri ve issue 01'in dalı
PREFIX = "tr/app/depo/"
BRANCH = "patch/issue-01"
FIXED_FILE = "library/fines.py"
# Test deposunun ayarları: yazar belli, satır sonu çevirisi
# ve imzalama kapalı.
CONFIG = (
    "[user]\n"
    "\tname = Deneme Okur\n"
    "\temail = okur@example.com\n"
    "[core]\n"
    "\tautocrlf = false\n"
    "[commit]\n"
    "\tgpgsign = false\n"
)


class Book(NamedTuple):
    """Kitabın deposu gibi: proje bir alt klasörde durur."""

    root: Path
    project: Path


def git(cwd: Path, *args: str) -> str:
    """Test deposunda git çalıştırır; hata testi düşürür."""
    env = {
        name: value for name, value in os.environ.items()
        if not name.startswith("GIT_")
    }
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True,
        text=True, encoding="utf-8",
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def make_repo(root: Path, project: Path) -> Book:
    """Örnek projeyi içeren, tek commit'li bir depo kurar."""
    ignore = shutil.ignore_patterns(
        ".venv", "__pycache__", ".pytest_cache"
    )
    shutil.copytree(SAMPLE, project, ignore=ignore)
    (root / "README.md").write_text(
        "Deneme deposu\n", encoding="utf-8", newline="\n"
    )
    git(root, "init", "--quiet", "--initial-branch=main")
    # Ayarlar tek seferde yazılır; her git çağrısı Windows'ta
    # yavaştır.
    config = root / ".git" / "config"
    with config.open(
        "a", encoding="utf-8", newline="\n"
    ) as file:
        file.write(CONFIG)
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "İlk commit")
    return Book(root, project)


def make_book(tmp_path: Path) -> Book:
    root = tmp_path / "book"
    return make_repo(root, root / "tr" / "app" / "depo")


def loop_diff(project: Path, tmp_path: Path) -> str:
    """Döngünün yaptığı gibi: yama kopyaya uygulanır."""
    work = copy_repo(project, tmp_path / "work")
    return apply_patch(work, FIX).diff


def state(book: Book) -> dict:
    """Deponun, onay adımının değiştirebileceği her yeri."""
    root = book.root
    branches = git(root, "branch", "--format=%(refname:short)")
    trees = git(root, "worktree", "list")
    # İki satır: son commit ve bulunulan dalın adı
    names = git(root, "rev-parse", "HEAD", "--abbrev-ref", "HEAD")
    head, current = names.splitlines()
    return {
        "head": head,
        "current": current,
        "branches": branches.splitlines(),
        "status": git(root, "status", "--porcelain"),
        "trees": len(trees.splitlines()),
        "file": (book.project / FIXED_FILE).read_bytes(),
    }
