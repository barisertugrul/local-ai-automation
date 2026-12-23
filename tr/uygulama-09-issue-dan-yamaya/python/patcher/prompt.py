"""Modele gidecek istemi hazırlar.

Kullanıcı mesajında issue metni ve kod aramasının bulduğu
dosyaların tamamı bulunur. Satır numarası verilmez: modeller
numaraları "old" metnine de kopyalıyor ve yama uygulanamıyor.
"""

from pathlib import Path

from patcher.search import rank_files, search
from patcher.settings import Settings

SEARCH_LIMIT = 20  # dosya sırası için bakılan parça sayısı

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


def build_messages(
    repo: Path, issue: str, settings: Settings
) -> tuple[list[dict], list[str]]:
    """İlk konuşmayı ve modele verilen dosyaları döndürür.

    İlk dosya her zaman verilir. Sonraki dosya, toplam
    context_chars sınırını aşacaksa verilmez.
    """
    blocks, used, total = [], [], 0
    for file in context_files(repo, issue, settings):
        block = file_block(repo, file)
        if blocks and total + len(block) > settings.context_chars:
            break
        blocks.append(block)
        used.append(file)
        total += len(block)

    user = "\n\n".join([
        "## Issue",
        issue.strip(),
        "## İlgili dosyalar",
        *blocks,
    ])
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
    return messages, used
