import React, { useEffect, useState } from "react";
import { demonstrations, retrySchedule, runStates } from "../data/lab.js";
import { Timestamp } from "../ui/Timezone.jsx";
import { Icon } from "../ui/Icons.jsx";
import { Status } from "../ui/Primitives.jsx";

const labels = {
  submitted: "Submitted", accepted: "Accepted requests", unique_events: "Unique events",
  delivered: "Delivered", failed: "Failed", pending: "Pending", attempts: "Attempts",
  automatic_retries: "Automatic retries", manual_retries: "Manual attempts",
  confirmed_orders: "Confirmed orders", receipts: "Receipts",
  median_ms: "Median latency", p95_ms: "P95 latency",
};

function Countdown({ value, pending = false }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!value || !pending) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, [value, pending]);
  if (!value) return null;
  const seconds = Math.max(0, Math.ceil((Date.parse(value) - now) / 1000));
  return <span className="lab-clock">
    <Timestamp value={value} format="full" />
    {pending && <small>{seconds > 0 ? seconds + " s remaining" : "Awaiting worker pickup or eligibility"}</small>}
  </span>;
}

function Attempts({ event }) {
  return <ol className="lab-timeline" aria-label={"Delivery timeline for " + event.event_key}>
    {event.attempts.map(attempt => {
      const schedule = retrySchedule(attempt);
      return <li key={attempt.attempt_no}>
        <strong>Attempt {attempt.attempt_no} · {attempt.is_manual ? "Manual" : "Automatic"}</strong>
        <span>{attempt.http_status ? "HTTP " + attempt.http_status : "HTTP —"} · {attempt.outcome}
          {attempt.is_circuit_probe ? " · Circuit probe" : ""}
          {attempt.error_type ? " · " + attempt.error_type : ""} · {attempt.duration_ms == null ? "—" : attempt.duration_ms + " ms"}
          {attempt.retryable == null || attempt.outcome === "DELIVERED" ? "" : attempt.retryable ? " · Retryable" : " · Terminal policy"}</span>
        <small>Started <Timestamp value={attempt.started_at} format="full" /> · Finished <Timestamp value={attempt.finished_at} format="full" /></small>
        {schedule && <small>Nominal {schedule.nominal ?? "—"} s · Stored wait {schedule.planned.toFixed(3)} s
          {schedule.jitter == null ? "" : " · Jitter " + schedule.jitter.toFixed(3) + " s"}
          {" · Due "}<Timestamp value={attempt.next_attempt_at} format="full" /></small>}
      </li>;
    })}
  </ol>;
}

function WindowEvidence({ window }) {
  const score = window.anomaly_score;
  const alert = window.alert;
  const rate = value => value == null ? "—" : (value * 100).toFixed(1) + "%";
  return <section className="lab-evidence lab-panel">
    <h3>Destination metric window</h3>
    <p className="secondary"><Timestamp value={window.window_start} format="full" /> – <Timestamp value={window.window_end} format="full" /></p>
    <dl className="lab-stats">
      {Object.entries({
        "Attempts": window.attempt_count, "Errors": rate(window.error_rate), "Timeouts": rate(window.timeout_rate),
        "P95": window.p95_latency_ms == null ? "—" : window.p95_latency_ms + " ms", "Retries": rate(window.retry_rate),
        "Abandoned": window.abandoned_count, "Other traffic": window.other_attempts,
        "Eligibility": window.eligible ? "Eligible" : "Insufficient observations",
        "Classification": score ? score.is_anomaly ? "Anomaly" : "Normal" : "Unscored",
        "Score": score?.score, "Threshold": score?.threshold, "Model": score?.model_version,
      }).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? "—"}</dd></div>)}
    </dl>
        {score && <p>The score is {score.is_anomaly ? "at or below" : "above"} the stored threshold.
      {" Scored "}<Timestamp value={score.scored_at} format="full" /></p>}
    {alert && <p>Alert <code>{alert.id}</code> · {alert.active ? "Active" : "Inactive"}
      {" · Detected "}<Timestamp value={alert.detected_at} format="full" />
      {" · Delay after closure " + alert.delay_ms + " ms"}</p>}
  </section>;
}

function readableValue(value, key, depth = 0) {
  if (typeof value === "string" && /^\d{4}-\d\d-\d\dT\d\d:/.test(value)) {
    return <Timestamp value={value} format="full" />;
  }
  if (value && typeof value === "object" && depth < 4) {
    return <dl className="lab-observed">{Object.entries(value).map(([name, item]) =>
      <div key={name}><dt>{name.replaceAll("_", " ")}</dt><dd>{readableValue(item, name, depth + 1)}</dd></div>)}</dl>;
  }
  if (value == null) return "—";
  return key === "http status" ? "HTTP " + value : typeof value === "object" ? "Open delivery details" : String(value);
}

export function LabEvidence({ run, onSelect, onVerify, busy, recorded = false }) {
  const demonstration = demonstrations.find(item => item.key === run.options.group);
  const subtest = demonstration?.cases.find(item => item[0] === run.options.case);
  const combined = run.events.flatMap(event => event.attempts.filter(a => a.finished_at).map(attempt => ({
    ...attempt, key: event.event_key,
  }))).sort((left, right) => Date.parse(left.finished_at) - Date.parse(right.finished_at));
  const actionTitle = { budget_probe: "Verify ninth reservation is rejected", hold_probe: "Verify early retry is rejected",
    race: "Send competing retry requests" };
  return <section className="lab-results" aria-label={recorded ? "Scenario execution evidence" : "Actual experiment results"}>
    <article className="lab-panel lab-progress" data-run-state={run.status}>
      <div><span className="lab-state">{runStates[run.status] || run.status}</span><h2>{recorded ? "Scenario execution result" : "Experiment progress"}</h2>
        <p>{demonstration?.title} · {subtest?.[1]}</p><p role="status">{run.stage}</p><small>{run.cleanup}</small></div>
      <dl><div><dt>Run ID</dt><dd><code>{run.id}</code></dd></div><div><dt>Started</dt><dd><Timestamp value={run.started_at} format="full" /></dd></div>
        <div><dt>Finished</dt><dd><Timestamp value={run.finished_at} format="full" /></dd></div></dl>
      {run.action && <button type="button" className="button primary" disabled={busy || run.probe.length > 0}
        onClick={onVerify}>{actionTitle[run.action]}</button>}
    </article>
    <section className="lab-panel"><h3>Run totals</h3>
      <dl className="lab-stats">{Object.entries(labels).map(([key, label]) => <div key={key}><dt>{label}</dt>
        <dd>{run.summary[key] == null ? "—" : run.summary[key] + (key.endsWith("_ms") ? " ms" : "")}</dd></div>)}</dl>
      <small>Latency uses this run’s finished, observed attempts, including HTTP failures and timeouts.</small>
    </section>
    {run.events.length > 0 && <section className="lab-panel lab-generated"><h3>Generated events</h3>
      {run.events.map(event => <article className="lab-event" key={event.id}>
        <div className="lab-event-head">
          <div className="lab-event-heading">
            <h4>{event.event_key}</h4>
            <Status value={event.status} />
          </div>
          {onSelect && <button className="button lab-event-action" type="button" aria-label={"Open event details for " + event.event_key}
            onClick={() => onSelect(event.id)}>
            Open event details <Icon name="right" size={15} />
          </button>}
        </div>
        <dl className="lab-event-facts">
          <div><dt>Created</dt><dd><Timestamp value={event.created_at} format="full" /></dd></div>
          <div><dt>Attempts</dt><dd>{event.attempt_count}</dd></div>
          <div><dt>Manual slots left</dt><dd>{event.manual_retry_count == null ? "—" : 2 - event.manual_retry_count}</dd></div>
          <div><dt>Orders / receipts</dt><dd>{event.confirmed_orders == null ? "—" : event.confirmed_orders + " / " + (event.receipt ? 1 : 0)}</dd></div>
          {event.next_attempt_at && <div><dt>Next retry</dt><dd><Countdown value={event.next_attempt_at} pending={!recorded} /></dd></div>}
          {event.retry_not_before && <div><dt>Retry-After hold</dt><dd><Countdown value={event.retry_not_before} pending={!recorded && event.status === "FAILED"} /></dd></div>}
          {event.lease_until && <div><dt>Lease deadline</dt><dd><Timestamp value={event.lease_until} format="full" /></dd></div>}
          {event.receipt && <div><dt>Receipt committed</dt><dd><Timestamp value={event.receipt.processed_at} format="full" /></dd></div>}
        </dl>
        <div className="lab-event-evidence">
          <details><summary>Event and order IDs</summary>
            <dl className="lab-event-ids">
              <div><dt>Event ID</dt><dd><code>{event.id}</code></dd></div>
              <div><dt>Order ID</dt><dd><code>{event.order_id}</code></dd></div>
            </dl>
          </details>
          <details><summary>Delivery timeline and stable key</summary>
            <p><code>{event.idempotency_key}</code></p><Attempts event={event} />
          </details>
        </div>
      </article>)}
    </section>}
    {run.options.group === "healthy" && combined.length > 0 && <section className="lab-panel">
      <h3>Worker completion order</h3><ol className="lab-timeline">
        {combined.map(a => <li key={a.key + a.attempt_no}>{a.key} · Attempt {a.attempt_no} · HTTP {a.http_status ?? "—"}
          <small><Timestamp value={a.finished_at} format="full" /></small></li>)}
      </ol>
    </section>}
    {run.windows.map(window => <WindowEvidence key={window.id} window={window} />)}
    {run.checks.length > 0 && <section className="lab-panel"><h3>Expected versus observed</h3>
      {run.checks.map((check, index) => <details key={index} className="lab-check">
        <summary><span data-pass={check.passed}>{check.passed ? "Passed" : "Failed"}</span> {check.expected}</summary>
        <div>{readableValue(check.observed)}</div>
      </details>)}
    </section>}
    {(run.submissions.length > 0 || run.probe.length > 0) && <section className="lab-panel"><h3>HTTP evidence</h3>
      {[...run.submissions, ...run.probe].map((entry, index) => <details className="lab-check" key={index}>
        <summary>{entry.label || "Payment intake"} · HTTP {entry.status}</summary>
        {recorded ? <p>Recorded HTTP status. Request and response bodies are omitted in the public archive.</p> :
          <pre>{JSON.stringify({ request: entry.request, response: entry.response }, null, 2)}</pre>}
        {entry.response?.next_attempt_at && <p>Scheduled <Timestamp value={entry.response.next_attempt_at} format="full" /></p>}
      </details>)}
    </section>}
    {!!Object.keys(run.snapshots).length && <section className="lab-panel"><h3>Recorded checkpoints</h3>
      {Object.entries(run.snapshots).map(([label, value]) => <details className="lab-check" key={label}>
        <summary>{label}</summary><div>{readableValue(value)}</div>
      </details>)}
    </section>}
  </section>;
}
