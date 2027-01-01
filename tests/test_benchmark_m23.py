"""Regression checks for the local-only Milestone 23 load generator."""

import asyncio
import json

import httpx
import pytest

from scripts import benchmark_m23 as bench
from source.webhook import SIGNATURE_HEADER, TIMESTAMP_HEADER


def chunk(frame):
    return f"{len(frame):x}\r\n".encode() + frame + b"\r\n"


def test_dashboard_reader_preserves_ping_and_ignores_it_for_initial_data():
    async def check():
        reader = asyncio.StreamReader()
        ping = chunk(b"event: ping\ndata: {}\n\n")
        data = chunk(b'data: {"summary":{"total_events":15}}\n\n')
        reader.feed_data(ping + ping + data)
        reader.feed_eof()
        assert await bench.next_message(reader) is None
        assert await bench.snapshot(reader) == {"total_events": 15}
        with pytest.raises(RuntimeError, match="disconnected"):
            await bench.next_message(reader)

    asyncio.run(check())


@pytest.mark.parametrize("wire", [b"0\r\n\r\n", b"2\r\nabxx", chunk(b"data: {}\n\n")])
def test_invalid_stream_does_not_count_as_success(wire):
    async def check():
        reader = asyncio.StreamReader()
        reader.feed_data(wire)
        reader.feed_eof()
        with pytest.raises(RuntimeError):
            await bench.next_message(reader)

    asyncio.run(check())


def test_sender_distributes_each_signed_key_once(webhook_key):
    received = []

    def accept(request):
        assert request.url.path == "/api/events"
        assert request.headers[SIGNATURE_HEADER]
        assert request.headers[TIMESTAMP_HEADER]
        received.append(json.loads(request.content)["event_key"])
        return httpx.Response(202)

    async def check():
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1", transport=httpx.MockTransport(accept)
        ) as client:
            assert await bench.send(client, 19) >= 0

    asyncio.run(check())
    assert sorted(map(int, received)) == list(range(19))


def test_rejected_webhook_fails_trial(webhook_key):
    async def check():
        reject = httpx.MockTransport(lambda _: httpx.Response(503))
        async with httpx.AsyncClient(base_url="http://127.0.0.1", transport=reject) as client:
            with pytest.raises(ExceptionGroup) as failure:
                await bench.send(client, 1)
            assert "HTTP 503" in str(failure.value.exceptions[0])

    asyncio.run(check())
