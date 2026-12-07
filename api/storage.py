import json
import os
import threading
from pathlib import Path
from typing import Any

_DB_LOCK = threading.Lock()

DEFAULT_DB: dict[str, Any] = {
    "articles": [],
    "instruction": "",
    "keywords": [],
    "telegram_bot_api": "",
    "telegram_chat_id": "",
    "ai": {
        "url": "",
        "model_name": "",
        "api_key": "",
    },
    "scheduler": {
        "enabled": False,
        "schedule": [],
    },
    "categories": [],
}


def _write_atomic(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_db(db_path: str | os.PathLike, default: dict | None = None) -> dict:
    path = Path(db_path)
    with _DB_LOCK:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            data = json.loads(json.dumps(default if default is not None else DEFAULT_DB))
            _write_atomic(path, data)
            return data
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)


def save_db(db_path: str | os.PathLike, data: dict) -> None:
    path = Path(db_path)
    with _DB_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(path, data)
