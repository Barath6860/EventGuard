import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { demonstrations } from "../src/data/lab.js";
import { calculationFor, formatRecordedRun, virtualWait } from "../src/data/recruiter-lab.js";
import {
  MAX_SESSION_RUNS,
  appendDemoExecution,
  buildDemoState,
  createSessionExecution,
  filterDemoAlerts,
  filterDemoEvents,
  mergeCircuits,
  mergePaginatedItems,
  mergeSummary,
  mergeWindows,
  summarizeObservedAttempts,
} from "../src/data/demo-session.js";

const raw = readFileSync(new URL("../src/data/recruiter-evidence.json", import.meta.url), "utf8");
const evidence = JSON.parse(raw);

test("all 49 operator scenarios across 14 groups have a sanitized recorded public run", () => {
  assert.equal(demonstrations.length, 14);
  const ids = demonstrations.flatMap(group => group.cases.map(([choice]) => group.key + "_" + choice));
  assert.equal(ids.length, 49);
  assert.equal(ids.length, Object.keys(evidence).length);
  for (const key of ids) {
    const row = evidence[key];
    assert.ok(row?.profile, key);
    assert.ok(row.finished_at, key);
    assert.equal(row.id, key);
  }
  assert.doesNotMatch(raw, /https?:\/\/|\b(?:testing-lab-[a-f0-9]{32}|v1=[a-f0-9]{64})\b|signing_key|proxy_token|password/i);
  assert.ok(Buffer.byteLength(raw) < 160_000);
});

test("formatRecordedRun displays final scenario evidence directly without replay hiding", () => {
  const run = evidence.receiver_post_commit;
  const formatted = formatRecordedRun(run);
  assert.equal(formatted.status, "PASSED");
  assert.equal(formatted.events[0].confirmed_orders, 1);
  assert.ok(formatted.events[0].receipt);
  assert.equal(formatted.events[0].attempts[1].http_status, 200);
  assert.match(formatted.cleanup, /no database write/i);
});

test("session executions synchronize summary, events, metrics and alerts without duplicating or fabricating alerts", () => {
  const now = Date.parse("2026-12-15T12:00:30Z");
  const badExec = createSessionExecution(evidence.receiver_bad_request, 1, now);
  const rejectedExec = createSessionExecution(evidence.webhook_security_tampered, 2, now + 1000);
  const normalWinExec = createSessionExecution(evidence.eligibility_normal, 3, now + 2000);
  const occupied = new Set([Date.parse(normalWinExec.recordedWindow.window_start)]);
  const slowAnomalyExec = createSessionExecution(evidence.anomaly_slow, 4, now + 3000, occupied);

  let executions = [];
  executions = appendDemoExecution(executions, badExec);
  executions = appendDemoExecution(executions, badExec); // duplicate executionId ignored
  executions = appendDemoExecution(executions, rejectedExec);
  executions = appendDemoExecution(executions, normalWinExec);
  executions = appendDemoExecution(executions, slowAnomalyExec);

  assert.equal(executions.length, 4);
  const state = buildDemoState(executions);

  // bad_request (1 FAILED) + tampered (0 persisted) + eligibility_normal (6 DELIVERED) + anomaly_slow (6 DELIVERED)
  assert.equal(state.events.length, 13);
  assert.equal(state.statusCounts.FAILED, 1);
  assert.equal(state.statusCounts.DELIVERED, 12);
  assert.equal(state.events.at(-1).failure_reason, "HTTP 400 Bad Request (permanent policy failure)");

  // Only anomaly_slow triggers an active alert; bad_request (1 failed) and eligibility_normal do NOT.
  assert.equal(state.alerts.length, 1);
  assert.equal(state.activeAlertCount, 1);
  assert.equal(state.alerts[0].score <= state.alerts[0].threshold, true);
  assert.equal(state.alerts[0].associated_events.length, 6);

  // bad_request has 1 observed attempt -> sparse window (p95 null, eligible false, no anomaly_score)
  const sparse = state.windows.find(item => item.id === "demo-session-agg");
  assert.equal(sparse.attempt_count, 1);
  assert.equal(sparse.error_rate, 1);
  assert.equal(sparse.p95_latency_ms, null);
  assert.equal(sparse.eligible, false);
  assert.equal(sparse.anomaly_score, null);

  // Merged summary and paginated events preserve distinct IDs
  const summary = mergeSummary(
    { total_events: 16, active_alerts: 1, totals: { DELIVERED: 15, FAILED: 1, RETRY_SCHEDULED: 0, PENDING: 0, IN_PROGRESS: 0 } },
    state,
  );
  assert.equal(summary.total_events, 29);
  assert.equal(summary.totals.DELIVERED, 27);
  assert.equal(summary.totals.FAILED, 2);
  assert.equal(summary.active_alerts, 2);

  const failedOnly = filterDemoEvents(state.events, { status: "FAILED" });
  assert.equal(failedOnly.length, 1);
  const page = mergePaginatedItems(failedOnly, 0, 10, { items: [{ id: "db-failed" }], has_more: false });
  assert.equal(page.items.length, 2);
  assert.equal(new Set(page.items.map(item => item.id)).size, 2);
});

test("repeated scenario runs create distinct session records and stay bounded", () => {
  const now = Date.parse("2026-12-15T12:10:00Z");
  let executions = [];
  for (let i = 1; i <= MAX_SESSION_RUNS + 5; i += 1) {
    executions = appendDemoExecution(executions, createSessionExecution(evidence.receiver_normal, i, now + i * 100));
  }
  assert.equal(executions.length, MAX_SESSION_RUNS);
  const state = buildDemoState(executions);
  assert.equal(state.events.length, MAX_SESSION_RUNS);
  assert.equal(new Set(state.events.map(item => item.id)).size, MAX_SESSION_RUNS);
});

test("metric summarization enforces MIN_ATTEMPTS = 5 and excludes ABANDONED from observed attempts", () => {
  const sparse = summarizeObservedAttempts([
    { attempt_no: 1, outcome: "ABANDONED", duration_ms: null, http_status: null, error_type: "lease_expired" },
    { attempt_no: 2, outcome: "DELIVERED", duration_ms: 120, http_status: 200, error_type: null },
    { attempt_no: 1, outcome: "FAILED", duration_ms: 500, http_status: 503, error_type: "http_error" },
  ]);
  assert.equal(sparse.abandoned_count, 1);
  assert.equal(sparse.attempt_count, 2);
  assert.equal(sparse.p95_latency_ms, null);
  assert.equal(sparse.eligible, false);

  const eligible = summarizeObservedAttempts([
    { attempt_no: 1, outcome: "DELIVERED", duration_ms: 100, http_status: 200, error_type: null },
    { attempt_no: 1, outcome: "DELIVERED", duration_ms: 200, http_status: 200, error_type: null },
    { attempt_no: 1, outcome: "DELIVERED", duration_ms: 300, http_status: 200, error_type: null },
    { attempt_no: 1, outcome: "FAILED", duration_ms: 400, http_status: 503, error_type: "http_error" },
    { attempt_no: 2, outcome: "DELIVERED", duration_ms: 500, http_status: 200, error_type: null },
  ]);
  assert.equal(eligible.attempt_count, 5);
  assert.equal(eligible.p95_latency_ms, 500);
  assert.equal(eligible.error_rate, 0.2);
  assert.equal(eligible.retry_rate, 0.2);
  assert.equal(eligible.eligible, true);
});

test("public archive uses stored anomaly scores and marks sparse windows unscored", () => {
  const window = evidence.anomaly_slow.windows[0];
  assert.ok(Number.isFinite(window.anomaly_score?.score));
  assert.equal(window.anomaly_score.is_anomaly, window.anomaly_score.score <= window.anomaly_score.threshold);
  assert.equal(evidence.eligibility_sparse.windows[0].anomaly_score, null);
  assert.equal(evidence.eligibility_sparse.windows[0].p95_latency_ms, null);
  assert.equal(calculationFor("circuit", "crash"), undefined);
  assert.equal(filterDemoAlerts([], { active: "true" }).length, 0);
  assert.equal(mergeWindows([], []).length, 0);
  assert.equal(mergeCircuits([], null).length, 0);
});

test("browser virtual time is independent and cannot permit an early attempt", () => {
  assert.deepEqual(virtualWait(35, 30), { remaining: 5, eligible: false });
  assert.deepEqual(virtualWait(35, 35), { remaining: 0, eligible: true });
  assert.deepEqual(virtualWait(35, 0), { remaining: 35, eligible: false });
});
