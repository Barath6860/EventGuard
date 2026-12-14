#!/usr/bin/env bash
set -euo pipefail
kill -0 "$(cat /tmp/eventguard-worker.pid)"
python -c "import socket, urllib.request; socket.create_connection(('127.0.0.1', 8001), timeout=3).close(); urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"
if [[ "${1:-}" == ready ]]; then
    grep -qx 'if-v2-d98e52d236ac428c' "$EVENTGUARD_MODEL_READY_FILE"
fi
