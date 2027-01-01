import test from "node:test";
import assert from "node:assert/strict";
import { streamUrl, watchStream } from "../src/data/stream.js";

test("filter scope survives encoding and keeps false", () => {
  const url = streamUrl("events", { source: "A & B", status: "", offset: 0 });
  assert.equal(url, "/api/dashboard/stream?view=events&source=A+%26+B&offset=0");
  assert.equal(streamUrl("alerts", { active: false }), "/api/dashboard/stream?view=alerts&active=false");
});

test("broken and silent streams fall back, retry, and ignore old messages", t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const connections = [], received = [];
  const original = globalThis.EventSource;
  globalThis.EventSource = class {
    constructor() { connections.push(this); }
    addEventListener(type, listener) { this[type] = listener; }
    close() { this.closed = true; }
  };
  t.after(() => { globalThis.EventSource = original; });
  const stop = watchStream("/test", data => received.push(data), () => received.push("fallback"));
  connections[0].onmessage({ data: '"pending"' });
  connections[0].onerror();
  assert.ok(connections[0].closed);
  t.mock.timers.tick(2600);
  connections[0].onmessage({ data: '"old"' });
  connections[1].onmessage({ data: '"delivered"' });
  t.mock.timers.tick(10000);
  connections[1].ping();
  t.mock.timers.tick(11000);
  assert.equal(connections[1].closed, undefined);
  t.mock.timers.tick(9001);
  assert.deepEqual(received, ["pending", "fallback", "delivered", "fallback"]);
  stop();
  t.mock.timers.tick(60000);
  assert.equal(connections.length, 2);
});
