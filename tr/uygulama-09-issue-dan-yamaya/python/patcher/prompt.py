"""Modele gidecek istemi hazırlar.

Kullanıcı mesajında issue metni ve kod aramasının bulduğu
dosyaların tamamı bulunur. Satır numarası verilmez: modeller
numaraları "old" metnine de kopyalıyor ve yama uygulanamıyor.

Arama yalnızca fonksiyonları bulur; içinde yalnızca veri
sınıfı olan bir dosya modele hiç gitmez. Bu yüzden verilen
dosyaların depo içinden içe aktardığı sınıfların tanımları da
eklenir. Model alan adlarını tahmin etmek zorunda kalmaz.
"""

import ast
from pathlib import Path

from patcher.search import SKIPPED_DIRS, rank_files, search
from patcher.settings import Settings

SEARCH_LIMIT = 20  # dosya sırası için bakılan parça sayısı
CLASSES_TITLE = "## Bu dosyaların kullandığı sınıflar"

SYSTEM_PROMPT = """\
Bir Python deposundaki hatayı düzelten bir yardımcısın.
Sana bir issue ve ilgili dosyalar verilecek. Hatayı düzelten
tek bir değişiklik öner.

Kurallar:
- Yalnızca bir dosyada değişiklik öner.
- "file" alanına dosyanın depoya göre yolunu yaz, örneğin
  library/fines.py.
- "old" alanına değiştirilecek metni dosyadan harfi harfine,
  girintisiyle birlikte kopyala. Bu metin dosyada yalnızca bir
  kez geçecek kadar uzun olsun.
- "new" alanına bu metnin düzeltilmiş hâlini, aynı girintiyle
  yaz.
- "reason" alanında değişikliği tek cümleyle açıkla.
- tests/ altındaki dosyaları değiştirme.
- Yanıtın yalnızca şemaya uygun JSON olsun; başka bir şey
  yazma.
"""


def context_files(
    repo: Path, issue: str, settings: Settings
) -> list[str]:
    """Modele verilecek dosyaları arama sırasıyla seçer."""
    hits = search(repo, issue, limit=SEARCH_LIMIT)
    return rank_files(hits)[: settings.context_files]


def file_block(repo: Path, file: str) -> str:
    """Bir dosyayı yol başlığıyla birlikte verir."""
    text = (repo / file).read_text(encoding="utf-8")
    return f"### {file}\n```python\n{text.rstrip()}\n```"


def module_file(
    repo: Path, file: str, node: ast.ImportFrom
) -> str | None:
    """İçe aktarılan modülün depodaki dosyasını bulur.

    "from library.models import Book" ve "from .models import
    Book" biçimlerini tanır. Modül depoda değilse (standart
    kitaplık, kurulu paket) ya da testlerdeyse None verir.
    """
    parts = node.module.split(".") if node.module else []
    if node.level:  # göreli içe aktarma
        parents = Path(file).parents
        if node.level > len(parents):
            return None
        parts = [*parents[node.level - 1].parts, *parts]
    if not parts or SKIPPED_DIRS & set(parts):
        return None
    path = Path(*parts).with_suffix(".py")
    if not (repo / path).is_file():
        return None
    return path.as_posix()


def imported_names(
    repo: Path, files: list[str]
) -> dict[str, set[str]]:
    """Dosyaların depo içinden içe aktardığı adları toplar.

    Anahtar, adların tanımlandığı dosyadır. Tamamı verilen
    dosyalar atlanır.
    """
    wanted: dict[str, set[str]] = {}
    for file in files:
        source = (repo / file).read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = module_file(repo, file, node)
            if module is None or module in files:
                continue
            names = {alias.name for alias in node.names}
            wanted.setdefault(module, set()).update(names)
    return wanted


def class_block(repo: Path, file: str, names: set[str]) -> str:
    """Dosyadan yalnızca adı verilen sınıfların tanımını alır.

    Dosyada bu adlarda sınıf yoksa boş metin verir.
    """
    source = (repo / file).read_text(encoding="utf-8")
    lines = source.splitlines()
    parts = []
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef):
            continue
        if node.name not in names:
            continue
        # Tanım, varsa ilk dekoratörden (@dataclass) başlar.
        starts = [d.lineno for d in node.decorator_list]
        first = min([node.lineno, *starts])
        parts.append("\n".join(lines[first - 1:node.end_lineno]))
    if not parts:
        return ""
    body = "\n\n\n".join(parts)
    return f"### {file}\n```python\n{body}\n```"


def build_messages(
    repo: Path, issue: str, settings: Settings
) -> tuple[list[dict], list[str]]:
    """İlk konuşmayı ve modele verilen dosyaları döndürür.

    İlk dosya her zaman verilir. Sonraki dosya, toplam
    context_chars sınırını aşacaksa verilmez. Sınıf tanımları
    da bu sınıra sayılır; döndürülen dosyalar arasında yer
    almazlar.
    """
    blocks, used, total = [], [], 0
    for file in context_files(repo, issue, settings):
        block = file_block(repo, file)
        if blocks and total + len(block) > settings.context_chars:
            break
        blocks.append(block)
        used.append(file)
        total += len(block)

    classes = []
    for file, names in imported_names(repo, used).items():
        block = class_block(repo, file, names)
        if not block:
            continue
        if total + len(block) > settings.context_chars:
            continue
        classes.append(block)
        total += len(block)

    parts = [
        "## Issue",
        issue.strip(),
        "## İlgili dosyalar",
        *blocks,
    ]
    if classes:
        parts += [CLASSES_TITLE, *classes]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(parts)},
    ]
    return messages, used
