import sys
from pathlib import Path
from urllib.request import urlopen


def main() -> None:
    check = sys.argv[1]
    if check == "worker":
        # PID 1 is the worker's exec-form command, rather than an idle shell.
        command = Path("/proc/1/cmdline").read_bytes().split(bytes(1))
        if b"backend.worker.worker" not in command:
            raise SystemExit(1)
        import psycopg
        group = Path("/tmp/eventguard-worker-group").read_text().strip()
        password = Path("/run/secrets/postgres_password").read_text().strip()
        with psycopg.connect(host="postgres", dbname="eventguard_docker", user="eventguard",
                             password=password, connect_timeout=2) as db:
            active, expected = db.execute(
                "SELECT count(*), max(expected) FROM worker_heartbeats "
                "WHERE group_id = %s AND seen_at >= now() - interval '20 seconds'", (group,)
            ).fetchone()
        if not active or active < expected:
            raise SystemExit(1)
        return
    with urlopen(check, timeout=2) as response:
        if response.status != 200:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
