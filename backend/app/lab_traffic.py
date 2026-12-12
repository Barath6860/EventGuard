import asyncio
from datetime import UTC, datetime, timedelta

from backend.app.lab_evidence import window_evidence
from backend.app.lab_runner import Incomplete
from backend.app.lab_settings import destination
from backend.ml.metrics import window_start


def traffic_modes(group, case, count):
    if group == "eligibility":
        if case in ("empty", "sparse", "normal"):
            return ["normal"] * {"empty": 0, "sparse": 3, "normal": count}[case]
        return ["slow"] * count
    if case == "combined":
        modes = ("slow", "bad_request", "timeout")
        return [modes[index % 3] for index in range(count)]
    return [{"slow": "slow", "errors": "bad_request", "timeouts": "timeout"}[case]] * count


async def wait_until(run, when):
    while datetime.now(UTC) < when:
        await run.tick(.35)


async def observe_traffic(run, client):
    group, case = run.options.group, run.options.case
    default_count = 5 if case == "timeouts" else 6
    modes = traffic_modes(group, case, run.options.count or default_count)
    start = window_start(datetime.now(UTC)) + timedelta(minutes=1)
    end = start + timedelta(minutes=1)
    run.status, run.stage = "WAITING_WINDOW", "Waiting for the next full UTC minute"
    run.snapshots["Selected UTC minute"] = {"start": start, "end": end}
    await wait_until(run, start + timedelta(seconds=.4))
    for mode in modes:
        if datetime.now(UTC) > end - timedelta(seconds=8):
            raise Incomplete("Too little time remained in the selected minute. Try again with an idle queue.")
        event_id = await run.generate(client, mode)
        event = await run.first(event_id)
        attempt = event["attempts"][0]
        code = {"normal": 200, "slow": 200, "bad_request": 400, "timeout": None}[mode]
        valid = attempt["http_status"] == code and start <= datetime.fromisoformat(attempt["finished_at"]) < end
        if mode == "timeout":
            valid = valid and attempt["error_type"] == "timeout"
        elif mode == "slow":
            valid = valid and attempt["duration_ms"] >= 1900
        run.check(f"{event['event_key']}: observed {mode} in the target window", valid,
                  {"http_status": attempt["http_status"], "error_type": attempt["error_type"],
                   "duration_ms": attempt["duration_ms"], "finished_at": attempt["finished_at"]})
        await run.release()
        if mode == "timeout":
            await run.terminal(event_id, 2)

    run.status, run.stage = "WAITING_WINDOW", "Waiting for the metric window to close and the worker to aggregate it"
    await wait_until(run, end)
    expected_eligible = case not in ("empty", "sparse")
    score_deadline = datetime.now(UTC) + timedelta(seconds=38)
    while True:
        await run.tick(1)
        window = await asyncio.to_thread(window_evidence, destination(), start, run.source)
        if window:
            run.windows[:] = [window]
            if window["other_attempts"] or not expected_eligible or window["anomaly_score"]:
                break
            run.stage = "Window stored. Waiting for the deployed model to score it."
        if datetime.now(UTC) >= score_deadline:
            raise Incomplete("No current score or window yet. Check worker telemetry and model readiness. "
                             "On a fresh database, run a normal payment before the empty window.")
    if window["other_attempts"]:
        raise Incomplete("Other receiver traffic shared this destination window. The real measurements are shown. Try again.")
    score = window["anomaly_score"]
    if not expected_eligible:
        observed_count = 0 if case == "empty" else 3
        rates = [window[name] for name in ("error_rate", "timeout_rate", "retry_rate")]
        run.check("Correct observed count, NULL P95, expected rates and no ML classification",
                  window["attempt_count"] == observed_count and window["p95_latency_ms"] is None
                  and not window["eligible"] and not score
                  and rates == ([None] * 3 if case == "empty" else [0] * 3), window)
        return
    run.check("Window is eligible and has a current model score",
              window["eligible"] and score and window["attempt_count"] >= 5, window)
    expected_anomaly = case != "normal"
    if score:
        run.check("Anomalous classification" if expected_anomaly else "Normal classification",
                  score["is_anomaly"] == expected_anomaly,
                  {"score": score["score"], "threshold": score["threshold"],
                   "classification": "Anomaly" if score["is_anomaly"] else "Normal"})
        run.check("Alert matches the stored classification",
                  bool(window["alert"] and window["alert"]["active"]) == score["is_anomaly"], window["alert"])
