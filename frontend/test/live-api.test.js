import assert from "node:assert/strict";
import { test } from "node:test";
import { getAlerts, getEvents, getOverview, receiverDestination, retryEvent } from "../src/data/api.js";
import { recentWindows, retryReason } from "../src/data/monitoring.js";
import { segments } from "../src/data/chart.js";

test("Fetch forwards server filters, paging, cookies and cancellation", async t => {
  const controller = new AbortController();
  t.mock.method(globalThis, "fetch", async (path, options) => {
    assert.equal(path, "/api/events?limit=10&offset=20&status=FAILED&source=payment+demo");
    assert.equal(options.signal, controller.signal);
    assert.equal(options.credentials, "same-origin");
    return Response.json({ items: [], limit: 10, offset: 20, has_more: false });
  });
  const page = await getEvents(10, 20, { status: "FAILED", source: "payment demo", search: "local" }, controller.signal);
  assert.equal(page.has_more, false);
});

test("Session expiration and manual retry conflicts keep their HTTP statuses", async t => {
  const target = new EventTarget();
  t.mock.method(globalThis, "fetch", async (path, options) => {
    if (path.startsWith("/api/alerts")) return Response.json({ detail: "Expired" }, { status: 401 });
    assert.equal(path, "/api/events/event-id/retry");
    assert.deepEqual(JSON.parse(options.body), { expected_attempt_count: 6 });
    return Response.json({ detail: "Event changed" }, { status: 409 });
  });
  globalThis.window = target;
  let expired = false;
  target.addEventListener("eventguard:session-expired", () => { expired = true; });
  try {
    await assert.rejects(getAlerts(), { status: 401 });
    assert.equal(expired, true);
    await assert.rejects(retryEvent("event-id", 6), { status: 409, message: "Event changed" });
  } finally { delete globalThis.window; }
});

test("Malformed successful API responses are rejected", async t => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ items: [] }));
  await assert.rejects(getEvents(), /invalid response/);
});

test("Absent and sparse windows break lines and known zero rates remain points", () => {
  const start = Date.parse("2026-12-11T10:00:00Z");
  const rows = recentWindows([
    { id: "first", window_start: new Date(start).toISOString(), error_rate: 0, p95_latency_ms: null },
    { id: "last", window_start: new Date(start + 120_000).toISOString(), error_rate: 0, p95_latency_ms: 55 },
  ], 3, start + 180_000);
  assert.equal(rows[1].missing, true);
  assert.deepEqual(segments(rows, "error_rate"), [[[0, 0]], [[2, 0]]]);
  assert.deepEqual(segments(rows, "p95_latency_ms"), [[[2, 55]]]);
});

test("Live retry reasons cover holds, lease recovery, terminal errors and limits", () => {
  const event = { status: "FAILED", manual_retry_count: 0, attempt_count: 6,
    attempts: [{ outcome: "ABANDONED", error_type: "lease_expired", finished_at: "2026-12-11T10:00:01Z" }] };
  assert.equal(retryReason(event), "");
  assert.match(retryReason({ ...event, retry_not_before: "2026-12-11T10:00:20Z" }, Date.parse("2026-12-11T10:00:19Z")), /Retry-After/);
  assert.match(retryReason({ ...event, attempts: [{ outcome: "FAILED", retryable: false }] }), /permanent/);
  assert.match(retryReason({ ...event, manual_retry_count: 2 }), /exhausted/);
});

test("one private overview request returns every section and rejects partial snapshots", async t => {
  const controller = new AbortController();
  const snapshot = {
    summary: { total_events: 0, active_alerts: 0,
      totals: { DELIVERED: 0, FAILED: 0, RETRY_SCHEDULED: 0, PENDING: 0, IN_PROGRESS: 0 } },
    events: [], alerts: [], windows: [], circuits: [],
  };
  let response = snapshot;
  const fetch = t.mock.method(globalThis, "fetch", async (path, options) => {
    assert.equal(path, "/api/dashboard/overview?" + new URLSearchParams({ destination: receiverDestination }));
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.signal, controller.signal);
    return Response.json(response);
  });
  assert.deepEqual(await getOverview(controller.signal), snapshot);
  assert.equal(fetch.mock.callCount(), 1);
  for (const key of Object.keys(snapshot)) {
    response = { ...snapshot, [key]: undefined };
    await assert.rejects(getOverview(controller.signal), /invalid response/);
  }
});
