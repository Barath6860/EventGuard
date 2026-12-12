import assert from "node:assert/strict";
import { test } from "node:test";
import { formatTimestamp, readTimezone, saveTimezone, TIMEZONE_KEY } from "../src/data/timezone.js";

test("the display defaults to IST and remembers either selection", () => {
  const values = new Map();
  const storage = { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) };
  assert.equal(readTimezone(storage), "IST");
  saveTimezone(storage, "UTC");
  assert.equal(readTimezone(storage), "UTC");
  saveTimezone(storage, "IST");
  assert.equal(readTimezone(storage), "IST");
  values.set(TIMEZONE_KEY, "unsupported");
  assert.equal(readTimezone(storage), "IST");
  assert.equal(readTimezone({ getItem() { throw new Error("Storage disabled"); } }), "IST");
});

test("the same instant shows the correct offset in both directions", () => {
  const instant = "2026-12-11T17:52:34Z";
  assert.equal(formatTimestamp(instant, "IST", "compact"), "11 Dec · 23:22:34 IST");
  assert.equal(formatTimestamp(instant, "UTC", "compact"), "11 Dec · 17:52:34 UTC");
  assert.equal(formatTimestamp(instant, "IST", "minute", false), "23:22");
  assert.equal(formatTimestamp("2026-12-11T23:22:34+05:30", "UTC"), "17:52:34 UTC");
  assert.equal(formatTimestamp(0, "UTC"), "00:00:00 UTC");
});

test("IST crosses midnight, month end and year end correctly", () => {
  const cases = [
    ["2026-12-11T20:00:00Z", "12 Dec 2026 · 01:30:00 IST"],
    ["2026-11-30T20:00:00Z", "01 Dec 2026 · 01:30:00 IST"],
    ["2026-12-31T20:00:00Z", "01 Jan 2027 · 01:30:00 IST"],
  ];
  for (const [value, expected] of cases) {
    assert.equal(formatTimestamp(value, "IST", "full"), expected);
  }
});

test("invalid and missing timestamps keep the existing dash", () => {
  for (const value of [null, undefined, "", "invalid", new Date(NaN)]) {
    assert.equal(formatTimestamp(value, "IST", "full"), "—");
    assert.equal(formatTimestamp(value, "UTC", "compact"), "—");
  }
});
