import test from "node:test";
import assert from "node:assert/strict";
import { pollDelay } from "../src/data/pollDelay.js";

function bounds(failures, phase, interval = 5000) {
  return [0, 1].map(value => pollDelay(interval, failures, phase, () => value));
}

test("cold fallback is quick, interrupted streams spread over a wider window", () => {
  assert.deepEqual(bounds(0, "initial"), [0, 1500]);
  assert.deepEqual(bounds(0, "interrupted"), [0, 30000]);
  assert.deepEqual(bounds(0, "interrupted", 650), [0, 3900]);
});

test("polling errors double the window, cap at 30s and reset after success", () => {
  assert.deepEqual(bounds(1), [5000, 10000]);
  assert.deepEqual(bounds(2), [10000, 20000]);
  assert.deepEqual(bounds(3), [15000, 30000]);
  assert.deepEqual(bounds(10000), [15000, 30000]);
  assert.deepEqual(bounds(0), [4000, 6000]);
  assert.deepEqual(bounds(1, "repeat", 650), [2000, 4000]);
});
