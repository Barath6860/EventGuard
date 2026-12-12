from secrets import token_bytes

from backend.app.lab_runner import Incomplete
from backend.app.lab_settings import payment_for
from source import webhook


def one_confirmation(event):
    return (event["status"] == "DELIVERED" and event["attempt_count"] == 1
            and event["confirmed_orders"] == 1 and bool(event["receipt"]))


async def verify_webhook(run, client, case):
    original = payment_for(run.source, 1)
    changed = {**original, "payload": {**original["payload"], "amount": 2500}}
    now = webhook.epoch_seconds()
    age, tolerance = webhook.timestamp_policy()
    wire = webhook.signed_json(original, timestamp=now - 1 if case == "duplicate" else now)

    if case in ("valid", "duplicate", "conflict"):
        first = await run.submit(client, original, wire=wire)
        run.check("Signed payment returns HTTP 202", first.status_code == 202, first.status_code)
        if first.status_code != 202:
            return
        event_id = first.json()["event_id"]

        if case == "duplicate":
            repeat = await run.submit(client, original, wire=wire)
            fresh = await run.submit(client, original)
            run.check("Identical and freshly signed replays return HTTP 202 with the original ID",
                      repeat.status_code == fresh.status_code == 202
                      and repeat.json().get("event_id") == fresh.json().get("event_id") == event_id,
                      [repeat.json(), fresh.json()])
        elif case == "conflict":
            conflict = await run.submit(client, changed)
            run.check("Valid signature with changed content returns HTTP 409",
                      conflict.status_code == 409, conflict.json())

        final = await run.terminal(event_id)
        run.check("One event, one successful attempt, one order and one receipt",
                  len(run.events) == 1 and one_confirmation(final) and final["payment"] == original["payload"],
                  {"event_id": event_id, "events": len(run.events), "attempts": final["attempt_count"],
                   "orders": final["confirmed_orders"], "receipts": int(bool(final["receipt"])),
                   "amount": final["payment"]["amount"]})
        return

    body = original
    if case == "missing":
        del wire["headers"][webhook.SIGNATURE_HEADER]
    elif case == "invalid_signature":
        wire = webhook.signed_json(original, key=token_bytes(32), timestamp=now)
    elif case == "tampered":
        body = changed
        wire["content"] = webhook.json_bytes(changed)
    elif case == "expired":
        wire = webhook.signed_json(original, timestamp=now - age - 1)
    elif case == "future":
        wire = webhook.signed_json(original, timestamp=now + tolerance + 60)
    elif case == "invalid_payload":
        body = {**original, "payload": []}
        wire = webhook.signed_json(body)
    else:
        raise Incomplete("Unknown webhook demonstration.")

    expected = 422 if case == "invalid_payload" else 401
    response = await run.submit(client, body, wire=wire)
    await run.refresh()
    run.check(f"Intake rejects the request with HTTP {expected}", response.status_code == expected, response.json())
    run.check("Rejected before persistence. No event, attempt, order or receipt for this run",
              not run.events, {"events": len(run.events),
                               "attempts": sum(len(e["attempts"]) for e in run.events),
                               "orders": sum(e["confirmed_orders"] for e in run.events),
                               "receipts": sum(bool(e["receipt"]) for e in run.events)})
