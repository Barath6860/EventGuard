import argparse
import sys
from pathlib import Path

import httpx

from source.webhook import load_key, secret_path, signed_bytes, signed_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Sign and send a synthetic payment event to local EventGuard.")
    parser.add_argument("event_key", nargs="?", help="Reuse this key when resending the same demo payment.")
    parser.add_argument("--body-file", type=Path, help="Sign and send the exact bytes from a local JSON file.")
    parser.add_argument("--port", type=int, help="Override the local API port.")
    parser.add_argument("--docker", action="store_true", help="Use the Docker gateway and its local signing key.")
    args = parser.parse_args()
    if bool(args.event_key) == bool(args.body_file):
        parser.error("Provide an event key or --body-file.")
    if args.event_key and len(args.event_key) > 124:
        parser.error("Use an event key of at most 124 characters for the sample payment.")
    port = args.port if args.port is not None else 8080 if args.docker else 8000
    if not 1 <= port <= 65535:
        parser.error("--port must be between 1 and 65535.")
    try:
        key = load_key(secret_path(docker=args.docker))
        if args.body_file:
            request = signed_bytes(args.body_file.read_bytes(), key=key)
        else:
            request = signed_json({
                "source": "payment-demo",
                "event_key": args.event_key,
                "event_type": "payment.succeeded",
                "payload": {
                    "order_id": f"ORD-{args.event_key}", "amount": 2000, "currency": "INR",
                    "status": "payment_success",
                },
            }, key=key)
    except (OSError, ValueError) as error:
        print(f"Could not prepare the webhook: {error}", file=sys.stderr)
        return 1
    endpoint = "/api/events" if args.docker else "/events"
    try:
        response = httpx.post(f"http://127.0.0.1:{port}{endpoint}", **request, timeout=5.0, trust_env=False)
    except httpx.RequestError:
        print("Could not reach local EventGuard.", file=sys.stderr)
        return 1

    print(f"HTTP {response.status_code} {response.text}")
    return 0 if response.status_code == 202 else 1


if __name__ == "__main__":
    raise SystemExit(main())
