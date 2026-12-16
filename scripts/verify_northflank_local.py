"""Exercise the Northflank images with Docker limits and an isolated TLS PostgreSQL."""

import argparse
import json
import os
import secrets
import subprocess
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from uuid import uuid4

import httpx

from backend.app.passwords import hash_password


def docker(*args):
    return subprocess.check_output(["docker", *map(str, args)], text=True).strip()


def run_until(check, seconds, interval=1):
    expiry = time.monotonic() + seconds
    while time.monotonic() < expiry:
        try:
            if value := check():
                return value
        except (httpx.HTTPError, subprocess.CalledProcessError):
            pass
        time.sleep(interval)
    raise RuntimeError(f"Local smoke check did not reach the expected state in {seconds} seconds.")


def memory(name):
    return {
        "peak_mib": round(int(docker("exec", name, "cat", "/sys/fs/cgroup/memory.peak")) / 2**20, 2),
        "cpu": docker("exec", name, "cat", "/sys/fs/cgroup/cpu.stat"),
        "memory_events": docker("exec", name, "cat", "/sys/fs/cgroup/memory.events"),
    }


READ_ROUTES = ("/api/dashboard/summary", "/api/events?limit=10", "/api/metrics",
               "/api/alerts", "/api/dashboard/circuits")


def reader(base_url, stop):
    statuses = Counter()
    latencies = []
    with httpx.Client(base_url=base_url, timeout=6, trust_env=False) as client:
        while not stop.is_set():
            path = READ_ROUTES[len(latencies) % len(READ_ROUTES)]
            started = time.monotonic()
            try:
                statuses[str(client.get(path).status_code)] += 1
            except httpx.HTTPError:
                statuses["transport_error"] += 1
            latencies.append(time.monotonic() - started)
            stop.wait(0.5)
    return statuses, latencies


def seed_under_reads(core, base_url):
    stop = Event()
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=3) as workers:
        visitors = [workers.submit(reader, base_url, stop) for _ in range(3)]
        try:
            evidence = docker("exec", core, "python", "-m", "source.northflank_demo")
        finally:
            stop.set()
        results = [visitor.result() for visitor in visitors]

    statuses = sum((status for status, _ in results), Counter())
    times = sorted(latency for _, latencies in results for latency in latencies)
    assert len(times) >= 30, "Too few reads overlapped synthetic delivery."
    assert statuses == {"200": len(times)}, f"Unexpected read statuses: {statuses}"
    index = (95 * len(times) + 99) // 100 - 1
    return evidence, {
        "visitors": 3, "requests": len(times), "statuses": dict(statuses),
        "duration_s": round(time.monotonic() - started, 2),
        "p95_ms": round(times[index] * 1_000, 2), "max_ms": round(times[-1] * 1_000, 2),
    }


def tls_negative_checks(core):
    return json.loads(docker("exec", core, "python", "-c", '''
import json
import os
import os
from sqlalchemy import make_url
from sqlalchemy.exc import OperationalError
from backend.app.database import create_database_engine

uri = make_url(os.environ["EVENTGUARD_CLOUD_DB_URI"])
trusted_ca = os.environ["EVENTGUARD_CLOUD_DB_CA"]
results = {}
for label, connection, ca, marker in (
    ("wrong_hostname", uri.set(host="eventguard-db-wrong"), trusted_ca, "does not match host name"),
    ("untrusted_certificate", uri, "/etc/ssl/certs/ca-certificates.crt", "certificate verify failed"),
):
    os.environ["EVENTGUARD_CLOUD_DB_URI"] = connection.render_as_string(hide_password=False)
    os.environ["EVENTGUARD_CLOUD_DB_CA"] = ca
    engine = create_database_engine()
    try:
        with engine.connect():
            raise AssertionError("Unexpected TLS success.")
    except OperationalError as error:
        assert marker in str(error.orig).lower(), label
        results[label] = "rejected"
    finally:
        engine.dispose()
print(json.dumps(results))
'''))


def exercise_recruiter_lab(client, public, admin, db):
    def state():
        return docker("exec", db, "psql", "-U", "eventguard", "-d", "eventguard_cloud",
                      "-Atc", "SELECT (SELECT count(*) FROM events), "
                      "(SELECT count(*) FROM delivery_attempts), (SELECT count(*) FROM receiver.orders), "
                      "(SELECT count(*) FROM receiver.processed_events), "
                      "(SELECT state || ':' || generation FROM destination_circuits LIMIT 1)")

    from backend.app.recruiter_calculations import CASES

    route = "/api/lab-calculation/window-eligible"
    before = state()
    receiver = client.get(admin + "/api/lab").json()["receiver"]
    response = client.get(public + route)
    assert response.status_code == 200, response.status_code
    assert response.json()["values"]["Observed attempts"] == 6
    assert response.json()["values"]["Anomaly score"] is None
    assert response.headers["cache-control"] == "no-store"
    for case in sorted(CASES):
        time.sleep(0.55)
        reply = client.get(public + "/api/lab-calculation/" + case)
        assert reply.status_code == 200, (case, reply.status_code)
        assert reply.json()["case"] == case
    assert client.get(public + "/api/lab-calculation/unknown-999").status_code == 404
    assert client.get(admin + route).status_code == 404
    assert client.post(public + route, json={"case": "test"}).status_code == 405
    assert client.get(public + route + "?input=x").status_code == 400
    for path in ("/api/lab/runs", "/api/lab/reset", "/api/demo/fault-mode", "/api/auth/login",
                 "/api/events/" + "a" * 36 + "/retry", "/api/_recruiter/lab-calculation/window-eligible"):
        assert client.post(public + path).status_code == 404
    assert client.post(public + "/api/events").status_code == 405

    def request():
        started = time.monotonic()
        reply = client.get(public + route)
        return reply.status_code, round((time.monotonic() - started) * 1000, 2), len(reply.content)

    with ThreadPoolExecutor(max_workers=12) as visitors:
        traffic = list(visitors.map(lambda _: request(), range(24)))
    statuses = Counter(code for code, _, _ in traffic)
    assert statuses[429] > 0 and statuses[200] > 0 and set(statuses) == {200, 429}
    time.sleep(3)
    recovery = request()
    assert recovery[0] == 200 and state() == before
    assert client.get(admin + "/api/lab").json()["receiver"] == receiver
    result = {
        "burst_statuses": dict(statuses), "largest_calculation_bytes": max(size for code, _, size in traffic if code == 200),
        "maximum_request_ms": max(latency for _, latency, _ in traffic), "rate_limit_recovery": True,
        "database_and_receiver_unchanged": True,
    }
    if os.getenv("EVENTGUARD_PLAYWRIGHT"):
        browser_run = subprocess.run(["node", "scripts/verify_recruiter_lab_browser.mjs", public],
                                     check=True, text=True, stdout=subprocess.PIPE)
        result["chrome"] = json.loads(browser_run.stdout)
        assert state() == before
        assert client.get(admin + "/api/lab").json()["receiver"] == receiver
    return result


def verify(openssl, output, extended=False, small_web=False, recruiter_lab=False):
    prefix = "eventguard-nf-check-" + uuid4().hex[:8]
    net, db, volume, core, web = (f"{prefix}-{item}" for item in ("net", "db", "data", "core", "web"))
    database_image = "postgres:18-bookworm"
    image_tag = "recruiter-lab" if recruiter_lab else "check"
    core_image = "eventguard-northflank-core:" + image_tag
    web_image = "eventguard-northflank-web:" + image_tag
    with tempfile.TemporaryDirectory(prefix="eventguard-nf-secrets-") as work:
        folder = Path(work)
        private = folder / "private"
        private.mkdir()
        postgres_password, operator_password = secrets.token_hex(24), secrets.token_hex(24)
        salt = secrets.token_bytes(16)
        credentials = {
            "proxy_token": secrets.token_hex(32), "demo_proxy_token": secrets.token_hex(32),
            "lab_token": secrets.token_hex(32), "webhook_signing_key": secrets.token_hex(32),
            "auth_config": json.dumps({"username": "operator", "display_name": "Smoke Operator",
                                      "salt": salt.hex(), "password_digest": hash_password(operator_password, salt).hex(),
                                      "signing_key": secrets.token_hex(32)}),
        }
        for file, value in credentials.items():
            (private / file).write_text(value, encoding="ascii")
        subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-days", "1",
                        "-subj", "/CN=eventguard-db", "-addext", "subjectAltName=DNS:eventguard-db",
                        "-keyout", str(folder / "db.key"), "-out", str(private / "db.crt")],
                       check=True, capture_output=True)
        (folder / "db.env").write_text(f"POSTGRES_USER=eventguard\nPOSTGRES_DB=eventguard_cloud\n"
                                       f"POSTGRES_PASSWORD={postgres_password}\n", encoding="ascii")
        (folder / "core.env").write_text(
            f"EVENTGUARD_CLOUD_DB_URI=postgresql://eventguard:{postgres_password}@eventguard-db:5432/eventguard_cloud\n"
            "EVENTGUARD_CLOUD_DB_CA=/run/secrets/db.crt\n"
            "EVENTGUARD_AUTH_CONFIG=/run/secrets/auth_config\n"
            "EVENTGUARD_PROXY_TOKEN_FILE=/run/secrets/proxy_token\n"
            "EVENTGUARD_DEMO_PROXY_TOKEN_FILE=/run/secrets/demo_proxy_token\n"
            "EVENTGUARD_LAB_TOKEN_FILE=/run/secrets/lab_token\n"
            "EVENTGUARD_WEBHOOK_KEY_FILE=/run/secrets/webhook_signing_key\n"
            "EVENTGUARD_TESTING_LAB=1\nEVENTGUARD_DEMO_FAULTS=1\n"
            f"EVENTGUARD_RECRUITER_CALCULATIONS={int(recruiter_lab)}\n", encoding="ascii")
        mount = f"type=bind,source={private},target=/run/secrets,readonly"
        limits = ["--memory", "512m", "--memory-swap", "512m", "--cpus", "0.2"]
        web_limits = ["--memory", "256m", "--memory-swap", "256m", "--cpus", "0.1"] if small_web else limits
        docker("network", "create", net)
        try:
            docker("volume", "create", volume)
            docker("run", "-d", "--name", db, "--network", net, "--network-alias", "eventguard-db", "--network-alias", "eventguard-db-wrong",
                   *limits, "--env-file", folder / "db.env", "--mount", f"type=volume,source={volume},target=/var/lib/postgresql",
                   "--mount", f"type=bind,source={folder / 'db.key'},target=/tmp/test.key,readonly",
                   "--mount", f"type=bind,source={private / 'db.crt'},target=/tmp/test.crt,readonly",
                   "--entrypoint", "bash", database_image, "-ec",
                   "install -o postgres -m 600 /tmp/test.key /tmp/db.key;"
                   "install -o postgres -m 644 /tmp/test.crt /tmp/db.crt;"
                   "exec docker-entrypoint.sh postgres -c ssl=on -c ssl_key_file=/tmp/db.key -c ssl_cert_file=/tmp/db.crt")
            run_until(lambda: docker("exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "eventguard", "-d", "eventguard_cloud"), 80)
            shared = ["--network", net, "--env-file", folder / "core.env", "--mount", mount]
            docker("run", "--rm", *limits, *shared, core_image, "python", "-m", "alembic", "upgrade", "head")
            docker("run", "-d", "--name", core, "--restart", "on-failure:3", "--network-alias", "eventguard-core",
                   *limits, *shared, core_image)
            run_until(lambda: subprocess.run(["docker", "exec", core, "bash", "docker/northflank-health.sh", "ready"],
                                             capture_output=True).returncode == 0, 230, interval=5)
            cold = memory(core)
            print("Core with three processes is ready.", flush=True)
            docker("run", "-d", "--name", web, "--network", net, *web_limits, "--mount", mount,
                   "-p", "127.0.0.1::8080", "-p", "127.0.0.1::8081", web_image)
            def endpoint(port):
                return "http://" + docker("port", web, str(port)).splitlines()[0]
            public, admin = endpoint(8080), endpoint(8081)
            tls = docker("exec", core, "python", "-c",
                         "from backend.app.database import engine; from sqlalchemy import text; "
                         "c=engine.connect(); print(c.scalar(text('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()')))")
            assert tls == "True"
            tls_rejections = tls_negative_checks(core) if extended else {}
            with httpx.Client(timeout=8, trust_env=False) as client:
                run_until(lambda: client.get(public + "/frontend-health").is_success, 30)
                assert "true" in client.get(public + "/eventguard-mode.js").text
                assert "false" in client.get(admin + "/eventguard-mode.js").text
                for path in ("/api/auth/login", "/api/lab", "/api/events/" + "a" * 36 + "/retry",
                             "/api/_recruiter/events"):
                    assert client.post(public + path).status_code == 404
                assert client.post(public + "/api/events").status_code == 405
                assert client.get(public + "/api/events").status_code == 200
                assert client.get(admin + "/api/events").status_code == 401
                assert client.post(admin + "/api/auth/login", headers={"Origin": admin},
                                   json={"username": "operator", "password": operator_password}).status_code == 200
                assert client.get(admin + "/api/lab").json()["enabled"]
                lab = exercise_recruiter_lab(client, public, admin, db) if recruiter_lab else None
                if lab:
                    print("Public Lab boundary, burst and isolation checks finished.", flush=True)
                if extended:
                    assert client.get(public + "/api/lab", headers={
                        "X-EventGuard-Local-Proxy": "a" * 64, "X-Forwarded-Host": "localhost",
                    }).status_code == 404
                    assert client.get(public + "/api/auth/session").status_code == 404
                    seed, reads = seed_under_reads(core, public)
                else:
                    seed, reads = docker("exec", core, "python", "-m", "source.northflank_demo"), {}
                print("Signed seed and public read checks finished.", flush=True)
                before = client.get(public + "/api/events?limit=50").json()
                assert len(before["items"]) >= 16
                assert len(client.get(public + "/api/metrics").json()["items"]) >= 2
                assert client.get(public + "/api/alerts").json()["items"]
                assert client.get(public + "/api/dashboard/circuits").json()[0]["state"] == "CLOSED"
                steady = {key: memory(value) for key, value in (("core", core), ("postgres", db), ("web", web))}
                # Interrupt only the synthetic test container's worker, then let Docker restart the service.
                docker("exec", core, "bash", "-c", 'kill -KILL "$(cat /tmp/eventguard-worker.pid)"')
                run_until(lambda: int(docker("inspect", "--format", "{{.RestartCount}}", core)) >= 1, 80)
                run_until(lambda: subprocess.run(["docker", "exec", core, "bash", "docker/northflank-health.sh", "ready"],
                                                 capture_output=True).returncode == 0, 230, interval=5)
                after = client.get(public + "/api/events?limit=50").json()
                assert [row["id"] for row in before["items"]] == [row["id"] for row in after["items"]]
            evidence = {"profile": {"vcpu": 0.2, "memory_mib": 512},
                        "web_profile": {"vcpu": 0.1, "memory_mib": 256} if small_web else {"vcpu": 0.2, "memory_mib": 512},
                        "core_cold": cold, "seeded": seed, "resources": steady,
                        "tls_verified": True, "tls_negative_checks": tls_rejections, "concurrent_reads": reads,
                        "private_lab_access": True,
                        "public_write_rejected": True, "public_alerts_verified": True,
                        "persisted_events_after_worker_restart": len(after["items"]), "retained_test_volume": volume}
            if lab:
                evidence["recruiter_lab"] = lab
            output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(evidence, indent=2))
        except Exception:
            for container in (core, web, db):
                subprocess.run(["docker", "logs", "--tail", "35", container], check=False)
                subprocess.run(["docker", "inspect", "--format", "{{json .State}}", container], check=False)
            raise
        finally:
            for container in (web, core, db):
                subprocess.run(["docker", "rm", "-f", container], capture_output=True)
            subprocess.run(["docker", "network", "rm", net], capture_output=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openssl", default="openssl")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--small-web", action="store_true")
    parser.add_argument("--recruiter-lab", action="store_true")
    args = parser.parse_args()
    verify(args.openssl, args.output, args.extended, args.small_web or args.recruiter_lab, args.recruiter_lab)
