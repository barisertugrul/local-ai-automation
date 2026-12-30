"""Onay adımı: farkı gösterir, onay ister, yamayı commit eder.

Testleri geçen yama kendiliğinden uygulanmaz. Fark ve modelin
gerekçesi gösterilir; onay gelirse yama yeni bir dala commit
edilir. Uzak depoya hiçbir şey gönderilmez.

Commit, deponun geçici bir çalışma kopyasında (git worktree)
yapılır; dal en son, commit hazır olunca oluşturulur. Çalışma
klasörünüz ve bulunduğunuz dal değişmez. Onay verilmezse ya da
bir adım başarısız olursa geriye yeni bir dal ya da değişmiş
bir dosya kalmaz.
"""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from patcher.patch import PatchError, PatchProposal, apply_patch

# Onay sayılan yanıtlar; başka her yanıt "hayır" demektir.
YES = ("e", "evet")
QUESTION = "Bu yama yeni bir dala commit edilsin mi? [e/H] "
# Bu değişkenler git'i başka bir depoya yönlendirir. Depo
# yalnızca verilen klasörden bulunmalıdır.
REDIRECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
NO_IDENTITY = (
    "Git'te adınız ya da e-posta adresiniz tanımlı değil; "
    "commit için ikisi de gerekir. Tanımlamak için:\n"
    '  git config --global user.name "Adınız Soyadınız"\n'
    '  git config --global user.email "adresiniz@example.com"'
)


class ApprovalError(Exception):
    """Yama commit edilemedi; mesaj kullanıcıya gösterilir."""


class GitError(Exception):
    """Bir git komutu hata koduyla bitti."""


@dataclass
class Target:
    """Yamanın commit edileceği yer."""

    root: Path   # git deposunun kökü
    prefix: str  # projenin kök içindeki yolu; kökteyse boş
    branch: str  # yamanın commit edileceği yeni dal


def branch_name(issue: int) -> str:
    """Issue numarasından dal adını üretir: patch/issue-07."""
    return f"patch/issue-{issue:02d}"


def commit_message(issue: int, model: str, reason: str) -> str:
    """Commit mesajını kurar: başlık, gerekçe, model."""
    lines = [f"Issue {issue:02d}: modelin önerdiği yama", ""]
    if reason.strip():
        lines += [reason.strip(), ""]
    lines.append(
        f"Model: {model}. Testler geçti, yama onaylandı."
    )
    return "\n".join(lines)


def prepare(repo: Path, issue: int) -> Target:
    """Commit'in ön koşullarını denetler.

    Model çağrılmadan önce çalışır; koşullar tutmuyorsa
    dakikalar süren döngü boşuna beklenmez.
    """
    if not repo.is_dir():
        raise ApprovalError(f"{repo} klasörü bulunamadı.")
    try:
        root = Path(_git(repo, "rev-parse", "--show-toplevel"))
    except GitError:
        raise ApprovalError(
            f"{repo} bir git deposunda değil. Onay adımı yamayı "
            "ayrı bir dala commit eder; bunun için depo git ile "
            "klonlanmış olmalı. Yalnızca döngüyü çalıştırmak "
            "için: python -m patcher.attempt"
        ) from None
    prefix = _git(repo, "rev-parse", "--show-prefix")
    try:
        _git(repo, "rev-parse", "--verify", "--quiet", "HEAD")
    except GitError:
        raise ApprovalError(
            "Depoda henüz commit yok. Önce dosyaları commit "
            "edin."
        ) from None
    if _git(repo, "status", "--porcelain", "--", "."):
        raise ApprovalError(
            f"{repo} içinde commit edilmemiş değişiklik var. "
            "Testler çalışma klasöründe çalışır, commit ise son "
            "commit'in üzerine yapılır; ikisi aynı olmalı. "
            "Değişiklikleri commit edin ya da geri alın."
        )
    try:
        # git, commit'te isteyeceği kimliği burada da arar.
        _git(repo, "var", "GIT_COMMITTER_IDENT")
    except GitError:
        raise ApprovalError(NO_IDENTITY) from None
    branch = branch_name(issue)
    if _branch_exists(root, branch):
        raise ApprovalError(_exists(branch))
    return Target(root, prefix, branch)


def ask(
    diff: str, reason: str,
    read: Callable[[str], str] | None = None,
    write: Callable[[str], None] | None = None,
) -> bool:
    """Farkı ve gerekçeyi gösterir; onay verildiyse True."""
    read = read or input
    write = write or print
    write("Önerilen değişiklik:")
    write(diff.rstrip("\n"))
    if reason.strip():
        write("Modelin gerekçesi: " + reason.strip())
    try:
        answer = read(QUESTION)
    except EOFError:
        # Yanıt verilemiyorsa (boru, zamanlanmış görev) onay
        # verilmemiş sayılır.
        return False
    return answer.strip().lower() in YES


def commit_patch(
    target: Target, proposal: PatchProposal, tested_diff: str,
    message: str,
) -> str:
    """Yamayı yeni dala commit eder, kısa commit kimliğini verir.

    Yama geçici bir çalışma kopyasında, hiçbir dala bağlı
    olmadan uygulanır ve commit edilir. Oluşan fark test edilen
    farkla aynı değilse commit yapılmaz. Dal en son adımda, hazır
    commit'i gösterecek biçimde oluşturulur. O ana kadar depoda
    görünen hiçbir şey değişmez; bir adım başarısız olursa geri
    alınacak bir şey de olmaz.
    """
    with tempfile.TemporaryDirectory(
        ignore_cleanup_errors=True
    ) as tmp:
        # Kısaltılmış yol adları (RUNNER~1) açılır: git yolu tam
        # hâliyle saklar, kaldırırken aynı yol verilmelidir.
        tree = Path(tmp).resolve() / "tree"
        try:
            _add_tree(target.root, tree)
            commit = _commit_in(
                tree, target, proposal, tested_diff, message
            )
            _create_branch(tree, target.branch)
        finally:
            _remove_tree(target.root, tree)
    return commit


def _add_tree(root: Path, tree: Path) -> None:
    """Son commit'i, dala bağlı olmayan bir kopyada açar."""
    try:
        _git(
            root, "worktree", "add", "--quiet", "--detach",
            str(tree), "HEAD",
        )
    except GitError as error:
        raise ApprovalError(
            f"Geçici çalışma kopyası açılamadı:\n{error}"
        ) from None


def _commit_in(
    tree: Path, target: Target, proposal: PatchProposal,
    tested_diff: str, message: str,
) -> str:
    """Geçici kopyada yamayı uygular ve commit eder."""
    project = tree / target.prefix if target.prefix else tree
    try:
        applied = apply_patch(project, proposal)
    except (PatchError, OSError) as error:
        raise ApprovalError(
            f"Yama son commit'e uygulanamadı: {error}"
        ) from None
    if applied.diff != tested_diff:
        raise ApprovalError(
            "Commit edilecek değişiklik test edilen "
            "değişiklikle aynı değil; depo testlerden sonra "
            "değişmiş."
        )
    try:
        _git(project, "add", "--all", "--", ".")
        _git(tree, "commit", "--quiet", "-m", message)
        return _git(tree, "rev-parse", "--short", "HEAD")
    except GitError as error:
        raise ApprovalError(
            f"Commit yapılamadı:\n{error}"
        ) from None


def _create_branch(tree: Path, branch: str) -> None:
    """Dalı, geçici kopyadaki yeni commit'te oluşturur.

    git var olan bir dalın üzerine yazmaz: aynı adla bir dal
    bu arada açıldıysa o dal olduğu gibi kalır.
    """
    try:
        _git(tree, "branch", branch, "HEAD")
    except GitError as error:
        if _branch_exists(tree, branch):
            raise ApprovalError(_exists(branch)) from None
        raise ApprovalError(
            f"{branch} dalı oluşturulamadı:\n{error}"
        ) from None


def _remove_tree(root: Path, tree: Path) -> None:
    """Geçici kopyayı kaldırır; kaldıramazsa hata vermez."""
    try:
        _git(root, "worktree", "remove", "--force", str(tree))
    except (GitError, ApprovalError):
        shutil.rmtree(tree, ignore_errors=True)
        _quiet(root, "worktree", "prune")


def _branch_exists(root: Path, branch: str) -> bool:
    try:
        _git(
            root, "rev-parse", "--verify", "--quiet",
            f"refs/heads/{branch}",
        )
    except GitError:
        return False
    return True


def _exists(branch: str) -> str:
    return (
        f"{branch} dalı zaten var. Yeniden denemek için önce "
        f"silin: git branch -D {branch}"
    )


def _quiet(cwd: Path, *args: str) -> None:
    """Temizlik komutu: başarısız olursa akış sürer."""
    try:
        _git(cwd, *args)
    except (GitError, ApprovalError):
        pass


def _git(cwd: Path, *args: str) -> str:
    """Bir git komutunu çalıştırır, çıktısını verir."""
    if shutil.which("git") is None:
        raise ApprovalError(
            "git bulunamadı. Onay adımı yamayı git ile commit "
            "eder; git'i kurun ve yeniden deneyin."
        )
    env = {
        name: value for name, value in os.environ.items()
        if name not in REDIRECTS
    }
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    if done.returncode != 0:
        raise GitError(done.stderr.strip() or done.stdout.strip())
    return done.stdout.strip()
