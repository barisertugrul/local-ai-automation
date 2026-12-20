"""Modelin önerdiği yamayı doğrular ve deponun kopyasına uygular.

Öneri satır numaralı bir diff değildir: dosyada tam bir kez geçen
eski metin, yeni metinle değiştirilir. Küçük modeller için bu
biçim, diff üretmekten çok daha kolaydır.
"""

import difflib
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

PROTECTED_DIRS = ("tests",)
ALLOWED_SUFFIXES = (".py",)


class PatchError(Exception):
    """Öneri kurallara uymadığında yükseltilir.

    Mesaj, yeniden denemede modele gösterilir. Bu yüzden ne
    yapılması gerektiğini açıkça söyler.
    """


@dataclass
class PatchProposal:
    file: str
    old: str
    new: str
    reason: str = ""


def copy_repo(repo: Path, target: Path) -> Path:
    """Depoyu yamanın uygulanacağı yere kopyalar."""
    ignore = shutil.ignore_patterns(
        ".git", ".venv", "__pycache__", ".pytest_cache"
    )
    return Path(shutil.copytree(repo, target, ignore=ignore))


def resolve_target(repo: Path, file: str) -> Path:
    """Önerideki dosya yolunu denetler ve tam yolunu verir."""
    relative = PurePosixPath(file.strip().replace("\\", "/"))
    if not relative.parts or relative.is_absolute():
        raise PatchError(
            f"'{file}' geçersiz. Depoya göre bir yol verin, "
            "örneğin library/fines.py."
        )
    if ".." in relative.parts or ":" in relative.parts[0]:
        raise PatchError(f"'{file}' depo dışını gösteriyor.")
    if relative.parts[0] in PROTECTED_DIRS:
        raise PatchError(
            "Test dosyaları değiştirilemez. Hatayı kaynak kodda "
            "düzeltin."
        )
    if relative.suffix not in ALLOWED_SUFFIXES:
        raise PatchError(
            f"'{file}' bir Python dosyası değil."
        )
    path = repo / Path(*relative.parts)
    if not path.is_file():
        raise PatchError(f"'{file}' depoda yok.")
    return path


def check_proposal(repo: Path, proposal: PatchProposal) -> Path:
    """Öneriyi uygulamadan denetler, hedef dosyayı verir."""
    if not proposal.old:
        raise PatchError("Eski metin boş olamaz.")
    if proposal.old == proposal.new:
        raise PatchError("Yeni metin eski metinle aynı.")
    path = resolve_target(repo, proposal.file)
    text = path.read_text(encoding="utf-8")
    count = text.count(proposal.old)
    if count == 0:
        raise PatchError(
            f"Eski metin {proposal.file} içinde bulunamadı. "
            "Metni dosyadaki gibi, girintisiyle birlikte "
            "harfi harfine verin."
        )
    if count > 1:
        raise PatchError(
            f"Eski metin {proposal.file} içinde {count} kez "
            "geçiyor. Tek yeri gösterecek kadar uzun verin."
        )
    return path


def apply_patch(repo: Path, proposal: PatchProposal) -> str:
    """Öneriyi depoya uygular, değişikliğin farkını verir.

    Yalnızca deponun bir kopyasında çağrılmalıdır.
    """
    path = check_proposal(repo, proposal)
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    before = path.read_text(encoding="utf-8")
    after = before.replace(proposal.old, proposal.new)
    path.write_text(after, encoding="utf-8", newline=newline)
    return make_diff(proposal.file, before, after)


def make_diff(name: str, before: str, after: str) -> str:
    """Onay adımında gösterilecek farkı üretir."""
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{name}",
        tofile=f"b/{name}",
    )
    return "".join(lines)
