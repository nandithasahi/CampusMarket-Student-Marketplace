from threading import Lock
import time
from typing import Any


class IdempotencyStore:
    """
    In-memory TTL store mapping (user_id, idempotency_key) -> cached response payload.
    Prevents duplicate writes when clients retry requests over flaky networks.
    """

    def __init__(self, ttl_seconds: int = 3600) -> None:
        self.ttl_seconds = ttl_seconds
        self._lock = Lock()
        self._entries: dict[tuple[str, str], tuple[float, Any]] = {}

    def get(self, scope: str, key: str) -> Any | None:
        now = time.monotonic()
        full_key = (scope, key)
        with self._lock:
            entry = self._entries.get(full_key)
            if entry is None:
                return None
            expires_at, payload = entry
            if expires_at <= now:
                self._entries.pop(full_key, None)
                return None
            return payload

    def set(self, scope: str, key: str, payload: Any) -> None:
        expires_at = time.monotonic() + self.ttl_seconds
        with self._lock:
            self._entries[(scope, key)] = (expires_at, payload)

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()


idempotency_store = IdempotencyStore()
