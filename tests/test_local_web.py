from ipaddress import IPv4Address

import pytest
from fastapi.testclient import TestClient

from backend.app import local_web, auth, database
from backend.app.main import app
from source.webhook import signed_json

ORIGIN = "http://127.0.0.1:8080"


@pytest.fixture
def web(tmp_path):
    (tmp_path / "index.html").write_text("dashboard")
    (tmp_path / "eventguard.svg").write_text("<svg/>")
    return local_web.LocalWeb(app, tmp_path)


def test_browser_and_api_paths(web):
    with TestClient(web, base_url=ORIGIN, client=("127.0.0.1", 3456)) as c:
        assert c.get("/").text == "dashboard"
        assert c.get("/overview", headers={"Accept": "text/html"}).text == "dashboard"
        assert c.get("/eventguard.svg").text == "<svg/>"
        assert c.get("/frontend-health").text == "ok"
        assert c.get("/api/health").json() == {"status": "ok"}
        assert c.get("/api/dashboard/stream?view=overview").status_code == 401
        for path in ("/api/unknown", "/api/docs", "/events", "/_recruiter", "/absent.js"):
            assert c.get(path).status_code == 404
        assert c.get("/", headers={"Host": "outside.invalid"}).status_code == 421
        assert c.post("/api/auth/login", content=b"x" * 1048577).status_code == 413


def test_docker_peer_and_login(web, monkeypatch):
    monkeypatch.setenv("EVENTGUARD_CONTAINER_MODE", "1")
    web.bridge = IPv4Address("172.21.0.1")
    salt = bytes(range(16))
    login = {"username": "operator", "password": "test-only-operator"}
    account = auth.LocalAccount("operator", salt, auth.hash_password(login["password"], salt), bytes(32))
    monkeypatch.setattr(auth, "load_account", lambda: account)
    with TestClient(web, base_url=ORIGIN, client=("172.21.0.8", 321)) as c:
        assert c.get("/api/auth/session", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 404
    with TestClient(web, base_url=ORIGIN, client=("172.21.0.1", 321)) as c:
        assert c.post("/api/auth/login", json=login).status_code == 403
        assert c.post("/api/auth/login", json=login, headers={"Origin": ORIGIN}).status_code == 200
        assert c.get("/api/auth/session").status_code == 200


def test_signed_post_through_local_web(web, webhook_key, database_engine, monkeypatch):
    monkeypatch.setattr(database, "engine", database_engine)
    from uuid import uuid4
    from sqlalchemy import delete
    from backend.app.models import Event
    source = str(uuid4())
    data = dict(source=source, event_key="1", event_type="payment.succeeded", payload={"order_id": "1"})
    try:
        with TestClient(web, base_url=ORIGIN, client=("127.0.0.1", 3456)) as c:
            assert c.post("/api/events", json=data).status_code == 401
            result = c.post("/api/events", **signed_json(data))
            assert result.status_code == 202
            assert c.post("/api/events", **signed_json(data)).json()["event_id"] == result.json()["event_id"]
    finally:
        with database_engine.begin() as conn:
            conn.execute(delete(Event).where(Event.source == source))


def test_cloud_refuses_local_entrypoint(monkeypatch):
    monkeypatch.setenv("EVENTGUARD_CLOUD_MODE", "1")
    with pytest.raises(RuntimeError):
        local_web.create_app()


def test_detect_docker_gateway_from_default_route(monkeypatch):
    monkeypatch.setenv("EVENTGUARD_CONTAINER_MODE", "1")
    monkeypatch.delenv("EVENTGUARD_CLOUD_MODE", raising=False)
    routes = "Iface Destination Gateway Flags\neth0 000015AC 00000000 0001\neth1 00000000 010015AC 0003\n"
    monkeypatch.setattr(local_web.Path, "read_text", lambda path: routes)
    assert local_web.bridge_address() == IPv4Address("172.21.0.1")
