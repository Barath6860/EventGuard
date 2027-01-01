"""Optional local worker interruption exercise. Only manages the worker it starts."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import httpx


BASE = "http://127.0.0.1:8000"


def start_worker():
    # A Windows virtualenv redirector can spawn a child. Start the underlying
    # interpreter directly so the process we own is the actual worker.
    executable = sys.executable
    environment = os.environ.copy()
    if os.name == "nt":
        executable = sys._base_executable
        packages = str(Path(sys.prefix) / "Lib" / "site-packages")
        environment["PYTHONPATH"] = os.pathsep.join(filter(None, (packages, environment.get("PYTHONPATH"))))
    return subprocess.Popen(
        [executable, "-m", "backend.worker.worker", "--workers", "1", "--database", "eventguard_dev", "--receiver-port", "8001"],
        env=environment, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )


def stop_worker(worker, *, crash=False):
    if worker.poll() is not None:
        return
    if crash:
        worker.kill()
    elif os.name == "nt":
        worker.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        worker.send_signal(signal.SIGINT)
    try:
        worker.wait(timeout=15)
    except subprocess.TimeoutExpired:
        worker.kill()
        worker.wait()


def wait_for(client, condition, maximum=110):
    until = time.monotonic() + maximum
    while time.monotonic() < until:
        response = client.get("/lab")
        response.raise_for_status()
        run = response.json()["run"]
        if run and condition(run):
            return run
        time.sleep(.15)
    raise RuntimeError("No matching experiment evidence was observed before the deadline.")


def main():
    print("Stop the standard EventGuard worker with Ctrl+C in its own terminal first.")
    print("This script manages only its own child worker. It will interrupt it after a receiver commit.")
    if input("Type INTERRUPT DEMO WORKER to confirm: ").strip() != "INTERRUPT DEMO WORKER":
        return
    login_path = Path(".env.auth-local/local-login.json")
    credentials = json.loads(login_path.read_text(encoding="utf-8"))
    with httpx.Client(base_url=BASE, timeout=5, trust_env=False, headers={"Origin": BASE}) as client:
        client.post("/api/auth/login", json=credentials).raise_for_status()
        initial = client.get("/lab").json()
        if not initial.get("enabled"):
            raise RuntimeError("Enable Testing Lab before starting the controlled worker.")
        previous = (initial.get("run") or {}).get("id")
        worker = start_worker()
        try:
            print("Open Testing Lab, choose Worker crash recovery → External worker restart, then Run demonstration.")
            run = wait_for(client, lambda r: r["id"] != previous and r["options"]["group"] == "durability"
                           and any(e["status"] == "IN_PROGRESS" and e["receipt"] for e in r["events"]))
            event = run["events"][0]
            print(f"Observed committed receipt for {event['id']} and unfinished attempt. Interrupting owned worker.")
            stop_worker(worker, crash=True)
            worker = start_worker()
            result = wait_for(client, lambda r: r["id"] == run["id"]
                              and r["status"] in ("PASSED", "FAILED", "INCOMPLETE", "CANCELLED"))
            if result["status"] != "PASSED":
                raise RuntimeError(result["stage"])
            print(f"Recovered run {run['id']}. The dashboard contains the abandoned attempt and receipt evidence.")
            input("Press Enter to stop the replacement worker. Then restart your usual worker.")
        finally:
            stop_worker(worker)


if __name__ == "__main__":
    main()
