import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { demonstrations } from "../src/data/lab.js";
import { calculationFor, replayFrame, stepsFor, virtualWait } from "../src/data/recruiter-lab.js";

const raw = readFileSync(new URL("../src/data/recruiter-evidence.json", import.meta.url), "utf8");
const evidence = JSON.parse(raw);

test("all operator scenarios have a sanitized recorded public run", () => {
  assert.equal(demonstrations.length, 14);
  const ids = demonstrations.flatMap(group => group.cases.map(([choice]) => group.key + "_" + choice));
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

test("a replay reveals actual attempts without changing the archive or a second visitor's view", () => {
  const run = evidence.receiver_post_commit;
  const previous = JSON.stringify(run);
  const steps = stepsFor(run);
  assert.equal(replayFrame(run, steps, 0).events.length, 0);
  const first = replayFrame(run, steps, 1);
  assert.equal(first.events[0].attempts[0].error_type, "timeout");
  assert.equal(first.events[0].receipt, null);
  assert.equal(first.checks.length, 0);
  const complete = replayFrame(run, steps, steps.length - 1);
  assert.equal(complete.events[0].confirmed_orders, 1);
  assert.ok(complete.events[0].receipt);
  assert.equal(complete.events[0].attempts[1].http_status, 200);
  assert.equal(replayFrame(run, steps, 0).events.length, 0);
  assert.equal(JSON.stringify(run), previous);
});

test("public archive uses stored anomaly scores and marks sparse windows unscored", () => {
  const window = evidence.anomaly_slow.windows[0];
  assert.ok(Number.isFinite(window.anomaly_score?.score));
  assert.equal(window.anomaly_score.is_anomaly, window.anomaly_score.score <= window.anomaly_score.threshold);
  assert.equal(evidence.eligibility_sparse.windows[0].anomaly_score, null);
  assert.equal(evidence.eligibility_sparse.windows[0].p95_latency_ms, null);
  assert.equal(calculationFor("circuit", "crash"), undefined);
});

test("browser virtual time is independent and cannot permit an early attempt", () => {
  assert.deepEqual(virtualWait(35, 30), { remaining: 5, eligible: false });
  assert.deepEqual(virtualWait(35, 35), { remaining: 0, eligible: true });
  assert.deepEqual(virtualWait(35, 0), { remaining: 35, eligible: false });
});
