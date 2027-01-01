"""Local, per-process admission limits. Keep health and sign-in available."""
import asyncio
from threading import BoundedSemaphore

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse

UPLOAD_SECONDS = 10
MAX_BODY = 1024 * 1024
RETRY = {"Retry-After": "2"}


class AdmissionLimits:
    def __init__(self, app, intake=16, reads=32, streams=16000):
        self.app = app
        self.intake = BoundedSemaphore(intake)
        self.overviews = BoundedSemaphore(768)
        self.reads = BoundedSemaphore(reads)
        self.streams = BoundedSemaphore(streams)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"].rstrip("/")
        if path == "/events" and scope["method"] == "POST":
            slots = self.intake
        elif path == "/dashboard/stream":
            slots = self.streams
        elif path == "/dashboard/overview" and scope["method"] == "GET":
            slots = self.overviews
        elif path.lstrip("/").partition("/")[0] in ("events", "dashboard", "metrics", "alerts", "lab"):
            slots = self.reads
        else:
            return await self.app(scope, receive, send)
        if not slots.acquire(blocking=False):
            reply = JSONResponse({"detail": "EventGuard is busy. Retry shortly."}, status_code=503, headers=RETRY)
            return await reply(scope, receive, send)
        try:
            await self.app(scope, receive, send)
        finally:
            slots.release()


async def bounded_body(request: Request):
    # Enforce the actual byte count even for chunked uploads without Content-Length.
    total = 0

    async def receive():
        nonlocal total
        message = await request.receive()
        total += len(message.get("body", b""))
        if total > MAX_BODY:
            raise HTTPException(413, "Webhook exceeds 1 MiB.")
        return message

    bounded = Request(request.scope, receive)
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            body = await bounded.body()
    except TimeoutError:
        raise HTTPException(408, "Webhook upload timed out.") from None
    return bounded, body
