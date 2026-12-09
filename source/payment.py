import argparse
import sys

import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a synthetic payment event to EventGuard.")
    parser.add_argument("event_key", help="Reuse this key when resending this payment.")
    parser.add_argument("--port", type=int, default=8000, help="Local EventGuard port.")
    args = parser.parse_args()

    event = {
        "source": "payment-demo",
        "event_key": args.event_key,
        "event_type": "payment.succeeded",
        "payload": {
            "order_id": "ORD501",
            "amount": 2000,
            "currency": "INR",
            "status": "payment_success",
        },
    }
    try:
        response = httpx.post(
            f"http://127.0.0.1:{args.port}/events", json=event, timeout=5.0, trust_env=False
        )
    except httpx.RequestError as error:
        print(f"Could not reach local EventGuard: {error}", file=sys.stderr)
        return 1

    print(f"HTTP {response.status_code} {response.text}")
    return 0 if response.status_code == 202 else 1


if __name__ == "__main__":
    raise SystemExit(main())
