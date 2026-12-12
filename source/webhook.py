"""Shared protocol for trusted local webhook producers and the intake verifier."""
import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path


TIMESTAMP_HEADER = "X-EventGuard-Timestamp"
SIGNATURE_HEADER = "X-EventGuard-Signature"
KEY_FILENAME = "webhook-signing-key"
ROOT = Path(__file__).resolve().parents[1]
TIMESTAMP_FORMAT = re.compile(r"0|[1-9][0-9]{0,11}")
SIGNATURE_FORMAT = re.compile(r"v1=[0-9a-f]{64}")


def secret_path(*, docker=False):
    configured = os.getenv("EVENTGUARD_WEBHOOK_KEY_FILE")
    if configured:
        return Path(configured)
    directory = (Path(os.getenv("EVENTGUARD_DOCKER_SECRETS_DIR", str(ROOT / ".env.docker-local")))
                 if docker else ROOT / ".env.auth-local")
    return directory / KEY_FILENAME


def load_key(path=None):
    try:
        value = (path if path is not None else secret_path()).read_bytes().strip()
    except OSError:
        raise ValueError("Webhook signing key is unavailable.") from None
    if re.fullmatch(rb"[0-9a-f]{64}", value) is None:
        raise ValueError("Webhook signing key is invalid.")
    return bytes.fromhex(value.decode("ascii"))


def timestamp_policy():
    try:
        max_age = int(os.getenv("EVENTGUARD_WEBHOOK_MAX_AGE", "300"))
        future = int(os.getenv("EVENTGUARD_WEBHOOK_FUTURE_TOLERANCE", "30"))
    except ValueError:
        raise ValueError("Invalid webhook timestamp policy.") from None
    if max_age < 1 or future < 0:
        raise ValueError("Invalid webhook timestamp policy.")
    return max_age, future


def epoch_seconds():
    return int(time.time())


def signature(key, timestamp, body):
    message = timestamp.encode("ascii") + b"." + body
    return "v1=" + hmac.new(key, message, hashlib.sha256).hexdigest()


def json_bytes(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def signed_bytes(body, *, key=None, timestamp=None):
    key = load_key() if key is None else key
    timestamp = str(epoch_seconds() if timestamp is None else timestamp)
    return {"content": body, "headers": {
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: timestamp,
        SIGNATURE_HEADER: signature(key, timestamp, body),
    }}


def signed_json(payload, **options):
    return signed_bytes(json_bytes(payload), **options)


def signature_matches(key, timestamp, body, supplied):
    return hmac.compare_digest(signature(key, timestamp, body), supplied)
