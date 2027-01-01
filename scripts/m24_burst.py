"""Measure the client write span with 50 pre-connected loopback sockets."""

import asyncio
import json
from collections import Counter
from time import perf_counter_ns

import httpx

from scripts.benchmark_m24 import audit, origin, report, run, worker
from scripts.m24_recovery import payload


async def synchronized():
    body = payload()
    headers = {
        **body["headers"],
        "Host": "127.0.0.1:8094",
        "Connection": "close",
        "Content-Length": str(len(body["content"])),
    }
    request = (
        "POST /api/events HTTP/1.1\r\n"
        + "".join(f"{k}: {v}\r\n" for k, v in headers.items())
        + "\r\n"
    ).encode() + body["content"]
    pairs = await asyncio.gather(
        *(asyncio.open_connection("127.0.0.1", 8094) for _ in range(50))
    )
    try:
        start = perf_counter_ns()
        for _, writer in pairs:
            writer.write(request)
        end = perf_counter_ns()
        replies = await asyncio.wait_for(
            asyncio.gather(*(r.read() for r, _ in pairs)), 30
        )
    finally:
        for _, writer in pairs:
            writer.close()
    codes = Counter(int(reply.split()[1]) for reply in replies)
    ids = [
        json.loads(r.split(b"\r\n\r\n", 1)[1])["event_id"]
        for r in replies
        if r.startswith(b"HTTP/1.1 202")
    ]
    report(
        first=dict(codes),
        write_ms=(end - start) / 1e6,
        same_clock_ms=start // 10**6 == end // 10**6,
    )
    assert codes[202] and codes[202] + codes[503] == 50
    if codes[503]:
        await asyncio.sleep(2)
        async with httpx.AsyncClient(base_url=origin, trust_env=False) as client:
            for _ in range(codes[503]):
                response = await client.post("/api/events", **body)
                assert response.status_code == 202
                ids.append(response.json()["event_id"])
    report(completed=len(ids), unique_ids=len(set(ids)))
    assert len(ids) == 50 and len(set(ids)) == 1


def test(stack, root, db):
    worker(stack, 1)
    asyncio.run(synchronized())
    audit(db, 1)
    assert db.execute("select count(*) from delivery_attempts").fetchone()[0] == 1


if __name__ == "__main__":
    run("ok", test)
