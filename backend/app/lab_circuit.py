import asyncio
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.lab_runner import Incomplete
from backend.app.models import DEFAULT_DESTINATION
from backend.app.monitoring import list_circuits


def read_circuit():
    with Session(engine) as db:
        return next(view.model_dump(mode="json") for view in list_circuits(db)
                    if view.destination_id == DEFAULT_DESTINATION)


async def wait_circuit(run, check, stage):
    run.status, run.stage = "WAITING_WORKER", stage
    while True:
        await run.tick()
        circuit = await asyncio.to_thread(read_circuit)
        if check(circuit):
            return circuit


def time_of(value):
    return datetime.fromisoformat(value)


def attempts(run):
    return [a for event in run.events for a in event["attempts"]]


async def drain(run, event_ids):
    await run.release()
    return [await run.terminal(event_id) for event_id in event_ids]


async def open_circuit(run, client):
    await run.set_fault({"mode": "unavailable", "wide": True})
    ids = [await run.generate(client) for _ in range(3)]
    opened = await wait_circuit(run, lambda c: c["state"] == "OPEN", "Waiting for three qualifying failures")
    await run.refresh()
    observed = [a for event_id in ids for a in run.event(event_id)["attempts"]]
    run.snapshots["Circuit opened"] = opened
    run.check("Default threshold opens the circuit after three observed HTTP 503 failures",
              opened["failure_count"] == opened["failure_threshold"] == 3
              and len(observed) == 3 and all(a["http_status"] == 503 for a in observed),
              {"circuit": opened, "http_statuses": [a["http_status"] for a in observed]})
    return ids, opened


async def recover(run, ids, opened):
    delivered = await drain(run, ids)
    await run.refresh()
    probes = [a for a in attempts(run) if a["is_circuit_probe"]]
    recovered = await asyncio.to_thread(read_circuit)
    run.snapshots["Circuit closed after recovery"] = recovered
    run.check("Exactly one eligible HTTP 200 probe after cooldown, followed by one order per event",
              len(probes) == 1 and probes[0]["http_status"] == 200
              and time_of(probes[0]["started_at"]) >= time_of(opened["next_probe_at"])
              and recovered["state"] == "CLOSED" and recovered["failure_count"] == 0
              and all(e["confirmed_orders"] == 1 and e["receipt"] for e in delivered),
              {"circuit": recovered, "probe_attempts": probes})


async def neutral_outcomes(run, client):
    bad = await run.generate(client, "bad_request")
    first = await run.terminal(bad)
    await run.release()
    invalid = await run.generate(client, invalid=True)
    second = await run.terminal(invalid)
    closed = await asyncio.to_thread(read_circuit)
    run.check("HTTP 400 and 422 are terminal for their events and leave the circuit CLOSED",
              [e["attempts"][0]["http_status"] for e in (first, second)] == [400, 422]
              and all(e["status"] == "FAILED" and e["attempt_count"] == 1 for e in (first, second))
              and closed["state"] == "CLOSED" and closed["failure_count"] == 0, closed)
    ids, opened = await open_circuit(run, client)
    await run.set_fault({"mode": "bad_request", "wide": True})
    neutral = opened
    for number in (1, 2):
        generation = neutral["generation"]
        neutral = await wait_circuit(
            run, lambda c: c["state"] == "HALF_OPEN" and c["next_probe_at"] and c["generation"] > generation,
            f"Waiting for neutral probe {number} and a new cooldown",
        )
        run.snapshots[f"Neutral probe {number}"] = neutral
    await run.release()
    extra = await run.generate(client)
    final = await run.terminal(extra)
    await run.refresh()
    probes = [a for a in attempts(run) if a["is_circuit_probe"]]
    recovered = await asyncio.to_thread(read_circuit)
    run.check("Two real 400 probes each preserved the failure count, then a valid 200 closed the circuit",
              sorted(a["http_status"] for a in probes if a["http_status"] is not None) == [200, 400, 400]
              and neutral["failure_count"] == opened["failure_count"]
              and recovered["state"] == "CLOSED" and final["confirmed_orders"] == 1,
              {"neutral": neutral, "recovered": recovered, "probes": probes})
    await drain(run, ids)


async def crash_probe(run, ids, opened):
    run.snapshots["Before external worker restart"] = opened
    run.status, run.stage = "WAITING_OPERATOR", "Restart the isolated worker during OPEN, then wait for the probe"
    await run.set_fault({"mode": "post_commit_timeout", "wide": True})
    interrupted = await run.until(
        lambda: next((e for e in run.events if e["receipt"] and any(
            a["outcome"] == "STARTED" and a["is_circuit_probe"] for a in e["attempts"]
        )), None),
        "Interrupt only the isolated probe worker externally once the receipt is stored", "WAITING_OPERATOR",
    )
    run.snapshots["Owned committed probe"] = interrupted
    abandoned = await run.wait_event(interrupted["id"], lambda e: any(
        a["outcome"] == "ABANDONED" and a["is_circuit_probe"] for a in e["attempts"]
    ), "Waiting for the probe lease to expire and be recovered")
    fresh = await wait_circuit(run, lambda c: c["state"] == "OPEN" and c["generation"] > opened["generation"],
                               "Waiting for a fresh cooldown after the abandoned probe")
    final = await drain(run, ids)
    run.snapshots["Abandoned probe recovery"] = fresh
    run.check("Abandoned probe kept its receipt and the replacement worker did not confirm an order twice",
              abandoned["confirmed_orders"] == 1 and all(e["confirmed_orders"] == 1 and e["receipt"] for e in final),
              {"abandoned": abandoned, "circuit": fresh})


async def circuit_demo(run, client, case):
    from backend.app.lab_scenarios import attempt_budget, verify_hold, verify_success

    initial = await asyncio.to_thread(read_circuit)
    if initial["state"] != "CLOSED" or initial["failure_count"] or initial["failure_threshold"] != 3:
        raise Incomplete("Use a healthy isolated receiver and the default three-failure configuration.")
    run.snapshots["Initial circuit"] = initial

    if case == "closed":
        event = await run.terminal(await run.generate(client))
        current = await asyncio.to_thread(read_circuit)
        verify_success(run, event)
        run.check("Healthy delivery keeps the circuit CLOSED", current["state"] == "CLOSED", current)
        return
    if case == "neutral":
        await neutral_outcomes(run, client)
        return
    if case == "default_budget":
        await attempt_budget(run, client, case)
        await run.refresh()
        probes = sorted((a for a in attempts(run) if a["is_circuit_probe"]), key=lambda a: a["attempt_no"])
        completed = sorted(attempts(run), key=lambda a: a["attempt_no"])
        pauses = [(time_of(a["started_at"]) - time_of(completed[a["attempt_no"] - 2]["finished_at"])).total_seconds()
                  for a in probes]
        run.check("Default breaker introduced actual cooldown pauses within the unchanged eight-attempt budget",
                  bool(pauses) and all(p >= initial["cooldown_seconds"] for p in pauses),
                  {"probe_attempt_numbers": [a["attempt_no"] for a in probes], "seconds": pauses})
        # A healthy event supplies a real recovery probe for the next demo.
        await drain(run, [await run.generate(client)])
        return

    held_id = None
    if case == "retry_after":
        held_id = await run.generate(client, "rate_limit", retry_after=28)
        await run.first(held_id)
        await run.release()

    ids, opened = await open_circuit(run, client)
    if case == "deferred":
        waiting_id = await run.generate(client)
        ids.append(waiting_id)
        await asyncio.sleep(2)
        await run.refresh()
        waiting = run.event(waiting_id)
        circuit = await asyncio.to_thread(read_circuit)
        run.check("New signed event accepted with no attempt while OPEN",
                  waiting["status"] == "PENDING" and waiting["wait_reason"] == "circuit"
                  and waiting["attempt_count"] == 0 and not waiting["attempts"] and circuit["deferred_events"] > 0,
                  {"event": waiting, "circuit": circuit})
    if case == "reopens":
        reopened = await wait_circuit(run, lambda c: c["state"] == "OPEN" and c["generation"] > opened["generation"],
                                      "Waiting for one failed probe and a new cooldown")
        await run.refresh()
        probes = [a for a in attempts(run) if a["is_circuit_probe"]]
        run.check("One HTTP 503 probe reopened the circuit with a fresh cooldown",
                  len(probes) == 1 and probes[0]["http_status"] == 503
                  and time_of(reopened["next_probe_at"]) > time_of(opened["next_probe_at"]),
                  {"probes": probes, "circuit": reopened})
        await drain(run, ids)
        return
    if case == "crash":
        await crash_probe(run, ids, opened)
        return
    if case == "concurrent":
        await run.set_fault({"mode": "slow", "wide": True})
        await wait_circuit(run, lambda c: c["state"] == "HALF_OPEN" and c["probe_until"], "Observing a live probe lease")
        await run.refresh()
        in_progress = [a for a in attempts(run) if a["outcome"] == "STARTED"]
        run.check("One probe in progress while competing workers poll", len(in_progress) == 1
                  and in_progress[0]["is_circuit_probe"], in_progress)
    await recover(run, ids, opened)
    if held_id:
        held = await run.terminal(held_id, 2)
        verify_hold(run, held)
        verify_success(run, held)
