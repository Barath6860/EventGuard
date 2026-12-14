#!/usr/bin/env bash
set -euo pipefail

if (( $# )); then
    exec "$@"
fi

python -m alembic current --check-heads
rm -f "$EVENTGUARD_MODEL_READY_FILE" /tmp/eventguard-worker.pid
children=()

shutdown() {
    trap '' TERM INT
    for pid in "${children[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
    for pid in "${children[@]}"; do wait "$pid" 2>/dev/null || true; done
}
trap 'shutdown; exit 0' TERM INT

python -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers --no-access-log &
children+=("$!")
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers --no-access-log &
children+=("$!")
python -m backend.worker.worker &
children+=("$!")
printf '%s\n' "$!" > /tmp/eventguard-worker.pid

# If any essential process exits, stop its siblings and let the platform restart.
set +e
wait -n "${children[@]}"
shutdown
exit 1
