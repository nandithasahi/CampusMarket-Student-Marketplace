from collections import deque
from threading import Lock


class RequestMetrics:
    """Lightweight in-memory request/latency metrics (no extra infra required)."""

    def __init__(self, max_samples: int = 1000) -> None:
        self._lock = Lock()
        self.total_requests = 0
        self.errors_4xx = 0
        self.errors_5xx = 0
        self._latencies_ms: deque[float] = deque(maxlen=max_samples)

    def record(self, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self.total_requests += 1
            if 400 <= status_code < 500:
                self.errors_4xx += 1
            elif status_code >= 500:
                self.errors_5xx += 1
            self._latencies_ms.append(duration_ms)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            samples = sorted(self._latencies_ms)
            count = len(samples)
            avg_ms = round(sum(samples) / count, 2) if count else 0.0
            p95_idx = min(count - 1, int(count * 0.95)) if count else 0
            p95_ms = round(samples[p95_idx], 2) if count else 0.0
            return {
                "total_requests": self.total_requests,
                "errors_4xx": self.errors_4xx,
                "errors_5xx": self.errors_5xx,
                "avg_latency_ms": avg_ms,
                "p95_latency_ms": p95_ms,
            }

    def reset(self) -> None:
        with self._lock:
            self.total_requests = 0
            self.errors_4xx = 0
            self.errors_5xx = 0
            self._latencies_ms.clear()


metrics = RequestMetrics()
