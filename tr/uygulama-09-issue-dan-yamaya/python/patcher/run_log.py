"""Her denemeyi JSONL dosyasına bir satır olarak yazar.

Kayıtlar, modelleri karşılaştırırken ve kitaptaki ölçüm
tablolarında kullanılır. runs/ klasörü depoya eklenmez.
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"


def log_path(
    model: str, runs_dir: Path = RUNS_DIR,
    now: datetime | None = None,
) -> Path:
    """Model adı ve zamandan bir kayıt dosyası adı üretir."""
    now = now or datetime.now(timezone.utc)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", model)
    return runs_dir / f"{now:%Y%m%d-%H%M%S}-{safe}.jsonl"


class RunLog:
    def __init__(self, path: Path):
        self.path = path

    def write(self, record: dict) -> None:
        """Kaydı zamanıyla birlikte dosyanın sonuna ekler."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        line = {"time": now.isoformat(timespec="seconds")}
        line.update(record)
        text = json.dumps(line, ensure_ascii=False)
        with open(
            self.path, "a", encoding="utf-8", newline="\n"
        ) as file:
            file.write(text + "\n")


def read_log(path: Path) -> list[dict]:
    """Kayıt dosyasındaki bütün satırları okur."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line]
