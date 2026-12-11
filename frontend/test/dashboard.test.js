import { strict as assert } from "node:assert";
import { test } from "node:test";
import { MODEL, FIXTURES, createMockApi, filterEvents, pageItems, reserveMockRetry, retryReason } from "../src/data/mock.js";
import { segments } from "../src/data/chart.js";

test("event filters combine and pagination keeps distinct IDs", () => {
  const filtered = filterEvents(FIXTURES.events, { status: "DELIVERED", source: "payment-service", event_type: "payment.succeeded" });
  assert.ok(filtered.length > 20);
  assert.ok(filtered.every(row => row.status === "DELIVERED" && row.source === "payment-service"));
  const first = pageItems(filtered, 0, 10);
  const second = pageItems(filtered, 10, 10);
  assert.equal(first.has_more, true);
  assert.equal(new Set([...first.items, ...second.items].map(row => row.id)).size, 20);
  assert.equal(filterEvents(FIXTURES.events, { search: "  EVT_11246 " }).length, 1);
  assert.deepEqual(pageItems([], 0, 10), { items: [], limit: 10, offset: 0, has_more: false });
});

test("mock retry preserves identity and history and reserves one slot", () => {
  const event = FIXTURES.events[1];
  const updated = reserveMockRetry(FIXTURES.events, event.id, event.attempt_count)[1];
  assert.equal(updated.id, event.id);
  assert.equal(updated.status, "RETRY_SCHEDULED");
  assert.equal(updated.manual_retry_count, event.manual_retry_count + 1);
  assert.deepEqual(updated.attempts, event.attempts);
  assert.equal(event.status, "FAILED");
  assert.throws(() => reserveMockRetry(FIXTURES.events, event.id, 0), /changed/);
});

test("concurrent mock retries can reserve exactly one slot", async () => {
  const adapter = createMockApi(FIXTURES, 0);
  const event = FIXTURES.events[1];
  const results = await Promise.allSettled([1, 2].map(() => adapter.retry(event.id, { expected_attempt_count: event.attempt_count })));
  assert.deepEqual(results.map(result => result.status).sort(), ["fulfilled", "rejected"]);
  assert.equal((await adapter.read()).events[1].manual_retry_count, 1);
});

test("retry eligibility distinguishes holds, permanent outcomes and exhausted budgets", () => {
  const eligible = FIXTURES.events[1];
  assert.match(retryReason({ ...eligible, status: "DELIVERED" }), /Already/);
  assert.match(retryReason({ ...eligible, status: "IN_PROGRESS" }), /in progress/);
  assert.match(retryReason({ ...eligible, status: "PENDING" }), /pending delivery/);
  assert.match(retryReason({ ...eligible, status: "RETRY_SCHEDULED" }), /already scheduled/);
  assert.match(retryReason({ ...eligible, retry_not_before: "2026-12-12T10:00:00Z" }), /Retry-After/);
  assert.match(retryReason({ ...eligible, manual_retry_count: 2 }), /exhausted/);
  assert.match(retryReason({ ...eligible, attempts: [{ retryable: false }] }), /permanent/);
});

test("missing metrics are gaps while genuine zeros remain observations", () => {
  assert.deepEqual(segments([{ y: 0 }, { y: null }, { y: 4 }, { y: 2 }], "y"), [[[0, 0]], [[2, 4], [3, 2]]]);
  const missing = FIXTURES.windows.filter(window => !window.eligible);
  assert.deepEqual(missing.map(window => window.attempt_count), [3, 0]);
  assert.ok(missing.every(window => window.p95_latency_ms === null && window.anomaly_score === null));
  assert.ok(FIXTURES.alerts.every(alert => alert.score <= alert.threshold));
  assert.ok(FIXTURES.alerts.some(alert => alert.model_version !== MODEL.version));
});
