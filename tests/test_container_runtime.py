import json

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import auth
from backend.app.database import create_database_engine
from backend.app.event_schemas import EventSubmission
from backend.app.main import app
from backend.worker.delivery import receiver_url
from receiver.faults import FaultConfig, fault_for
from receiver.main import create_app
from starlette.requests import Request


def test_database_and_receiver_identity_stay_separate(monkeypatch, tmp_path):
    monkeypatch.delenv("EVENTGUARD_CONTAINER_MODE", raising=False)
    local = create_database_engine()
    assert (local.url.host, local.url.database, local.url.password) == ("127.0.0.1", "eventguard_dev", None)
    assert receiver_url(8001) == "http://127.0.0.1:8001/demo/receive"
    with pytest.raises(ValueError):
        create_database_engine("eventguard_docker")

    password = tmp_path / "password"
    password.write_text("test-fixture-only", encoding="utf-8")
    monkeypatch.setenv("EVENTGUARD_CONTAINER_MODE", "1")
    monkeypatch.setenv("EVENTGUARD_DB_PASSWORD_FILE", str(password))
    container = create_database_engine()
    assert (container.url.host, container.url.database) == ("postgres", "eventguard_docker")
    assert container.url.password == "test-fixture-only"
    assert receiver_url(8001) == "http://receiver:8001/demo/receive"
    for name in ("eventguard_dev", "eventguard_test"):
        with pytest.raises(ValueError):
            create_database_engine(name)
    local.dispose()
    container.dispose()


def test_container_gateway_needs_proof_and_keeps_session_origin(monkeypatch, tmp_path):
    secret_file = tmp_path / "proxy-token"
    token = "ab" * 32
    secret_file.write_text(token, encoding="utf-8")
    monkeypatch.setenv("EVENTGUARD_CONTAINER_MODE", "1")
    monkeypatch.setenv("EVENTGUARD_PROXY_TOKEN_FILE", str(secret_file))
    salt = bytes(range(16))
    password = "fixture-password-only"
    account = auth.LocalAccount("operator", salt, auth.hash_password(password, salt), bytes(range(32)), "Barath")
    monkeypatch.setattr(auth, "load_account", lambda: account)
    origin = "http://127.0.0.1:8080"
    proof = {"X-EventGuard-Local-Proxy": token}
    with TestClient(app, base_url=origin, client=("172.20.0.5", 8111)) as client:
        assert client.get("/api/auth/session").status_code == 404
        assert client.get("/api/auth/session", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 404
        assert client.get("/api/auth/session", headers={"X-EventGuard-Local-Proxy": "wrong"}).status_code == 404
        assert client.get("/api/auth/session", headers=proof).status_code == 401
        assert client.get("/api/auth/session", headers={**proof, "Host": "untrusted.invalid"}).status_code == 404
        credentials = {"username": "operator", "password": password}
        assert client.post("/api/auth/login", headers={**proof, "Origin": "http://untrusted.invalid"},
                           json=credentials).status_code == 403
        result = client.post("/api/auth/login", headers={**proof, "Origin": origin}, json=credentials)
        assert result.status_code == 200
        cookie = result.headers.get_list("set-cookie")[-1].lower()
        assert "eventguard_docker_session" in cookie and "httponly" in cookie and "samesite=strict" in cookie
        assert auth.COOKIE not in client.cookies
        assert client.get("/api/auth/session", headers=proof).status_code == 200
        assert client.post("/api/auth/renew", headers={**proof, "Origin": origin}).status_code == 200
        assert client.post("/api/auth/logout", headers={**proof, "Origin": origin}).status_code == 204


def test_docker_fault_control_stays_receiver_loopback_only(monkeypatch):
    monkeypatch.setenv("EVENTGUARD_CONTAINER_MODE", "1")
    monkeypatch.setenv("EVENTGUARD_DEMO_FAULTS", "1")
    receiver = create_app(enable_faults=True)
    control = {"mode": "slow", "source": "container-fixture", "event_key": "P1"}
    with TestClient(receiver, client=("172.20.0.5", 8112)) as remote:
        assert remote.post("/demo/fault-mode", json=control).status_code == 404
    with TestClient(receiver, client=("127.0.0.1", 8112)) as local:
        assert local.post("/demo/fault-mode", json=control).status_code == 200

    request = Request({"type": "http", "app": receiver, "client": ("172.20.0.5", 8112)})
    event = EventSubmission(source="container-fixture", event_key="P1",
                            event_type="payment.succeeded", payload={"order_id": "P1"})
    assert fault_for(request, event).mode == "slow"
    assert fault_for(request, event.model_copy(update={"event_key": "other"})) == FaultConfig()
    monkeypatch.setenv("EVENTGUARD_DEMO_FAULTS", "0")
    assert fault_for(request, event) == FaultConfig()


def test_generated_secrets_use_container_compatible_line_endings(monkeypatch, tmp_path):
    from scripts.setup_docker import main

    monkeypatch.setattr("sys.argv", ["setup_docker", "--generate", "--directory", str(tmp_path)])
    main()
    files = {name: (tmp_path / name).read_bytes()
             for name in ("proxy-token", "postgres-password", "local-auth.json", "local-login.json", "webhook-signing-key")}
    for content in files.values():
        assert content.endswith(bytes([10])) and bytes([13]) not in content
    assert len(files["proxy-token"].strip()) == 64
    assert len(bytes.fromhex(files["webhook-signing-key"].decode("ascii").strip())) == 32
    assert files["webhook-signing-key"] != files["proxy-token"]
    saved = json.loads(files["local-auth.json"])
    login = json.loads(files["local-login.json"])
    assert auth.hash_password(login["password"], bytes.fromhex(saved["salt"])).hex() == saved["password_digest"]
    main()
    assert all((tmp_path / name).read_bytes() == content for name, content in files.items())
