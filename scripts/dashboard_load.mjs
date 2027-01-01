// Read a disposable local session only from stdin. Never log the cookie.
import http from "node:http";
import { setTimeout as sleep } from "node:timers/promises";
import { pollDelay } from "../frontend/src/data/pollDelay.js";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const {port, cookie, users, mode} = JSON.parse(input);
if (!Number.isInteger(port) || ![100, 15000].includes(users) ||
    !["streams", "distinct", "shared", "burst"].includes(mode)) throw Error("Invalid local test");
const agent = new http.Agent({keepAlive: true, maxSockets: mode === "streams" ? users : 512, maxFreeSockets: 512});
const codes = {}, latencies = [];
const baseline = performance.now();
const elapsed = () => performance.now() - baseline;
const sections = ["summary", "events", "alerts", "windows", "circuits"];
const held = [];
let first = 0, any = 0, final = 0, started = 0, late = 0, slow = 0;
function read(index) {
  const stream = mode === "streams";
  const target = mode === "shared" ? "http://127.0.0.1:8001/demo/receive" : "local-" + index;
  const path = "/api/dashboard/" + (stream ? "stream?view=overview&" : "overview?") +
    new URLSearchParams({destination: target});
  const start = elapsed();
  return new Promise(resolve => {
    let done = false;
    function finish(code) {
      if (done) return;
      done = true;
      codes[code] = (codes[code] || 0) + 1;
      const duration = elapsed() - start;
      if (code === "ok") {
        latencies.push(duration);
        if (duration > 4000) slow++;
      }
      resolve(code === "ok");
    }
    const req = http.get({host: "127.0.0.1", port, path, agent, headers: {cookie}}, res => {
      if (res.statusCode !== 200) {
        res.resume();
        finish(String(res.statusCode));
        return;
      }
      let body = "";
      function validate(payload) {
        try {
          const data = JSON.parse(payload);
          return sections.every(key => key in data) && Number.isInteger(data.summary.total_events);
        } catch { return false; }
      }
      res.setEncoding("utf8");
      res.on("data", chunk => {
        if (done) return;
        body += chunk;
        if (stream && body.includes("\n\n")) {
          if (body.startsWith("data: ") && validate(body.split("\n\n")[0].slice(6))) {
            held.push(res);
            req.setTimeout(0);
            finish("ok");
          } else {
            finish("invalid");
            res.destroy();
          }
        }
      });
      res.on("end", () => finish(stream ? "ended_without_snapshot" : validate(body) ? "ok" : "invalid"));
      res.on("error", error => finish(error.code || "read_error"));
    });
    req.setTimeout(45000, () => { finish("timeout"); req.destroy(); });
    req.on("error", error => finish(error.code || "network_error"));
  });
}

async function dashboard(index) {
  if (mode === "streams" || mode === "burst") {
    started++;
    if (await read(index)) { first++; any++; final++; }
    return;
  }
  let round = 0, failures = 0, seen = false, success = false;
  while (true) {
    const delay = pollDelay(5000, failures, round ? "repeat" : "interrupted");
    if (elapsed() + delay >= 60000) break;
    await sleep(delay);
    if (elapsed() >= 60000) break;
    if (!round) started++;
    success = await read(index);
    if (elapsed() > 60000) late++;
    if (!round && success) first++;
    seen ||= success;
    failures = success ? 0 : failures + 1;
    round++;
  }
  if (seen) any++;
  if (success) final++;
}
if (mode === "streams") {
  // Ramp handshakes, keeping every successful stream open until all have joined.
  let next = 0;
  await Promise.all(Array.from({length: 100}, async () => {
    while (next < users) await dashboard(next++);
  }));
} else {
  await Promise.all(Array.from({length: users}, (_, i) => dashboard(i)));
}
latencies.sort((a,b) => a-b);
const p95 = latencies[Math.ceil(latencies.length * .95) - 1];
console.log(JSON.stringify({mode, users, started, first, any, final, codes, late, slow,
  elapsed_s: +(elapsed()/1000).toFixed(3), success_p95_ms: p95 == null ? null : Math.round(p95),
  streams_open: held.filter(r => !r.destroyed && !r.complete).length}));
agent.destroy();
