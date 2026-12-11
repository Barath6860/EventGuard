import secrets
from datetime import UTC, datetime

import jwt
import pytest
from fastapi.testclient import TestClient

from backend.app import auth
from backend.app.auth import AUDIENCE, COOKIE, COOKIE_PATH, ISSUER, LocalAccount, hash_password
from backend.app.main import app


ORIGIN = "http://127.0.0.1:5173"
PASSWORD = "fixture-only-operator-password"


@pytest.fixture
def local_client(monkeypatch):
    salt = secrets.token_bytes(16)
    account = LocalAccount("operator", salt, hash_password(PASSWORD, salt), secrets.token_bytes(32), "Barath")
    monkeypatch.setattr(auth, "load_account", lambda: account)
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as client:
        yield client, account


def test_jwt_login_session_and_logout(local_client):
    client, _ = local_client
    assert client.get(COOKIE_PATH + "/session").status_code == 401
    response = client.post(COOKIE_PATH + "/login", headers={"Origin": ORIGIN},
                           json={"username": "operator", "password": PASSWORD})
    assert response.status_code == 200
    assert set(response.json()) == {"username", "display_name", "expires_at", "absolute_expires_at"}
    assert response.json()["display_name"] == "Barath"
    header = response.headers.get_list("set-cookie")[-1].lower()
    assert "httponly" in header and "samesite=strict" in header and "path=/;" in header
    assert response.headers["cache-control"] == "no-store"
    assert client.get(COOKIE_PATH + "/session").json() == response.json()
    assert client.post(COOKIE_PATH + "/logout", headers={"Origin": ORIGIN}).status_code == 204
    assert client.get(COOKIE_PATH + "/session").status_code == 401


def test_invalid_inputs_and_cross_origin_sign_in(local_client):
    client, _ = local_client
    valid_shape = {"username": "operator", "password": "incorrect-password"}
    assert client.post(COOKIE_PATH + "/login", headers={"Origin": "https://example.org"}, json=valid_shape).status_code == 403
    assert client.post(COOKIE_PATH + "/login", json=valid_shape).status_code == 403
    assert client.post(COOKIE_PATH + "/login", headers={"Origin": ORIGIN}, json=valid_shape).status_code == 401
    invalid = client.post(COOKIE_PATH + "/login", headers={"Origin": ORIGIN}, json={"password": PASSWORD})
    assert invalid.status_code == 422 and PASSWORD not in invalid.text
    oversized = client.post(COOKIE_PATH + "/login", headers={"Origin": ORIGIN}, content=b"x" * 4097)
    assert oversized.status_code == 413


@pytest.mark.parametrize("invalid", ["expired", "different-key", "different-audience"])
def test_session_rejects_invalid_jwt(local_client, invalid):
    client, account = local_client
    now = datetime.now(UTC)
    active = int(now.timestamp()) - (auth.IDLE_SECONDS if invalid == "expired" else 60)
    expiry = active + auth.IDLE_SECONDS
    claims = {"sub": account.username, "iss": ISSUER, "aud": AUDIENCE if invalid != "different-audience" else "other",
              "iat": active, "active_at": active, "exp": expiry}
    key = secrets.token_bytes(32) if invalid == "different-key" else account.signing_key
    client.cookies.set(COOKIE, jwt.encode(claims, key, algorithm="HS256"))
    assert client.get(COOKIE_PATH + "/session").status_code == 401


@pytest.fixture
def controlled_session(local_client, monkeypatch):
    client, _ = local_client
    started = int(datetime.now(UTC).timestamp())
    clock = [started]
    monkeypatch.setattr(auth, "session_now", lambda: clock[0])
    response = client.post(COOKIE_PATH + "/login", headers={"Origin": ORIGIN},
                           json={"username": "operator", "password": PASSWORD})
    assert response.status_code == 200

    def advance(seconds):
        clock[0] = started + seconds

    return client, response.json(), advance


def test_status_reads_do_not_extend_idle_and_expired_session_cannot_renew(controlled_session):
    client, issued, advance = controlled_session
    advance(auth.IDLE_SECONDS - 1)
    for _ in range(2):
        result = client.get(COOKIE_PATH + "/session")
        assert result.json() == issued
        assert "set-cookie" not in result.headers
    advance(auth.IDLE_SECONDS)
    assert client.get(COOKIE_PATH + "/session").status_code == 401
    assert client.post(COOKIE_PATH + "/renew", headers={"Origin": ORIGIN}).status_code == 401


def test_activity_renews_idle_without_changing_absolute_deadline(controlled_session):
    client, issued, advance = controlled_session
    advance(auth.RENEWAL_INTERVAL_SECONDS - 1)
    result = client.post(COOKIE_PATH + "/renew", headers={"Origin": ORIGIN})
    assert result.json() == issued
    assert "set-cookie" not in result.headers
    advance(auth.IDLE_SECONDS - 120)
    assert client.post(COOKIE_PATH + "/renew", headers={"Origin": "http://elsewhere.test"}).status_code == 403
    result = client.post(COOKIE_PATH + "/renew", headers={"Origin": ORIGIN})
    renewed = result.json()
    assert renewed["expires_at"] > issued["expires_at"]
    assert renewed["absolute_expires_at"] == issued["absolute_expires_at"]
    assert "max-age=3600" in result.headers["set-cookie"].lower()
    advance(auth.IDLE_SECONDS + 1)
    assert client.get(COOKIE_PATH + "/session").json() == renewed


def test_continuous_activity_is_capped_at_eight_hours(controlled_session):
    client, issued, advance = controlled_session
    for elapsed in range(auth.IDLE_SECONDS - 120, auth.ABSOLUTE_SECONDS, auth.IDLE_SECONDS - 120):
        advance(elapsed)
        result = client.post(COOKIE_PATH + "/renew", headers={"Origin": ORIGIN})
        assert result.status_code == 200
        assert result.json()["absolute_expires_at"] == issued["absolute_expires_at"]
    advance(auth.ABSOLUTE_SECONDS - 1)
    response = client.post(COOKIE_PATH + "/renew", headers={"Origin": ORIGIN})
    assert response.json()["expires_at"] == issued["absolute_expires_at"]
    assert "max-age=1" in response.headers["set-cookie"].lower()
    advance(auth.ABSOLUTE_SECONDS)
    assert client.get(COOKIE_PATH + "/session").status_code == 401
    assert client.post(COOKIE_PATH + "/renew", headers={"Origin": ORIGIN}).status_code == 401
