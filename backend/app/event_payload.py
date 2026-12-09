import hashlib
import json

from fastapi import HTTPException

from backend.app.event_schemas import EventSubmission


MAX_PAYLOAD_BYTES = 64 * 1024



def payload_hash(event: EventSubmission) -> str:
    try:
        encoded = json.dumps(
            event.payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except ValueError as error:
        raise HTTPException(422, "Payload must contain valid JSON values.") from error

    if len(encoded) > MAX_PAYLOAD_BYTES:
        raise HTTPException(422, "Payload must be at most 64 KiB when encoded as JSON.")

    return hashlib.sha256(encoded).hexdigest()
