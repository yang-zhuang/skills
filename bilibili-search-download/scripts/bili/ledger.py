"""下载台账：记录已下过的 bvid，批量下载时跳过，支持中断后重跑。"""

import json
import time
from pathlib import Path

DEFAULT_LEDGER = Path(__file__).resolve().parent.parent / "data" / "downloaded.json"


class Ledger:
    def __init__(self, path=DEFAULT_LEDGER):
        self.path = Path(path)
        self.data = {}
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            self.data = {}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                             encoding="utf-8")

    def done(self, bvid) -> bool:
        """台账里有记录，且文件确实还在（手动删掉就重新下）。"""
        entry = self.data.get(bvid)
        if not entry:
            return False
        return Path(entry.get("file", "")).exists()

    def record(self, bvid, file_path, quality):
        self.data[bvid] = {
            "file": str(Path(file_path).resolve()),
            "quality": quality,
            "time": int(time.time()),
        }
        self._save()

    def get(self, bvid):
        return self.data.get(bvid)
