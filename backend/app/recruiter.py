"""The cloud demo reuses monitoring reads through a separate, restricted app."""

import hmac
import os
from collections.abc import Iterator
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.auth import require_dashboard_session, require_local
from backend.app.database import engine, get_session
from backend.app.monitoring import router
from backend.app.recruiter_calculations import CASES, calculate


def require_demo_proxy(request: Request) -> None:
    values = request.headers.getlist("X-EventGuard-Demo-Proxy")
    try:
        path = Path(os.environ["EVENTGUARD_DEMO_PROXY_TOKEN_FILE"])
        expected = path.read_bytes().strip()
    except (KeyError, OSError):
        raise HTTPException(404, "Not found.") from None
    if len(values) != 1 or len(expected) != 64 or not hmac.compare_digest(values[0].encode("latin-1"), expected):
        raise HTTPException(404, "Not found.")


def read_only_session() -> Iterator[Session]:
    with Session(engine, info={"recruiter": True}) as session, session.begin():
        session.execute(text("SET TRANSACTION READ ONLY"))
        session.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        yield session


def create_recruiter_app() -> FastAPI:
    demo = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    demo.include_router(router)
    slots = BoundedSemaphore(2)

    @demo.get("/lab-calculation/{case}", dependencies=[Depends(require_demo_proxy)])
    async def lab_calculation(case: str, request: Request, response: Response):
        if os.getenv("EVENTGUARD_RECRUITER_CALCULATIONS") != "1" or case not in CASES:
            raise HTTPException(404, "Calculation unavailable.")
        if request.url.query:
            raise HTTPException(400, "Choose a fixed demonstration without query parameters.")
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "The public Lab is busy. Try again shortly.", headers={"Retry-After": "1"})
        try:
            response.headers["Cache-Control"] = "no-store"
            return {"kind": "live-calculation", "case": case, "values": await run_in_threadpool(calculate, case)}
        finally:
            slots.release()
    demo.dependency_overrides.update({
        require_local: require_demo_proxy,
        require_dashboard_session: require_demo_proxy,
        get_session: read_only_session,
    })
    return demo
