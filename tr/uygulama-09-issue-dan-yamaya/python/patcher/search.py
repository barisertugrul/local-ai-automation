"""Issue metnine göre ilgili kodu bulur. Yapay zekâ kullanmaz.

Kod, fonksiyon ve metot parçalarına bölünür. Her parçanın adı,
docstring'i, metin sabitleri ve yorumları kelimelere ayrılır.
Issue'daki kelimeler BM25 yöntemiyle puanlanır.

Tanımlayıcılar İngilizce, issue Türkçe olduğu için eşleşmeyi
çoğunlukla docstring'ler ve hata mesajları sağlar.
"""

import ast
import io
import math
import re
import tokenize
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

STEM_LENGTH = 5  # Türkçe ekleri kabaca atmak için kelime kökü
K1, B = 1.5, 0.75  # BM25 katsayıları
SKIPPED_DIRS = {"tests", ".venv", ".git", "__pycache__"}

STOPWORDS = set("""
ve veya ile bir bu şu o da de mi ki için gibi ama fakat çok en
daha az var yok olan olarak olmalı oluyor olur sonra önce her
hiç ise ya da değil gerekiyor bize biz siz ben sistem kayıt
beklenen olan adımlar örnek sorun görünüyor çıkıyor yazıyor
the a an and or of to in is be self return none true false
""".split())


@dataclass
class Chunk:
    file: str
    name: str
    start: int
    end: int
    words: list[str]


@dataclass
class Hit:
    file: str
    name: str
    start: int
    end: int
    score: float


def normalize(text: str) -> str:
    """Türkçe büyük harfleri doğru küçültür."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def split_identifier(name: str) -> str:
    """snake_case ve camelCase adları kelimelere ayırır."""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    return name.replace("_", " ")


def to_words(text: str) -> list[str]:
    """Metni kök kelimelere çevirir, dolgu kelimeleri atar."""
    found = re.findall(r"[a-zçğıöşü]+", normalize(text))
    return [
        word[:STEM_LENGTH]
        for word in found
        if len(word) > 1 and word not in STOPWORDS
    ]


def _comments(source: str) -> dict[int, str]:
    """Satır numarasına göre yorumları verir."""
    comments = {}
    readline = io.StringIO(source).readline
    for token in tokenize.generate_tokens(readline):
        if token.type == tokenize.COMMENT:
            comments[token.start[0]] = token.string
    return comments


def _node_text(node: ast.AST, comments: dict[int, str]) -> str:
    """Bir fonksiyonun aranacak metnini toplar."""
    parts = [split_identifier(node.name)]
    for inner in ast.walk(node):
        if isinstance(inner, ast.Constant):
            if isinstance(inner.value, str):
                parts.append(inner.value)
        elif isinstance(inner, ast.Name):
            parts.append(split_identifier(inner.id))
        elif isinstance(inner, ast.Attribute):
            parts.append(split_identifier(inner.attr))
    for line in range(node.lineno, node.end_lineno + 1):
        parts.append(comments.get(line, ""))
    return " ".join(parts)


def chunk_file(path: Path, relative: str) -> list[Chunk]:
    """Dosyayı fonksiyon ve metot parçalarına böler."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    comments = _comments(source)
    module_doc = ast.get_docstring(tree) or ""
    chunks = []
    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        text = module_doc + " " + _node_text(node, comments)
        chunks.append(Chunk(
            relative, node.name, node.lineno,
            node.end_lineno, to_words(text),
        ))
    return chunks


def collect_chunks(repo: Path) -> list[Chunk]:
    """Depodaki Python dosyalarını parçalar. Testler atlanır."""
    chunks = []
    for path in sorted(repo.rglob("*.py")):
        relative = path.relative_to(repo)
        if SKIPPED_DIRS & set(relative.parts):
            continue
        chunks += chunk_file(path, relative.as_posix())
    return chunks


def search(repo: Path, query: str, limit: int = 5) -> list[Hit]:
    """Sorguya en uygun parçaları puan sırasıyla verir."""
    chunks = collect_chunks(repo)
    if not chunks:
        return []
    terms = set(to_words(query))
    average = sum(len(c.words) for c in chunks) / len(chunks)
    containing = Counter()
    for chunk in chunks:
        containing.update(set(chunk.words))

    hits = []
    for chunk in chunks:
        counts = Counter(chunk.words)
        score = 0.0
        for term in terms:
            if term not in counts:
                continue
            idf = math.log(
                1 + (len(chunks) - containing[term] + 0.5)
                / (containing[term] + 0.5)
            )
            tf = counts[term]
            norm = K1 * (1 - B + B * len(chunk.words) / average)
            score += idf * tf * (K1 + 1) / (tf + norm)
        if score > 0:
            hits.append(Hit(
                chunk.file, chunk.name, chunk.start,
                chunk.end, score,
            ))
    hits.sort(key=lambda hit: hit.score, reverse=True)
    return hits[:limit]


def rank_files(hits: list[Hit]) -> list[str]:
    """Parça sonuçlarından dosya sırasını çıkarır."""
    files = []
    for hit in hits:
        if hit.file not in files:
            files.append(hit.file)
    return files


def main() -> int:
    import argparse
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Issue'ya göre ilgili kodu bulur."
    )
    parser.add_argument("repo", type=Path)
    parser.add_argument("issue", type=Path)
    args = parser.parse_args()
    query = args.issue.read_text(encoding="utf-8")
    for hit in search(args.repo, query):
        place = f"{hit.file}:{hit.start}-{hit.end}"
        print(f"{hit.score:6.1f}  {place}  {hit.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
