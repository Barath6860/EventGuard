from secrets import token_bytes
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.main import app
from backend.app.models import DeliveryAttempt, Event
from receiver.models import Order, ProcessedEvent
from source import webhook


NOW = 1_700_000_000
ERROR = {"detail": "Webhook authentication failed."}
MALFORMED = b'{"source":'


@pytest.fixture
def gate(monkeypatch, webhook_key):
    calls = []

    def unexpected_session():
        calls.append(True)
        pytest.fail("A database session was created before webhook authentication.")

    monkeypatch.setattr(webhook, "epoch_seconds", lambda: NOW)
    monkeypatch.setitem(app.dependency_overrides, get_session, unexpected_session)
    return TestClient(app), webhook_key, calls


def test_eventguard_hmac_known_vector():
    assert webhook.signature(bytes([11]) * 20, "1700000000", b"Hi There") == (
        "v1=931b0eed568d243adecea23bdfaea1fa89ca9581f28abf24320ee9d0944d98bb"
    )


@pytest.mark.parametrize("mode", ["missing_both", "missing_signature", "missing_time", "bad_signature_format",
                                  "wrong_key", "bad_timestamp", "changed_bytes", "changed_timestamp",
                                  "duplicate_signature", "duplicate_timestamp", "combined_signature",
                                  "combined_timestamp"])
def test_authentication_precedes_json_and_session(gate, mode):
    client, key, calls = gate
    wire = webhook.signed_bytes(MALFORMED, key=key)
    headers = wire["headers"]
    ts, sig = webhook.TIMESTAMP_HEADER, webhook.SIGNATURE_HEADER
    if mode in ("missing_both", "missing_signature"):
        del headers[sig]
    if mode in ("missing_both", "missing_time"):
        del headers[ts]
    if mode == "bad_signature_format":
        headers[sig] = "v1=not-a-digest"
    if mode == "wrong_key":
        wire = webhook.signed_bytes(MALFORMED, key=token_bytes(32))
    if mode == "bad_timestamp":
        wire = webhook.signed_bytes(MALFORMED, key=key, timestamp="1700000000.0")
    if mode == "changed_bytes":
        wire["content"] += b" "
    if mode == "changed_timestamp":
        headers[ts] = str(NOW - 1)
    if mode.startswith("duplicate"):
        name = sig if mode == "duplicate_signature" else ts
        wire["headers"] = [*headers.items(), (name.lower(), headers[name])]
    if mode.startswith("combined"):
        name = sig if mode == "combined_signature" else ts
        headers[name] += ", " + headers[name]

    response = client.post("/events", **wire)
    assert response.status_code == 401 and response.json() == ERROR
    assert calls == []


def test_signed_malformed_json_reaches_fastapi_validation(gate):
    client, key, calls = gate
    response = client.post("/events", **webhook.signed_bytes(MALFORMED, key=key))
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"
    assert calls == []


@pytest.mark.parametrize("offset,status", [(-301, 401), (-300, 422), (30, 422), (31, 401)])
def test_default_timestamp_boundaries(gate, offset, status):
    client, key, calls = gate
    response = client.post("/events", **webhook.signed_bytes(MALFORMED, key=key, timestamp=NOW + offset))
    assert response.status_code == status
    assert calls == []


def test_timestamp_policy_is_configurable(gate, monkeypatch):
    client, key, _ = gate
    monkeypatch.setenv("EVENTGUARD_WEBHOOK_MAX_AGE", "10")
    monkeypatch.setenv("EVENTGUARD_WEBHOOK_FUTURE_TOLERANCE", "2")
    for offset, status in [(-11, 401), (-10, 422), (2, 422), (3, 401)]:
        assert client.post("/events", **webhook.signed_bytes(
            MALFORMED, key=key, timestamp=NOW + offset,
        )).status_code == status


@pytest.mark.parametrize("bad_key", [None, b"short", b"q" * 64])
def test_unavailable_key_fails_closed(gate, monkeypatch, tmp_path, bad_key):
    client, key, calls = gate
    path = tmp_path / "missing-or-invalid"
    if bad_key is not None:
        path.write_bytes(bad_key)
    monkeypatch.setenv("EVENTGUARD_WEBHOOK_KEY_FILE", str(path))
    response = client.post("/events", **webhook.signed_bytes(MALFORMED, key=key))
    assert response.status_code == 503
    assert response.json() == {"detail": "Webhook authentication is unavailable."}
    assert calls == []


def test_verifier_uses_compare_digest(gate, monkeypatch):
    client, key, _ = gate
    compare = webhook.hmac.compare_digest
    calls = []

    def record(left, right):
        calls.append(compare(left, right))
        return calls[-1]

    monkeypatch.setattr(webhook.hmac, "compare_digest", record)
    assert client.post("/events", **webhook.signed_bytes(MALFORMED, key=key)).status_code == 422
    wrong = webhook.signed_bytes(MALFORMED, key=token_bytes(32))
    assert client.post("/events", **wrong).status_code == 401
    assert calls == [True, False]


def test_invalid_signature_and_json_whitespace_do_not_insert(gate, database_engine):
    client, key, calls = gate
    source = "hmac-test-" + uuid4().hex
    payload = {"source": source, "event_key": "only", "event_type": "payment.succeeded", "payload": {}}
    wire = webhook.signed_json(payload, key=key)
    wire["content"] += b"\n"
    assert client.post("/events", **wire).status_code == 401
    assert client.post("/events", json=payload).json() == ERROR
    assert calls == []
    with Session(database_engine) as db:
        for model in (Event, Order, ProcessedEvent):
            assert db.scalar(select(func.count()).select_from(model).where(model.source == source)) == 0
        assert db.scalar(select(func.count()).select_from(DeliveryAttempt).join(Event).where(Event.source == source)) == 0


def test_lab_is_registered_on_the_real_app_separately_from_webhook_auth():
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 4321)) as client:
        assert client.get("/lab").status_code == 401
        schema = client.get("/openapi.json").json()
        parameters = schema["paths"]["/events"]["post"]["parameters"]
        assert {item["name"] for item in parameters} == {webhook.TIMESTAMP_HEADER, webhook.SIGNATURE_HEADER}
