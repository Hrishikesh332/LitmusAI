import hashlib
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from config import settings


class DiskCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()

    def key(self, payload: Any) -> str:
        encoded = json.dumps(payload, sort_keys=True, default=str).encode()
        return hashlib.sha256(encoded).hexdigest()[:40]

    def path(self, namespace: str, payload: Any, suffix: str) -> Path:
        folder = self.root / namespace
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{self.key(payload)}{suffix}"

    def get(self, namespace: str, payload: Any) -> Any | None:
        target = self.path(namespace, payload, ".json")
        if not target.exists():
            return None
        try:
            return json.loads(target.read_text())
        except json.JSONDecodeError:
            return None

    def put(self, namespace: str, payload: Any, value: Any) -> None:
        target = self.path(namespace, payload, ".json")
        temporary = target.with_suffix(".tmp")
        with self.lock:
            temporary.write_text(json.dumps(value, default=str))
            temporary.replace(target)

    def remember(self, namespace: str, payload: Any, produce: Callable[[], Any]) -> tuple[Any, bool]:
        cached = self.get(namespace, payload)
        if cached is not None:
            return cached, True
        value = produce()
        if value is not None:
            self.put(namespace, payload, value)
        return value, False

    def get_bytes(self, namespace: str, payload: Any, suffix: str) -> bytes | None:
        target = self.path(namespace, payload, suffix)
        return target.read_bytes() if target.exists() else None

    def put_bytes(self, namespace: str, payload: Any, suffix: str, data: bytes) -> None:
        self.path(namespace, payload, suffix).write_bytes(data)


cache = DiskCache(settings.cache_dir)
