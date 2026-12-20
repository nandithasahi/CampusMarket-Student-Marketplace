"""Lightweight async load test measuring req/s, errors, and p50/p95/p99 latency."""

import argparse
import asyncio
import json
import time

import httpx


def percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, int(len(sorted_values) * pct))
    return round(sorted_values[idx], 2)


async def run_load_test(base_url: str, path: str, total: int, concurrency: int) -> dict[str, object]:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    errors = 0

    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        async def _worker() -> None:
            nonlocal errors
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    if resp.status_code >= 400:
                        errors += 1
                except Exception:
                    errors += 1
                finally:
                    latencies_ms.append((time.perf_counter() - t0) * 1000)

        start = time.perf_counter()
        await asyncio.gather(*[_worker() for _ in range(total)])
        elapsed = max(0.001, time.perf_counter() - start)

    latencies_ms.sort()
    return {
        "target": f"{base_url}{path}",
        "total_requests": total,
        "concurrency": concurrency,
        "errors": errors,
        "duration_s": round(elapsed, 2),
        "rps": round(total / elapsed, 2),
        "p50_ms": percentile(latencies_ms, 0.50),
        "p95_ms": percentile(latencies_ms, 0.95),
        "p99_ms": percentile(latencies_ms, 0.99),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--path", default="/health")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run_load_test(args.base_url, args.path, args.requests, args.concurrency)), indent=2))
