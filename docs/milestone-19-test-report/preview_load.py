import json
import math
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
from urllib.error import HTTPError

BASE = "http://127.0.0.1:18080"
PATHS = ("/api/dashboard/summary", "/api/events?limit=20", "/api/metrics", "/api/alerts", "/api/dashboard/circuits")


def request(index):
    start = time.perf_counter()
    try:
        with urlopen(BASE + PATHS[index % len(PATHS)], timeout=8) as response:
            status = str(response.status)
            response.read()
    except HTTPError as error:
        status = str(error.code)
    except Exception as error:
        status = type(error).__name__
    return status, (time.perf_counter() - start) * 1000


def run_stage(rate, seconds):
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = []
        for index in range(rate * seconds):
            delay = start + index / rate - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            futures.append(executor.submit(request, index))
        results = [future.result() for future in futures]
    elapsed = time.perf_counter() - start
    latency = sorted(ms for _, ms in results)
    statuses = Counter(status for status, _ in results)
    return {"target_rps": rate, "requests": len(results), "elapsed_s": round(elapsed, 2),
            "actual_rps": round(len(results) / elapsed, 2), "statuses": dict(statuses),
            "p50_ms": round(latency[math.ceil(len(latency) * .5) - 1], 2),
            "p95_ms": round(latency[math.ceil(len(latency) * .95) - 1], 2),
            "p99_ms": round(latency[math.ceil(len(latency) * .99) - 1], 2), "max_ms": round(latency[-1], 2)}


if __name__ == "__main__":
    assert request(0)[0] == "200", "Local preview is unavailable"
    stages = []
    for rate in (1, 5, 10, 15):
        result = run_stage(rate, 10)
        stages.append(result)
        print(json.dumps(result), flush=True)
        time.sleep(2)
    from pathlib import Path
    Path(__file__).with_name("preview-load.json").write_text(json.dumps(stages, indent=2) + "\n", encoding="utf-8")
