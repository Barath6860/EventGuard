// Requires a running Compose stack and a local Playwright installation.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { pathToFileURL } from "node:url";
import { signedWebhook } from "./webhook_request.mjs";

const output = resolve(process.env.EVENTGUARD_DOCKER_EVIDENCE || "docs/milestone-17-evidence");
const base = new URL(process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:8080/");
assert.equal(base.hostname, "127.0.0.1");
const secretDir = process.env.EVENTGUARD_DOCKER_SECRETS_DIR || ".env.docker-local";
const source = "docker-e2e-" + randomUUID().slice(0, 12);
const detector = "if-v2-d98e52d236ac428c";
const destination = "http://receiver:8001/demo/receive";
const threshold = -0.018367479674222253;
const results = {};
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

function docker(...arguments_) {
  return execFileSync("docker", arguments_, { encoding: "utf8", timeout: 180_000 }).trim();
}

const compose = (...arguments_) => docker("compose", ...arguments_);
const sql = statement => compose("exec", "-T", "postgres", "psql", "-U", "eventguard", "-d", "eventguard_docker",
  "-X", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", statement);
const endpoint = path => new URL("/api" + path, base).href;
assert.equal(sql("SELECT current_database()"), "eventguard_docker");
assert.equal(await (await fetch(new URL("/frontend-health", base))).text(), "ok");
assert.equal(sql("SELECT version_num FROM alembic_version"), "0010_worker_health");
mkdirSync(output, { recursive: true });

function fault(mode, event_key, retry_after) {
  const body = mode === "normal" ? { mode } : { mode, source, event_key, ...(retry_after === undefined ? {} : { retry_after }) };
  const command = "import sys; from urllib.request import Request, urlopen; " +
    "print(urlopen(Request('http://127.0.0.1:8001/demo/fault-mode', data=sys.argv[1].encode(), " +
    "headers={'Content-Type':'application/json'}), timeout=5).read().decode())";
  return JSON.parse(compose("exec", "-T", "receiver", "python", "-c", command, JSON.stringify(body)));
}

async function until(getValue, condition, label, timeout = 70_000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = await getValue();
    if (condition(value)) return value;
    await wait(300);
  }
  throw new Error("Timed out waiting for " + label);
}

async function submit(key) {
  const body = { source, event_key: key, event_type: "payment.succeeded",
    payload: { order_id: source + "-" + key, amount: 2000, currency: "INR", status: "payment_success" } };
  const response = await fetch(endpoint("/events"), { method: "POST", ...signedWebhook(body, secretDir) });
  assert.equal(response.status, 202);
  return { key, id: (await response.json()).event_id };
}

const { chromium, devices } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const account = JSON.parse(readFileSync(process.env.EVENTGUARD_LOGIN_FILE || resolve(secretDir, "local-login.json")));
const browser = await chromium.launch({ executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
const page = await context.newPage();
const errors = [];
page.on("pageerror", error => errors.push(error.message));
const screenshot = (activePage, name) => activePage.screenshot({ path: resolve(output, name + ".png"), animations: "disabled" });
const drawer = page.getByRole("dialog", { name: "Event details" });
let backendStopped = false;

async function signIn(target) {
  await target.getByLabel("Username", { exact: true }).fill(account.username);
  await target.getByLabel("Password", { exact: true }).fill(account.password);
  await target.getByRole("button", { name: "Sign in", exact: true }).click();
  await target.locator(".summary-card").first().waitFor();
  assert.equal(new URL(target.url()).hash, "#overview");
}

async function eventDetail(event) {
  const response = await page.request.get(endpoint("/events/" + event.id));
  assert.equal(response.status(), 200);
  return response.json();
}

const untilStatus = (event, value) => until(() => eventDetail(event), row => row.status === value, event.key + " " + value);

async function openEvent(event) {
  await page.getByRole("button", { name: event.key, exact: true }).click();
  await drawer.getByRole("heading", { name: event.key, exact: true }).waitFor();
}
async function closeEvent() {
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });
}

function snapshot(alertId) {
  return JSON.parse(sql("SELECT json_build_object(" +
    "'events', (SELECT json_agg(e.id ORDER BY e.id) FROM events e WHERE e.source='" + source + "')," +
    "'attempts', (SELECT json_agg(a.id ORDER BY a.id) FROM delivery_attempts a JOIN events e ON e.id=a.event_id WHERE e.source='" + source + "')," +
    "'orders', (SELECT json_agg(o.order_id ORDER BY o.order_id) FROM receiver.orders o WHERE o.source='" + source + "')," +
    "'receipts', (SELECT json_agg(p.event_key ORDER BY p.event_key) FROM receiver.processed_events p WHERE p.source='" + source + "')," +
    "'alert', (SELECT score_id FROM anomaly_alerts WHERE score_id='" + alertId + "')," +
    "'window', (SELECT window_id FROM anomaly_scores WHERE id='" + alertId + "')," +
    "'model', (SELECT model_version FROM anomaly_scores WHERE id='" + alertId + "' AND model_version='" + detector + "'))"));
}

try {
  fault("normal");
  await page.goto(new URL("#events", base).href);
  assert.equal((await page.request.get(endpoint("/events"))).status(), 401);
  await signIn(page);
  const cookie = (await context.cookies()).find(item => item.name === "eventguard_docker_session");
  assert.ok(cookie?.httpOnly && cookie.sameSite === "Strict");
  const firstSession = await (await page.request.get(endpoint("/auth/session"))).json();
  await wait(16_000);
  const [renewed] = await Promise.all([
    page.waitForResponse(endpoint("/auth/renew")),
    page.getByRole("link", { name: "Events", exact: true }).click(),
  ]);
  assert.equal(renewed.status(), 200);
  const session = await renewed.json();
  assert.ok(Date.parse(session.expires_at) > Date.parse(firstSession.expires_at));
  assert.equal(session.absolute_expires_at, firstSession.absolute_expires_at);

  await page.getByLabel("Source filter").fill(source);
  await page.getByRole("button", { name: "Apply filters" }).click();
  const normal = await submit("docker-normal");
  const delivered = await untilStatus(normal, "DELIVERED");
  assert.deepEqual(delivered.attempts.map(row => row.http_status), [200]);
  await openEvent(normal);
  await drawer.getByText("Already delivered.", { exact: true }).waitFor();
  await screenshot(page, "delivery");
  await closeEvent();
  assert.equal((await submit(normal.key)).id, normal.id);
  assert.equal(sql("SELECT count(*) FROM receiver.orders WHERE order_id='" + source + "-" + normal.key + "'"), "1");
  results.delivery = normal;
  results.duplicateOrderCount = 1;

  fault("unavailable", "docker-auto", 14);
  const automatic = await submit("docker-auto");
  await openEvent(automatic);
  await drawer.getByText(/Retry in \d+s/).waitFor();
  await screenshot(page, "automatic-retry");
  fault("normal");
  const recovered = await untilStatus(automatic, "DELIVERED");
  assert.deepEqual(recovered.attempts.map(row => row.http_status), [503, 200]);
  await closeEvent();
  results.automatic = recovered.attempts;

  fault("unavailable", "docker-restart", 16);
  const restart = await submit("docker-restart");
  const scheduled = await untilStatus(restart, "RETRY_SCHEDULED");
  fault("normal");
  compose("restart", "worker");
  const afterRestart = await untilStatus(restart, "DELIVERED");
  assert.deepEqual(afterRestart.attempts.map(row => row.http_status), [503, 200]);
  assert.ok(Date.parse(afterRestart.attempts[1].started_at) >= Date.parse(scheduled.next_attempt_at));
  results.workerRestart = afterRestart.attempts;

  fault("rate_limit", "docker-manual", 35);
  const manual = await submit("docker-manual");
  await untilStatus(manual, "FAILED");
  await openEvent(manual);
  await drawer.getByText("Retry-After is still active.", { exact: true }).waitFor();
  const early = await page.request.post(endpoint("/events/" + manual.id + "/retry"),
    { headers: { Origin: base.origin }, data: { expected_attempt_count: 1 } });
  assert.equal(early.status(), 409);
  fault("normal");
  const button = drawer.getByRole("button", { name: "Retry event" });
  await until(() => button.isEnabled(), Boolean, "held event to become eligible", 50_000);
  await button.click();
  const dialog = page.getByRole("dialog", { name: "Schedule a manual retry?" });
  const [accepted] = await Promise.all([
    page.waitForResponse(endpoint("/events/" + manual.id + "/retry")),
    dialog.getByRole("button", { name: "Confirm retry" }).click(),
  ]);
  assert.equal(accepted.status(), 202);
  await dialog.waitFor({ state: "hidden" });
  const afterManual = await untilStatus(manual, "DELIVERED");
  assert.deepEqual(afterManual.attempts.map(row => [row.http_status, row.is_manual]), [[429, false], [200, true]]);
  await closeEvent();
  results.manual = afterManual.attempts;

  await wait(60_000 - Date.now() % 60_000 + 600);
  const slowAttempts = [];
  for (let index = 0; index < 6; index++) {
    const key = "docker-slow-" + index;
    fault("slow", key);
    const event = await submit(key);
    const result = await untilStatus(event, "DELIVERED");
    assert.equal(result.attempt_count, 1);
    assert.ok(result.attempts[0].duration_ms >= 1900 && result.attempts[0].http_status === 200);
    slowAttempts.push(result.attempts[0]);
  }
  fault("normal");
  const minute = Math.floor(Date.parse(slowAttempts[0].finished_at) / 60_000) * 60_000;
  assert.ok(slowAttempts.every(row => Math.floor(Date.parse(row.finished_at) / 60_000) * 60_000 === minute));
  const metrics = await until(async () => {
    const response = await page.request.get(endpoint("/metrics?destination=" + encodeURIComponent(destination)));
    assert.equal(response.status(), 200);
    return (await response.json()).items.find(row => Date.parse(row.window_start) === minute);
  }, row => row?.anomaly_score, "stored slow-window score", 100_000);
  assert.equal(metrics.attempt_count, 6);
  assert.equal(metrics.anomaly_score.model_version, detector);
  assert.equal(metrics.anomaly_score.threshold, threshold);
  assert.equal(metrics.anomaly_score.is_anomaly, true);
  assert.ok(compose("logs", "--no-color", "worker").includes("Anomaly model ready version=" + detector));
  results.metrics = metrics;
  await page.getByRole("link", { name: "Anomaly Alerts", exact: true }).click();
  await page.getByRole("button", { name: "View details for alert " + metrics.anomaly_score.id }).click();
  const alert = page.getByRole("dialog", { name: "Anomaly evidence" });
  await alert.waitFor();
  assert.equal((await alert.locator("[data-alert-detail-id]").textContent()).trim(), metrics.anomaly_score.id);
  await screenshot(page, "anomaly");
  await page.keyboard.press("Escape");
  await alert.waitFor({ state: "hidden" });
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await page.locator(".summary-card").first().waitFor();
  await screenshot(page, "dashboard");

  compose("stop", "backend");
  backendStopped = true;
  try {
    await page.locator(".data-freshness.stale").waitFor({ timeout: 20_000 });
    await screenshot(page, "backend-outage");
  } finally {
    compose("start", "backend");
    backendStopped = false;
  }
  await page.locator(".data-freshness.stale").waitFor({ state: "hidden", timeout: 40_000 });
  assert.equal((await page.request.get(endpoint("/dashboard/summary"))).status(), 200);

  for (const [name, device] of [["desktop", null], ["tablet", "iPad Mini"], ["phone", "iPhone 13"]]) {
    const responsive = await browser.newContext(device ?
      { ...devices[device], defaultBrowserType: "chromium" } : { viewport: { width: 1440, height: 1000 } });
    const target = await responsive.newPage();
    target.on("pageerror", error => errors.push(error.message));
    await target.goto(base.href);
    await signIn(target);
    for (const [route, selector] of [["overview", ".summary-card"], ["events", ".event-row"],
      ["metrics", ".metrics-grid svg"], ["alerts", ".alert-record"]]) {
      await target.goto(new URL("#" + route, base).href);
      await target.locator(selector).first().waitFor();
      assert.ok(await target.evaluate(width => document.documentElement.scrollWidth <= width + 1, target.viewportSize().width));
    }
    await screenshot(target, "responsive-" + name);
    await responsive.close();
  }

  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  assert.equal((await page.request.get(endpoint("/alerts"))).status(), 401);
  assert.deepEqual(errors, []);

  const before = snapshot(metrics.anomaly_score.id);
  assert.ok(before.alert && before.window && before.model);
  fault("normal");
  compose("down");
  compose("up", "-d");
  await until(async () => {
    try { return await fetch(endpoint("/health")); } catch { return null; }
  }, response => response?.status === 200, "recreated stack", 100_000);
  const after = snapshot(metrics.anomaly_score.id);
  assert.deepEqual(after, before);
  results.persistence = { before, after };
  results.compose = compose("ps", "-a");
  writeFileSync(resolve(output, "docker-status.txt"), results.compose + "\n");
  writeFileSync(resolve(output, "docker-images.txt"), compose("images") + "\n");
  const ids = compose("ps", "-q").split(/\r?\n/).filter(Boolean);
  writeFileSync(resolve(output, "docker-stats.txt"), docker("stats", "--no-stream", ...ids) + "\n");
  writeFileSync(resolve(output, "result.json"), JSON.stringify({ source, ...results }, null, 2) + "\n");
  console.log("PASS Docker end-to-end, responsive UI, and volume recreation", source);
} finally {
  try {
    if (backendStopped) compose("start", "backend");
    fault("normal");
  } finally { await browser.close(); }
}
