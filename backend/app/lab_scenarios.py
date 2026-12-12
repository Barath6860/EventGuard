from datetime import datetime

from backend.app.lab_runner import Incomplete
from backend.app.lab_traffic import observe_traffic
from backend.app.lab_webhook import verify_webhook


FAULTS = {
    "normal": ("normal", 200), "slow": ("slow", 200),
    "unavailable": ("unavailable", 503), "timeout": ("timeout", None),
    "rate_limit": ("rate_limit", 429), "bad_request": ("bad_request", 400),
    "post_commit": ("post_commit_timeout", None), "invalid": ("normal", 422),
}


def stamp(value):
    return datetime.fromisoformat(value)


def http_trace(event):
    return [
        a["http_status"] if a["http_status"] is not None else a["error_type"] or "in progress"
        for a in event["attempts"]
    ]


def confirmed(event):
    return event["status"] == "DELIVERED" and event["confirmed_orders"] == 1 and bool(event["receipt"])


def verify_success(run, event):
    run.check("Delivered with one confirmed order and one receipt", confirmed(event), {
        "status": event["status"], "attempts": http_trace(event),
        "orders": event["confirmed_orders"], "receipts": int(bool(event["receipt"])),
    })


def verify_hold(run, event):
    first, *retries = event["attempts"]
    hold = first["retry_not_before"]
    run.check("No retry before the stored Retry-After time",
              bool(hold and retries and all(stamp(a["started_at"]) >= stamp(hold) for a in retries)),
              {"hold": hold, "retry_starts": [a["started_at"] for a in retries]})


async def fault_demo(run, client, case):
    mode, expected = FAULTS[case]
    delay = (run.options.retry_after or 10) if case == "rate_limit" else 5 if case == "unavailable" else None
    event_id = await run.generate(client, mode, retry_after=delay, invalid=case == "invalid")
    seen = await run.first(event_id)
    first = seen["attempts"][0]
    run.snapshots["First observed attempt"] = seen
    if expected is None:
        run.check("First attempt is a transport timeout with no HTTP status",
                  first["http_status"] is None and first["error_type"] == "timeout", http_trace(seen))
    else:
        run.check(f"First delivery returns HTTP {expected}", first["http_status"] == expected, http_trace(seen))
    if case in ("unavailable", "rate_limit", "timeout", "post_commit"):
        run.check("First failure is retryable and records a next attempt", first["retryable"] and first["next_attempt_at"],
                  {"retryable": first["retryable"], "next_attempt_at": first["next_attempt_at"]})
        if case == "post_commit":
            receipt = seen["receipt"]
            run.check("Receiver committed before the client-side timeout", receipt and
                      receipt["processed_at"] <= stamp(first["finished_at"]),
                      {"orders": seen["confirmed_orders"], "receipt": receipt})
        await run.release()
        final = await run.terminal(event_id, 2)
        verify_success(run, final)
        if case == "rate_limit":
            verify_hold(run, final)
    elif case in ("bad_request", "invalid"):
        run.check("Terminal failure, one attempt, no retry, order or receipt",
                  seen["status"] == "FAILED" and seen["attempt_count"] == 1 and first["retryable"] is False
                  and not first["next_attempt_at"] and seen["confirmed_orders"] == 0 and not seen["receipt"],
                  {"status": seen["status"], "attempts": seen["attempt_count"], "retryable": first["retryable"],
                   "orders": seen["confirmed_orders"], "receipt": seen["receipt"]})
    else:
        verify_success(run, seen)
        run.check("One automatic delivery" + (" with at least 1900 ms latency" if case == "slow" else ""),
                  seen["attempt_count"] == 1 and not first["is_manual"] and (case != "slow" or first["duration_ms"] >= 1900),
                  {"count": seen["attempt_count"], "duration_ms": first["duration_ms"]})


async def intake_identity(run, client, conflict):
    event_id = await run.generate(client)
    original = run.submissions[0]["request"]
    repeat = {**original, "payload": {**original["payload"], "amount": 2500}} if conflict else original
    response = await run.submit(client, repeat)
    expected = 409 if conflict else 202
    run.check(f"Second intake response is HTTP {expected}", response.status_code == expected, response.json())
    if not conflict:
        run.check("Both submissions returned the original event ID", response.json().get("event_id") == event_id,
                  {"first": event_id, "second": response.json().get("event_id")})
    final = await run.terminal(event_id)
    run.check("Original event and payment retained, one intake row and one attempt",
              len(run.events) == 1 and final["payment"] == original["payload"] and final["attempt_count"] == 1,
              {"event_id": final["id"], "payment": final["payment"], "events": len(run.events),
               "attempts": final["attempt_count"]})
    verify_success(run, final)


async def rollback(run, client):
    first_id = await run.generate(client)
    original = await run.terminal(first_id)
    verify_success(run, original)
    run.snapshots["Before conflicting delivery"] = original
    second_id = await run.generate(client, order=original["order_id"])
    rejected = await run.terminal(second_id)
    original_after = run.event(first_id)
    run.snapshots["After conflicting delivery"] = {"original": original_after, "conflict": rejected}
    run.check("Receiver returns 409 and rolls back the second receipt while the intake and failed attempt remain",
              http_trace(rejected) == [409] and rejected["status"] == "FAILED" and rejected["confirmed_orders"] == 0
              and not rejected["receipt"] and original_after["receipt"] == original["receipt"]
              and original_after["confirmed_orders"] == 1,
              {"attempts": http_trace(rejected), "status": rejected["status"], "orders": rejected["confirmed_orders"],
               "receipt": rejected["receipt"], "original_receipt_count": int(bool(original_after["receipt"]))})


async def attempt_budget(run, client, case):
    event_id = await run.generate(client, "unavailable")
    exhausted = await run.terminal(event_id, 6)
    attempts = exhausted["attempts"]
    run.check("Six automatic HTTP 503 attempts and two manual slots remain", http_trace(exhausted) == [503] * 6
              and all(not a["is_manual"] for a in attempts) and exhausted["status"] == "FAILED"
              and exhausted["manual_retry_count"] == 0, http_trace(exhausted))
    delays = [
        (stamp(a["next_attempt_at"]) - stamp(a["finished_at"])).total_seconds()
        for a in attempts[:5] if a["next_attempt_at"]
    ]
    run.check("Five persisted delays respect the nominal backoff plus up to 25% jitter",
              len(delays) == 5 and all(base <= value <= base * 1.25
                                       for base, value in zip((1, 2, 4, 8, 16), delays)), delays)
    if case in ("exhaust", "default_budget"):
        for number in (7, 8):
            final = await run.terminal(event_id, number, "WAITING_OPERATOR",
                                       f"Open event details and select Retry event for attempt {number}")
        run.check("Eight HTTP 503 attempts, exactly two manual and no slot remaining",
                  http_trace(final) == [503] * 8 and final["manual_retry_count"] == 2
                  and [a["attempt_no"] for a in final["attempts"] if a["is_manual"]] == [7, 8], http_trace(final))
        run.action = "budget_probe"
        await run.until(lambda: run.probe, "Verify the backend rejects attempt nine", "WAITING_OPERATOR")
        await run.refresh()
        run.check("Reservation returned 409 and eight attempts remain", run.probe[0]["status"] == 409
                  and run.event(event_id)["attempt_count"] == 8 and run.event(event_id)["manual_retry_count"] == 2,
                  run.probe)
        return
    await run.release()
    if case == "retry_race":
        run.action = "race"
        await run.until(lambda: len(run.probe) >= 3,
                        "Run the authenticated concurrent reservation check", "WAITING_OPERATOR")
        run.check("Two concurrent reservations returned 202 and 409, and the stale request returned 409",
                  sorted(p["status"] for p in run.probe[:2]) == [202, 409]
                  and run.probe[2]["status"] == 409, run.probe)
        final = await run.terminal(event_id, 7)
    else:
        final = await run.terminal(event_id, 7, "WAITING_OPERATOR",
                                   "Receiver restored. Open event details, select Retry event and confirm.")
    verify_success(run, final)
    run.check("Only one manual slot was used on the original event", final["manual_retry_count"] == 1
              and final["attempt_count"] == 7 and final["attempts"][-1]["is_manual"]
              and final["idempotency_key"] == exhausted["idempotency_key"],
              {"event_id": event_id, "attempt_count": final["attempt_count"],
               "manual_retry_count": final["manual_retry_count"], "idempotency_key": final["idempotency_key"]})


async def above_cap(run, client):
    event_id = await run.generate(client, "rate_limit", retry_after=run.options.retry_after or 35)
    result = await run.terminal(event_id)
    attempt = result["attempts"][0]
    run.check("HTTP 429 stops automatic scheduling above the 30-second cap",
              http_trace(result) == [429] and result["status"] == "FAILED" and attempt["retry_not_before"]
              and not attempt["next_attempt_at"], attempt)
    run.action = "hold_probe"
    await run.until(lambda: run.probe, "Run the early-retry check before the stored hold expires", "WAITING_OPERATOR")
    run.check("Early manual retry was rejected with HTTP 409 and no slot consumed",
              run.probe[0]["status"] == 409 and run.event(event_id)["manual_retry_count"] == 0, run.probe)
    run.action = None
    from datetime import UTC, datetime
    hold = stamp(attempt["retry_not_before"])
    await run.until(lambda: datetime.now(UTC) >= hold, "Waiting for the actual Retry-After hold", "WAITING_WORKER")
    await run.release()
    final = await run.terminal(event_id, 2, "WAITING_OPERATOR", "Hold expired. Open the event and select Retry event.")
    verify_success(run, final)
    verify_hold(run, final)
    run.check("Attempt two was manual", final["attempts"][1]["is_manual"], http_trace(final))


async def healthy(run, client):
    waiting_id = await run.generate(client, "rate_limit", retry_after=22)
    waiting = await run.first(waiting_id)
    due = waiting["attempts"][0]["next_attempt_at"]
    if not due:
        raise Incomplete("The rate-limited payment did not enter retry waiting.")
    run.snapshots["Waiting payment"] = waiting
    healthy_ids = [await run.generate(client) for _ in range(3)]
    healthy_events = [await run.terminal(event_id) for event_id in healthy_ids]
    run.check("Three unrelated healthy payments finished before the scheduled retry was due",
              all(confirmed(e) and http_trace(e) == [200] and
                  stamp(e["attempts"][0]["finished_at"]) < stamp(due) for e in healthy_events),
              {"due": due, "completions": [e["attempts"][0]["finished_at"] for e in healthy_events]})
    await run.release()
    final = await run.terminal(waiting_id, 2)
    verify_success(run, final)
    verify_hold(run, final)


async def durability(run, client):
    event_id = await run.generate(client, "post_commit_timeout")
    unfinished = await run.wait_event(
        event_id, lambda e: e["receipt"] or e["status"] in ("DELIVERED", "FAILED"),
        "Watch for the committed receipt and interrupt only the dedicated demo worker externally",
        "WAITING_OPERATOR",
    )
    run.snapshots["Pre-recovery receipt and attempt"] = unfinished
    interrupted = await run.wait_event(
        event_id, lambda e: any(a["outcome"] in ("ABANDONED", "DELIVERED") for a in e["attempts"]),
        "Waiting for lease expiry and replacement worker, or normal completion",
    )
    if not any(a["outcome"] == "ABANDONED" for a in interrupted["attempts"]):
        raise Incomplete("The worker finished without interruption. Use the controlled external restart procedure.")
    await run.release()
    final = await run.terminal(event_id, 2)
    verify_success(run, final)
    run.check("An unfinished attempt was observed and later abandoned after its lease expired",
              any(a["outcome"] == "ABANDONED" and a["error_type"] == "lease_expired" for a in final["attempts"])
              and bool(unfinished["lease_until"]) and unfinished["attempts"][0]["finished_at"] is None
              and unfinished["confirmed_orders"] == 1 and bool(unfinished["receipt"]), http_trace(final))


async def demonstrate(run, client):
    group, case = run.options.group, run.options.case
    if group in ("receiver", "automatic"):
        await fault_demo(run, client, case)
    elif group == "idempotency" and case == "duplicate_receiver":
        await fault_demo(run, client, "post_commit")
    elif group in ("idempotency", "conflict"):
        await intake_identity(run, client, group == "conflict")
    elif group in ("budget", "concurrent"):
        await attempt_budget(run, client, case)
    elif group == "retry_after" and case == "within_cap":
        await fault_demo(run, client, "rate_limit")
    elif group == "retry_after":
        await above_cap(run, client)
    elif group == "rollback":
        await rollback(run, client)
    elif group in ("anomaly", "eligibility"):
        await observe_traffic(run, client)
    elif group == "healthy":
        await healthy(run, client)
    elif group == "circuit":
        from backend.app.lab_circuit import circuit_demo
        await circuit_demo(run, client, case)
    elif group == "webhook_security":
        await verify_webhook(run, client, case)
    elif group == "durability":
        await durability(run, client)
