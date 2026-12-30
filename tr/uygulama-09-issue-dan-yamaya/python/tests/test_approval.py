import shutil

import pytest
from git_helpers import (
    BRANCH,
    FIX,
    FIXED_FILE,
    PREFIX,
    git,
    loop_diff,
    make_book,
    make_repo,
    state,
)

from patcher import approval

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git kurulu değil"
)


@pytest.fixture
def book(tmp_path):
    return make_book(tmp_path)


def edit(path, change) -> None:
    """Dosyayı satır sonlarını bozmadan değiştirir."""
    text = path.read_text(encoding="utf-8")
    path.write_text(change(text), encoding="utf-8", newline="\n")


def test_branch_name_pads_the_issue_number():
    assert approval.branch_name(7) == "patch/issue-07"
    assert approval.branch_name(10) == "patch/issue-10"


def test_commit_message_has_issue_reason_and_model():
    message = approval.commit_message(7, "deneme:1b", " Neden.\n")

    assert message.splitlines() == [
        "Issue 07: modelin önerdiği yama",
        "",
        "Neden.",
        "",
        "Model: deneme:1b. Testler geçti, yama onaylandı.",
    ]


def test_commit_message_without_a_reason():
    message = approval.commit_message(7, "deneme:1b", "  ")

    assert message.splitlines() == [
        "Issue 07: modelin önerdiği yama",
        "",
        "Model: deneme:1b. Testler geçti, yama onaylandı.",
    ]


@pytest.mark.parametrize("answer, expected", [
    ("e", True),
    ("E", True),
    ("evet", True),
    (" Evet ", True),
    ("", False),  # yalnızca Enter: varsayılan hayır
    ("h", False),
    ("hayır", False),
    ("y", False),
    ("evett", False),
])
def test_only_a_clear_yes_approves(answer, expected):
    shown = []

    result = approval.ask(
        "fark", "neden", lambda _: answer, shown.append
    )

    assert result is expected


def test_ask_shows_the_diff_and_the_reason():
    shown, prompts = [], []

    def read(prompt):
        prompts.append(prompt)
        return "h"

    approval.ask(
        "--- a/x.py\n+++ b/x.py\n", "Gerekçe.", read, shown.append
    )

    text = "\n".join(shown)
    assert "--- a/x.py\n+++ b/x.py" in text
    assert "Modelin gerekçesi: Gerekçe." in text
    assert prompts == [approval.QUESTION]


def test_no_answer_means_no():
    def read(prompt):
        raise EOFError

    assert approval.ask("fark", "", read, lambda _: None) is False


def test_prepare_finds_the_root_and_names_the_branch(book):
    target = approval.prepare(book.project, 1)

    assert target.root.samefile(book.root)
    assert target.prefix == PREFIX
    assert target.branch == BRANCH


def test_prepare_when_the_project_is_the_repo_root(tmp_path):
    root = tmp_path / "solo"
    make_repo(root, root)

    target = approval.prepare(root, 1)

    assert target.root.samefile(root)
    assert target.prefix == ""


def test_prepare_rejects_a_missing_folder(tmp_path):
    with pytest.raises(approval.ApprovalError, match="bulunamadı"):
        approval.prepare(tmp_path / "yok", 1)


def test_prepare_rejects_a_folder_outside_git(
    tmp_path, monkeypatch
):
    # Geçici klasörün üstünde bir depo olsa bile oraya bakılmaz.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    plain = tmp_path / "plain"
    plain.mkdir()

    with pytest.raises(
        approval.ApprovalError, match="git deposunda değil"
    ):
        approval.prepare(plain, 1)


def test_prepare_rejects_a_repo_without_commits(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    git(root, "init", "--quiet")

    with pytest.raises(approval.ApprovalError, match="commit yok"):
        approval.prepare(root, 1)


def test_prepare_rejects_uncommitted_changes(book):
    edit(book.project / FIXED_FILE, lambda text: text + "# not\n")

    with pytest.raises(
        approval.ApprovalError, match="commit edilmemiş"
    ):
        approval.prepare(book.project, 1)


def test_prepare_rejects_untracked_files(book):
    extra = book.project / "library" / "extra.py"
    extra.write_text("X = 1\n", encoding="utf-8")

    with pytest.raises(
        approval.ApprovalError, match="commit edilmemiş"
    ):
        approval.prepare(book.project, 1)


def test_prepare_allows_changes_outside_the_project(book):
    edit(book.root / "README.md", lambda text: "Yarım iş\n")
    (book.root / "notlar.txt").write_text("not\n", encoding="utf-8")

    target = approval.prepare(book.project, 1)

    assert target.branch == BRANCH


def test_prepare_rejects_an_existing_branch(book):
    git(book.root, "branch", BRANCH)

    with pytest.raises(approval.ApprovalError, match="zaten var"):
        approval.prepare(book.project, 1)


def test_prepare_rejects_a_missing_git_identity(
    book, monkeypatch
):
    # git, adı boş bir kimlikle commit yapmaz.
    monkeypatch.delenv("GIT_COMMITTER_NAME", raising=False)
    git(book.root, "config", "user.name", "")

    with pytest.raises(
        approval.ApprovalError, match="tanımlı değil"
    ):
        approval.prepare(book.project, 1)


def test_prepare_ignores_variables_that_redirect_git(
    book, tmp_path, monkeypatch
):
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "--quiet")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))

    target = approval.prepare(book.project, 1)

    assert target.root.samefile(book.root)


def test_patch_is_committed_to_a_new_branch(book, tmp_path):
    diff = loop_diff(book.project, tmp_path)
    before = state(book)
    target = approval.prepare(book.project, 1)

    commit = approval.commit_patch(target, FIX, diff, "Deneme")

    after = state(book)
    assert after["branches"] == ["main", BRANCH]
    # Yeni dal dışında hiçbir şey değişmedi: bulunulan dal,
    # son commit, çalışma klasörü, geçici kopya sayısı.
    assert dict(after, branches=["main"]) == before
    root = book.root
    assert git(root, "rev-parse", "--short", BRANCH) == commit
    assert git(root, "rev-parse", BRANCH + "~1") == before["head"]
    changed = git(root, "diff", "--name-only", "main", BRANCH)
    assert changed == PREFIX + FIXED_FILE
    fixed = git(root, "show", f"{BRANCH}:{PREFIX}{FIXED_FILE}")
    assert "    return diff\n" in fixed
    assert "return diff + 1" not in fixed
    subject = git(root, "log", "-1", "--format=%s", BRANCH)
    assert subject == "Deneme"


def test_changes_outside_the_project_stay_as_they_are(
    book, tmp_path
):
    edit(book.root / "README.md", lambda text: "Yarım iş\n")
    diff = loop_diff(book.project, tmp_path)
    target = approval.prepare(book.project, 1)

    approval.commit_patch(target, FIX, diff, "Deneme")

    readme = (book.root / "README.md").read_bytes()
    assert readme == b"Yar\xc4\xb1m i\xc5\x9f\n"
    assert git(book.root, "status", "--porcelain") == "M README.md"
    changed = git(book.root, "diff", "--name-only", "main", BRANCH)
    assert changed == PREFIX + FIXED_FILE


def test_patch_is_committed_when_the_project_is_the_root(
    tmp_path,
):
    root = tmp_path / "solo"
    make_repo(root, root)
    diff = loop_diff(root, tmp_path)
    target = approval.prepare(root, 1)

    approval.commit_patch(target, FIX, diff, "Deneme")

    changed = git(root, "diff", "--name-only", "main", BRANCH)
    assert changed == FIXED_FILE


def test_patch_is_committed_when_git_converts_line_endings(
    tmp_path,
):
    # Windows kurulumlarında yaygın ayar: dosyalar çalışma
    # klasörüne CRLF ile çıkar, depoda LF ile durur.
    root = tmp_path / "crlf"
    make_repo(root, root)
    git(root, "config", "core.autocrlf", "true")
    git(root, "rm", "--cached", "-r", "--quiet", ".")
    git(root, "reset", "--hard", "--quiet")
    assert b"\r\n" in (root / FIXED_FILE).read_bytes()
    diff = loop_diff(root, tmp_path)
    target = approval.prepare(root, 1)

    approval.commit_patch(target, FIX, diff, "Deneme")

    # Satır sonları commit'e sızsaydı bütün satırlar değişirdi.
    stat = git(root, "diff", "--numstat", "main", BRANCH)
    assert stat == f"1\t1\t{FIXED_FILE}"


def test_patch_that_no_longer_applies_leaves_no_branch(
    book, tmp_path
):
    diff = loop_diff(book.project, tmp_path)
    target = approval.prepare(book.project, 1)
    # Testlerden sonra hata elle düzeltilip commit edildi.
    edit(
        book.project / FIXED_FILE,
        lambda text: text.replace("diff + 1", "diff"),
    )
    git(book.root, "commit", "--quiet", "-am", "Elle düzeltme")
    before = state(book)

    with pytest.raises(
        approval.ApprovalError, match="uygulanamadı"
    ):
        approval.commit_patch(target, FIX, diff, "Deneme")

    assert state(book) == before


def test_change_that_differs_from_the_tested_one_is_refused(
    book, tmp_path
):
    diff = loop_diff(book.project, tmp_path)
    target = approval.prepare(book.project, 1)
    # Testlerden sonra dosyanın başına satır eklendi: yama hâlâ
    # uygulanır ama fark artık test edilen fark değildir.
    edit(book.project / FIXED_FILE, lambda text: "# yeni\n" + text)
    git(book.root, "commit", "--quiet", "-am", "Araya giren iş")
    before = state(book)

    with pytest.raises(approval.ApprovalError, match="aynı değil"):
        approval.commit_patch(target, FIX, diff, "Deneme")

    assert state(book) == before


def test_failed_commit_leaves_no_branch(
    book, tmp_path, monkeypatch
):
    diff = loop_diff(book.project, tmp_path)
    target = approval.prepare(book.project, 1)
    # git, adı boş bir yazarla commit yapmaz.
    monkeypatch.delenv("GIT_AUTHOR_NAME", raising=False)
    monkeypatch.delenv("GIT_COMMITTER_NAME", raising=False)
    git(book.root, "config", "user.name", "")
    before = state(book)

    with pytest.raises(
        approval.ApprovalError, match="Commit yapılamadı"
    ):
        approval.commit_patch(target, FIX, diff, "Deneme")

    assert state(book) == before


def test_branch_that_appeared_meanwhile_is_kept(book, tmp_path):
    diff = loop_diff(book.project, tmp_path)
    target = approval.prepare(book.project, 1)
    # Model çalışırken aynı adla bir dal açıldı.
    git(book.root, "branch", BRANCH)
    before = state(book)
    tip = git(book.root, "rev-parse", BRANCH)

    with pytest.raises(approval.ApprovalError, match="zaten var"):
        approval.commit_patch(target, FIX, diff, "Deneme")

    assert state(book) == before
    # Dal silinmedi, başka bir commit'e de taşınmadı.
    assert git(book.root, "rev-parse", BRANCH) == tip


def test_branch_that_cannot_be_created_is_reported(
    book, tmp_path
):
    diff = loop_diff(book.project, tmp_path)
    target = approval.prepare(book.project, 1)
    # git, içinde boşluk olan bir dal adını kabul etmez.
    target.branch = "patch/issue 01"
    before = state(book)

    with pytest.raises(
        approval.ApprovalError, match="oluşturulamadı"
    ):
        approval.commit_patch(target, FIX, diff, "Deneme")

    assert state(book) == before
