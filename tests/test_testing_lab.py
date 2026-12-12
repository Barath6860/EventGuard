import asyncio
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app import auth, testing_lab
from backend.app.lab_evidence import summarize
from backend.app.lab_runner import LabRun
from backend.app.lab_settings import RunOptions, payment_for
from backend.app.lab_traffic import traffic_modes
from receiver import faults
from receiver.main import create_app
from receiver.schemas import PaymentDetails


ORIGIN = "http://127.0.0.1"


@pytest.fixture
def lab_api(monkeypatch):
    app = FastAPI()
    app.include_router(testing_lab.router)
    app.dependency_overrides[auth.require_dashboard_session] = lambda: None

    async def receiver():
        await asyncio.sleep(0)
        return {"available": True, "mode": "normal", "owned": False}

    async def park(run, app):
        while not run.stop:
            await asyncio.sleep(.02)
        run.status = "CANCELLED"

    monkeypatch.setattr(testing_lab, "receiver_state", receiver)
    monkeypatch.setattr(testing_lab, "execute", park)
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 42)) as client:
        yield app, client
        if testing_lab.current is not None and hasattr(app.state, "lab_run"):
            app.state.lab_run.stop = True


def test_disabled_origin_validation_and_interrupted_run(lab_api, monkeypatch):
    _, client = lab_api
    body = {"group": "receiver", "case": "normal"}
    monkeypatch.delenv("EVENTGUARD_TESTING_LAB", raising=False)
    assert client.get("/lab").json()["enabled"] is False
    assert client.post("/lab/runs", json=body).status_code == 404
    monkeypatch.setenv("EVENTGUARD_TESTING_LAB", "1")
    assert client.post("/lab/runs", headers={"Origin": "http://wrong"}, json=body).status_code == 403
    assert client.post("/lab/runs", headers={"Origin": ORIGIN}, json={**body, "extra": True}).status_code == 422
    missing = client.get(f"/lab/runs/{uuid4()}")
    assert missing.status_code == 404 and "interrupted" in missing.json()["detail"]


def test_run_creation_exclusion_progress_and_cancellation(lab_api, monkeypatch):
    app, client = lab_api
    monkeypatch.setenv("EVENTGUARD_TESTING_LAB", "1")
    body = {"group": "receiver", "case": "normal"}
    headers = {"Origin": ORIGIN}
    accepted = client.post("/lab/runs", headers=headers, json=body)
    assert accepted.status_code == 202
    run_id = accepted.json()["id"]
    assert client.get(f"/lab/runs/{run_id}").json()["status"] == "RUNNING"
    assert client.post("/lab/runs", headers=headers, json=body).status_code == 409
    assert client.post(f"/lab/runs/{run_id}/verify", headers=headers).status_code == 409
    assert client.post(f"/lab/runs/{run_id}/cancel", headers=headers).status_code == 200
    assert app.state.lab_run.stop


def test_real_session_required(lab_api, monkeypatch):
    app, client = lab_api
    app.dependency_overrides.clear()
    monkeypatch.setenv("EVENTGUARD_TESTING_LAB", "1")
    assert client.get("/lab").status_code == 401
    assert client.post("/lab/runs", headers={"Origin": ORIGIN},
                       json={"group": "receiver", "case": "normal"}).status_code == 401


@pytest.mark.parametrize("options", [
    {"group": "receiver", "case": "500"},
    {"group": "receiver", "case": "normal", "count": 6},
    {"group": "retry_after", "case": "within_cap", "retry_after": 31},
    {"group": "retry_after", "case": "above_cap", "retry_after": 30},
    {"group": "anomaly", "case": "slow", "count": 9},
])
def test_options_are_bounded(options):
    with pytest.raises(ValidationError):
        RunOptions.model_validate(options)


def test_payment_generation_and_missing_status():
    options = RunOptions(group="receiver", case="normal")
    first, second = LabRun(options), LabRun(options)
    first_payload = payment_for(first.source, 1)
    assert first_payload["payload"]["order_id"] != payment_for(second.source, 1)["payload"]["order_id"]
    assert PaymentDetails.model_validate(first_payload["payload"]).status == "payment_success"
    invalid = payment_for(first.source, 2, invalid=True)
    with pytest.raises(ValidationError) as caught:
        PaymentDetails.model_validate(invalid["payload"])
    assert caught.value.errors()[0]["loc"] == ("status",)
    assert traffic_modes("eligibility", "empty", 6) == []
    assert len(traffic_modes("eligibility", "sparse", 8)) == 3
    assert summarize([], [])["median_ms"] is None


def test_fault_ownership_expiry_and_swagger_compatibility(tmp_path, monkeypatch):
    path = tmp_path / "demo-proof"
    path.write_text("a" * 64, encoding="ascii")
    monkeypatch.setenv("EVENTGUARD_LAB_TOKEN_FILE", str(path))
    clock = [100.0]
    monkeypatch.setattr(faults, "monotonic", lambda: clock[0])
    app = create_app(enable_faults=True)
    owner, other = str(uuid4()), str(uuid4())
    body = {"mode": "unavailable", "source": "lab-unique", "event_key": "test"}
    headers = {"X-EventGuard-Lab": "a" * 64}
    with TestClient(app, client=("127.0.0.1", 1234)) as client:
        assert client.post("/demo/lab-fault", json={"owner": owner, "fault": body}).status_code == 404
        assert client.post("/demo/fault-mode", json=body).status_code == 200
        assert client.post("/demo/lab-fault", headers=headers,
                           json={"owner": owner, "fault": body}).status_code == 409
        assert client.post("/demo/fault-mode", json={"mode": "normal"}).status_code == 200
        assert client.post("/demo/lab-fault", headers=headers, json={
            "owner": owner, "fault": body, "ttl_seconds": 5,
        }).status_code == 200
        assert client.post("/demo/fault-mode", json={"mode": "normal"}).status_code == 409
        assert client.post("/demo/lab-fault", headers=headers, json={
            "owner": other, "fault": {"mode": "normal"},
        }).status_code == 409
        clock[0] += 6
        status = client.get("/demo/lab-fault", headers=headers)
        assert status.json() == {"available": True, "mode": "normal", "owned": False}
        assert client.post("/demo/fault-mode", json=body).status_code == 200
