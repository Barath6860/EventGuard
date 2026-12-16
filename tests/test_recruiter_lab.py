from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from threading import Event

from fastapi.testclient import TestClient
import pytest

from backend.app import recruiter
from backend.app.database import get_session
from backend.app.recruiter_calculations import CASES, calculate


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    proof_file = tmp_path / "demo-proof"
    proof_file.write_text("a" * 64, encoding="ascii")
    monkeypatch.setenv("EVENTGUARD_DEMO_PROXY_TOKEN_FILE", str(proof_file))
    monkeypatch.setenv("EVENTGUARD_RECRUITER_CALCULATIONS", "1")
    app = recruiter.create_recruiter_app()

    def no_database():
        pytest.fail("The calculator must never acquire a database session.")

    app.dependency_overrides[get_session] = no_database
    with TestClient(app) as client:
        yield client, {"X-EventGuard-Demo-Proxy": "a" * 64}


def test_fixed_public_calculations_and_boundary(gateway, monkeypatch):
    client, headers = gateway
    path = "/lab-calculation/temporary-503"
    assert client.get(path).status_code == 404
    assert client.get(path, headers={"X-EventGuard-Local-Proxy": "a" * 64}).status_code == 404
    assert client.get(path, headers=list(headers.items()) * 2).status_code == 404
    assert client.post(path, headers=headers).status_code == 405
    assert client.get(path + "?input=invalid", headers=headers).status_code == 400
    assert client.get("/lab-calculation/unknown", headers=headers).status_code == 404
    for case in CASES:
        response = client.get("/lab-calculation/" + case, headers=headers)
        assert response.status_code == 200
        assert len(response.content) < 1024
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["case"] == case
        assert response.json()["kind"] == "live-calculation"
    for path in ("/lab/runs", "/auth/login", "/demo/fault-mode", "/events/example/retry"):
        assert client.post(path, headers=headers).status_code == 404
    monkeypatch.delenv("EVENTGUARD_RECRUITER_CALCULATIONS")
    assert client.get("/lab-calculation/temporary-503", headers=headers).status_code == 404


def test_public_calculation_concurrency_releases_slots(gateway, monkeypatch):
    client, headers = gateway
    first_started, second_started, release = Event(), Event(), Event()

    def paused(case):
        start_marker = first_started if case == "temporary-503" else second_started
        start_marker.set()
        assert release.wait(5)
        return calculate(case)

    monkeypatch.setattr(recruiter, "calculate", paused)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.get, "/lab-calculation/temporary-503", headers=headers)
        second = pool.submit(client.get, "/lab-calculation/window-empty", headers=headers)
        try:
            assert first_started.wait(5) and second_started.wait(5)
            denied = client.get("/lab-calculation/window-empty", headers=headers)
            assert denied.status_code == 429
            assert denied.headers["retry-after"] == "1"
        finally:
            release.set()
        assert first.result().status_code == second.result().status_code == 200
    assert client.get("/lab-calculation/window-empty", headers=headers).status_code == 200


def test_live_results_use_real_policy_without_anomaly_scores():
    temporary = calculate("temporary-503")
    assert temporary["Retryable"]
    for actual, nominal in zip(temporary["Sampled backoff delays (s)"], (1, 2, 4, 8, 16), strict=True):
        assert nominal <= actual <= nominal * 1.25
    assert calculate("transport-timeout")["Retryable"]
    assert not calculate("permanent-400")["Retryable"]
    assert calculate("retry-within-cap")["First scheduled wait (s)"] == 10
    assert not calculate("retry-above-cap")["Automatic retry allowed"]
    assert calculate("retry-above-cap")["Earliest permitted retry (UTC)"]
    assert calculate("window-empty")["Error rate"] is None
    assert calculate("window-sparse")["P95 (ms)"] is None
    metrics = calculate("window-eligible")
    assert metrics["Eligible to score"] and metrics["P95 (ms)"] == 5000
    assert metrics["Error rate"] == 2 / 6 and metrics["Timeout rate"] == metrics["Retry rate"] == 1 / 6
    assert metrics["Anomaly score"] is None
    assert calculate("signature-valid")["Signature matches"]
    assert not calculate("signature-tampered")["Signature matches"]


def test_northflank_nginx_calculation_regex_covers_all_cases():
    template = Path(__file__).resolve().parents[1] / "docker" / "northflank-nginx.conf.template"
    text = template.read_text(encoding="utf-8")
    match = re.search(r'location\s+~\s+"\^(/api/lab-calculation/[^"]+)\$"', text)
    assert match is not None
    pattern = re.compile(r"^" + match.group(1) + r"$")
    for case in CASES:
        assert pattern.fullmatch("/api/lab-calculation/" + case), f"Nginx regex missed {case}"
    for rejected in ("/api/lab-calculation/Upper-1", "/api/lab-calculation/a/b", "/api/lab-calculation/" + "a" * 33):
        assert pattern.fullmatch(rejected) is None
