"""Modelin önerdiği yamayı doğrular ve deponun kopyasına uygular.

Öneri satır numaralı bir diff değildir: dosyada tam bir kez geçen
eski metin, yeni metinle değiştirilir. Küçük modeller için bu
biçim, diff üretmekten çok daha kolaydır.

Küçük modeller eski metni çoğu zaman doğru bulur ama girintisini
bozar ya da boş satırları atlar. Eski metin birebir bulunamazsa
yalnızca boş olmayan satırlar, baştaki ve sondaki boşluklar yok
sayılarak bir kez daha aranır. Tek bir eşleşme varsa yeni metin
dosyadaki girintiye göre yerleştirilir.

Modeller belge metnini kapatan üç tırnağı da eksik
kopyalayabiliyor. Eski metin yine bulunamazsa satırlar çift
tırnaklar da yok sayılarak aranır. Tek bir eşleşme varsa
tırnağı bozuk satırlar dosyadaki hâliyle yazılır ve öneri öyle
uygulanır.
"""

import difflib
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

PROTECTED_DIRS = ("tests",)
ALLOWED_SUFFIXES = (".py",)

EXACT = "exact"    # eski metin birebir bulundu
INDENT = "indent"  # girinti yok sayılarak bulundu
QUOTES = "quotes"  # çift tırnaklar da yok sayılarak bulundu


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


@dataclass
class Applied:
    diff: str
    match: str  # EXACT, INDENT ya da QUOTES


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
    if not proposal.old.strip():
        raise PatchError("Eski metin boş olamaz.")
    if _stripped(proposal.old) == _stripped(proposal.new):
        raise PatchError(
            "Yeni metin eski metinle aynı (girinti ve boş "
            "satırlar dışında)."
        )
    return resolve_target(repo, proposal.file)


def replace_once(
    text: str, proposal: PatchProposal
) -> tuple[str, str]:
    """Eski metni yenisiyle değiştirir; metni ve eşleşmeyi verir."""
    count = text.count(proposal.old)
    if count > 1:
        raise _repeated(proposal.file, count)
    if count == 1 and not _cuts_line(text, proposal):
        return text.replace(proposal.old, proposal.new), EXACT

    lines = text.split("\n")
    old = _content(proposal.old.split("\n"))
    wanted = [line.strip() for line in old]
    size = len(wanted)
    filled = [i for i, line in enumerate(lines) if line.strip()]
    hits = [
        k for k in range(len(filled) - size + 1)
        if [lines[i].strip() for i in filled[k:k + size]]
        == wanted
    ]
    if not hits:
        fixed = restore_quotes(text, proposal)
        if fixed is not None:
            # Eski metin artık dosyadaki satırlarla aynıdır;
            # öneri ilk iki düzeyle uygulanır.
            return replace_once(text, fixed)[0], QUOTES
        raise PatchError(
            f"Eski metin {proposal.file} içinde bulunamadı. "
            "Metni dosyadaki gibi, girintisiyle birlikte "
            "harfi harfine verin."
        )
    if len(hits) > 1:
        raise _repeated(proposal.file, len(hits))
    first = filled[hits[0]]
    last = filled[hits[0] + size - 1] + 1
    found = lines[first:last]
    lines[first:last] = reindent(proposal.new, found, old)
    return "\n".join(lines), INDENT


def reindent(
    new: str, found: list[str], old: list[str]
) -> list[str]:
    """Yeni metni dosyadaki satırların girintisine oturtur.

    Boş olmayan satır sayısı aynıysa her satır, dosyadaki
    karşılığının yerine onun girintisiyle konur; dosyadaki boş
    satırlar korunur. Değilse yeni metin, ilk satırın dosyadaki
    girintisi kadar kaydırılır.
    """
    lines = new.strip("\n").split("\n")
    replacements = iter(_content(lines))
    if len(_content(lines)) == len(_content(found)):
        return [
            _indent(line) + next(replacements).strip()
            if line.strip() else line
            for line in found
        ]
    shift = len(_indent(_first(found))) - len(_indent(_first(old)))
    result = []
    for line in lines:
        if not line.strip():
            result.append("")
            continue
        width = max(0, len(_indent(line)) + shift)
        result.append(" " * width + line.lstrip())
    return result


def restore_quotes(
    text: str, proposal: PatchProposal
) -> PatchProposal | None:
    """Tırnağı bozuk satırları dosyadaki hâliyle yazar.

    Eski metnin satırları dosyada çift tırnaklar yok sayılarak
    aranır. Tek bir yer uyuyorsa tırnağı farklı satırlar, eski
    ve yeni metinde dosyadaki hâliyle değiştirilir. Böyle bir
    yer yoksa ya da birden çoksa None verir.
    """
    lines = _stripped(text)
    wanted = _stripped(proposal.old)
    size = len(wanted)
    bare = [_bare(line) for line in wanted]
    hits = [
        k for k in range(len(lines) - size + 1)
        if [_bare(x) for x in lines[k:k + size]] == bare
    ]
    if len(hits) != 1:
        return None
    found = lines[hits[0]:hits[0] + size]
    fixes = {
        bad: good for bad, good in zip(wanted, found)
        if bad != good
    }
    if [fixes.get(line, line) for line in wanted] != found:
        # Aynı satır dosyada iki farklı satıra denk geliyor.
        return None
    return PatchProposal(
        proposal.file,
        _rewrite(proposal.old, fixes),
        _rewrite(proposal.new, fixes),
        proposal.reason,
    )


def apply_patch(repo: Path, proposal: PatchProposal) -> Applied:
    """Öneriyi depoya uygular, farkı ve eşleşme türünü verir.

    Yalnızca deponun bir kopyasında çağrılmalıdır.
    """
    path = check_proposal(repo, proposal)
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    before = path.read_text(encoding="utf-8")
    after, match = replace_once(before, proposal)
    if after == before:
        raise PatchError("Yeni metin eski metinle aynı.")
    path.write_text(after, encoding="utf-8", newline=newline)
    return Applied(make_diff(proposal.file, before, after), match)


def _repeated(file: str, count: int) -> PatchError:
    return PatchError(
        f"Eski metin {file} içinde {count} kez geçiyor. "
        "Tek yeri gösterecek kadar uzun verin."
    )


def _cuts_line(text: str, proposal: PatchProposal) -> bool:
    """Eski metin satır ortasından başlıyor, yenisi çok satırlı mı?

    Öyleyse birebir değiştirme yeni satırları girintisiz bırakır;
    satır satır eşleştirme kullanılmalıdır.
    """
    start = text.find(proposal.old)
    at_line_start = start == 0 or text[start - 1] == "\n"
    return not at_line_start and "\n" in proposal.new.strip("\n")


def _stripped(text: str) -> list[str]:
    return [line.strip() for line in _content(text.split("\n"))]


def _bare(line: str) -> str:
    """Satırı çift tırnakları olmadan verir."""
    return line.replace('"', "")


def _rewrite(text: str, fixes: dict[str, str]) -> str:
    """Düzeltmesi olan satırları, girintisini koruyarak yazar."""
    return "\n".join(
        _indent(line) + fixes[line.strip()]
        if line.strip() in fixes else line
        for line in text.split("\n")
    )


def _indent(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def _content(lines: list[str]) -> list[str]:
    """Boş olmayan satırları verir."""
    return [line for line in lines if line.strip()]


def _first(lines: list[str]) -> str:
    """İlk boş olmayan satırı verir."""
    return next((line for line in lines if line.strip()), "")


def make_diff(name: str, before: str, after: str) -> str:
    """Onay adımında gösterilecek farkı üretir."""
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{name}",
        tofile=f"b/{name}",
    )
    return "".join(lines)
