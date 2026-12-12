import assert from "node:assert/strict";
import { test } from "node:test";
import { demonstrations, retrySchedule, terminalStates } from "../src/data/lab.js";
import { formatTimestamp } from "../src/data/timezone.js";

test("there are thirteen distinct demonstrations", () => {
  assert.equal(demonstrations.length, 13);
  assert.equal(new Set(demonstrations.map(demo => demo.key)).size, 13);
  assert.ok(demonstrations.every(demo => demo.cases.length > 0));
  assert.deepEqual([...terminalStates], ["PASSED", "FAILED", "INCOMPLETE", "CANCELLED", "INTERRUPTED"]);
});

test("stored delay is identical across timezone selection and jitter is not inferred for Retry-After", () => {
  const attempt = { attempt_no: 2, next_attempt_at: "2026-12-11T20:00:02.300Z",
    finished_at: "2026-12-11T20:00:00Z" };
  const before = retrySchedule(attempt);
  assert.equal(before.nominal, 2);
  assert.equal(before.planned, 2.3);
  assert.ok(Math.abs(before.jitter - .3) < .0001);
  assert.notEqual(formatTimestamp(attempt.next_attempt_at, "IST", "full"),
    formatTimestamp(attempt.next_attempt_at, "UTC", "full"));
  assert.deepEqual(retrySchedule(attempt), before);
  assert.equal(retrySchedule({ ...attempt, retry_not_before: attempt.next_attempt_at }).jitter, null);
  assert.equal(retrySchedule({ ...attempt, next_attempt_at: null }), null);
});
