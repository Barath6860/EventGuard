from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.app import recruiter
from backend.app.database import get_session


def test_public_routes_require_distinct_proxy_proof(tmp_path, monkeypatch):
    path = tmp_path / "demo-proof"
    proof = "a" * 64
    path.write_text(proof, encoding="ascii")
    monkeypatch.setenv("EVENTGUARD_DEMO_PROXY_TOKEN_FILE", str(path))
    app = recruiter.create_recruiter_app()
    touched = []

    def no_db():
        touched.append(True)
        raise AssertionError("Request must be rejected before opening PostgreSQL.")

    app.dependency_overrides[get_session] = no_db
    with TestClient(app) as client:
        assert client.get("/events").status_code == 404
        assert client.get("/events", headers={"X-EventGuard-Local-Proxy": proof}).status_code == 404
        assert client.get("/events", headers=[("X-EventGuard-Demo-Proxy", proof)] * 2).status_code == 404
        headers = {"X-EventGuard-Demo-Proxy": proof}
        assert client.post("/events", headers=headers).status_code == 405
        for route in ("/manual-retry", "/lab", "/api/auth/login", "/openapi.json"):
            assert client.get(route, headers=headers).status_code == 404
    assert not touched


def test_public_transaction_uses_real_postgresql_read_only(database_engine, monkeypatch):
    monkeypatch.setattr(recruiter, "engine", database_engine)
    sessions = recruiter.read_only_session()
    session = next(sessions)
    try:
        assert session.scalar(text("SHOW transaction_read_only")) == "on"
        with pytest.raises(DBAPIError) as error:
            session.execute(text("UPDATE events SET status = status WHERE false"))
        assert error.value.orig.sqlstate == "25006"
    finally:
        sessions.close()
