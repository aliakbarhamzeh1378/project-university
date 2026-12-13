import base64
import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger("fallback_queue")


class FallbackQueue:
    def __init__(self, path: str = "fallback_queue.json", max_items: int = 500):
        self._path = Path(path)
        self._max_items = max_items
        self._lock = threading.Lock()
        self._queue: List[Dict[str, Any]] = self._load()

    def _load(self) -> List[Dict[str, Any]]:
        if self._path.exists():
            try:
                data = json.loads(self._path.read_text())
                return data if isinstance(data, list) else []
            except Exception:
                return []
        return []

    def _save(self) -> None:
        try:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._queue, ensure_ascii=False, indent=2))
            tmp.replace(self._path)
        except Exception as exc:
            logger.warning("Could not save fallback queue: %s", exc)

    def enqueue(self, url: str, payload: Dict[str, Any], image_b64: Optional[str] = None) -> None:
        with self._lock:
            if len(self._queue) >= self._max_items:
                self._queue.pop(0)
            self._queue.append({"url": url, "payload": payload, "image_b64": image_b64})
            self._save()
            depth = len(self._queue)
        logger.info("Enqueued event to fallback queue (depth=%d)", depth)

    def flush(self, client: httpx.Client) -> int:
        with self._lock:
            if not self._queue:
                return 0
            pending = list(self._queue)

        sent = 0
        remaining: List[Dict[str, Any]] = []

        for idx, item in enumerate(pending):
            try:
                if item.get("image_b64"):
                    img_bytes = base64.b64decode(item["image_b64"])
                    r = client.post(
                        item["url"],
                        data=item["payload"],
                        files={"snapshot": ("snapshot.jpg", img_bytes, "image/jpeg")},
                        timeout=10,
                    )
                else:
                    r = client.post(item["url"], json=item["payload"], timeout=10)
                r.raise_for_status()
                sent += 1
            except Exception:
                remaining.extend(pending[idx:])
                break

        with self._lock:
            newly_added = self._queue[len(pending):]
            self._queue = remaining + newly_added
            self._save()

        if sent:
            logger.info("Flushed %d queued event(s), %d remaining", sent, len(self._queue))
        return sent

    def __len__(self) -> int:
        with self._lock:
            return len(self._queue)
