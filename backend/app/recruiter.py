"""The cloud demo reuses monitoring reads through a separate, restricted app."""

import hmac
import os
from collections.abc import Iterator
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.auth import require_dashboard_session, require_local
from backend.app.database import engine, get_session
from backend.app.monitoring import router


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
    demo.dependency_overrides.update({
        require_local: require_demo_proxy,
        require_dashboard_session: require_demo_proxy,
        get_session: read_only_session,
    })
    return demo
