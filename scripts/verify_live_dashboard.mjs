import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { pathToFileURL } from "node:url";
import { signedWebhook } from "./webhook_request.mjs";

const { chromium, devices } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const base = process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:5173/";
const origin = new URL(base).origin;
const login = JSON.parse(readFileSync(process.env.EVENTGUARD_LOGIN_FILE || ".env.auth-local/local-login.json"));
const media = process.env.EVENTGUARD_BROWSER_MEDIA || "docs/milestone-15-media";
mkdirSync(media, { recursive: true });
const source = "m15-live-" + Date.now();
const destination = "http://127.0.0.1:8001/demo/receive";
const browser = await chromium.launch({
  executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
const context = await browser.newContext({ viewport: { width: 1440, height: 980 }, permissions: ["clipboard-read", "clipboard-write"] });
const page = await context.newPage();
const errors = [];
let simulatedOffline = false;
let monitoring = 0;
page.on("pageerror", error => errors.push(error.message));
page.on("console", message => {
  if (message.type() !== "error" && message.type() !== "warning") return;
  if (/\b(401|409)\b/.test(message.text()) || (simulatedOffline && message.text().includes("ERR_INTERNET_DISCONNECTED"))) return;
  errors.push(message.text());
});
page.on("request", request => {
  if (/\/api\/(events|metrics|alerts|dashboard)/.test(request.url())) monitoring++;
});

const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const save = (target, name) => target.screenshot({ path: media + "/" + name + ".png", animations: "disabled" });
const url = path => new URL("/api" + path, base).href;
const log = (label, details) => console.log(label, JSON.stringify(details));

async function until(read, predicate, description, timeout = 45_000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = await read();
    if (predicate(value)) return value;
    await wait(250);
  }
  throw new Error("Timed out waiting for " + description);
}

async function post(address, payload, headers = {}) {
  const response = await fetch(address, { method: "POST", headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(payload) });
  return { status: response.status, data: await response.json() };
}

async function fault(mode = "normal", key, retryAfter) {
  const response = await post(destination.replace("receive", "fault-mode"),
    mode === "normal" ? { mode } : { mode, source, event_key: key, ...(retryAfter ? { retry_after: retryAfter } : {}) });
  assert.equal(response.status, 200, JSON.stringify(response.data));
}

async function submit(key) {
  const payload = { source, event_key: key, event_type: "payment.succeeded",
    payload: { order_id: source + "-" + key, amount: 2000, currency: "INR", status: "payment_success" } };
  const response = await fetch("http://127.0.0.1:8000/events", { method: "POST", ...signedWebhook(payload) });
  const result = { status: response.status, data: await response.json() };
  assert.equal(result.status, 202, JSON.stringify(result.data));
  return { id: result.data.event_id, key, payload };
}

async function signIn(target) {
  await target.getByLabel("Username", { exact: true }).fill(login.username);
  await target.getByLabel("Password", { exact: true }).fill(login.password);
  await target.getByRole("button", { name: "Sign in", exact: true }).click();
  await target.getByRole("button", { name: "Sign out", exact: true }).waitFor();
  assert.equal(new URL(target.url()).hash, "#overview");
}

async function detail(event) {
  const response = await page.request.get(url("/events/" + event.id));
  assert.equal(response.status(), 200);
  return response.json();
}

async function retry(event, count) {
  return page.request.post(url("/events/" + event.id + "/retry"), {
    headers: { Origin: origin }, data: { expected_attempt_count: count },
  });
}

const drawer = page.getByRole("dialog", { name: "Event details" });
async function openEvent(event) {
  const row = page.locator(".event-row").filter({ hasText: event.key });
  await row.locator(".source-name").click({ timeout: 18_000 });
  await drawer.getByRole("heading", { name: event.key, exact: true }).waitFor();
  assert.match(await drawer.innerText(), new RegExp(event.id));
}

async function closeEvent() {
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });
}

async function browserRetry() {
  await drawer.getByRole("button", { name: "Retry event" }).click();
  const confirmation = page.getByRole("dialog", { name: "Schedule a manual retry?" });
  const [response] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/retry") && response.request().method() === "POST"),
    confirmation.getByRole("button", { name: "Confirm retry" }).click(),
  ]);
  assert.equal(response.status(), 202);
  await confirmation.waitFor({ state: "hidden" });
  return response.json();
}

try {
  for (const path of ["/events", "/metrics", "/alerts", "/dashboard/summary"]) {
    assert.equal((await page.request.get(url(path))).status(), 401);
  }
  await page.goto(new URL("#events", base).href);
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  assert.equal(await page.locator(".shell").count(), 0);
  await signIn(page);
  await page.locator(".summary-card").first().waitFor();
  assert.equal(await page.getByRole("link", { name: "Overview", exact: true }).getAttribute("aria-current"), "page");
  await page.mouse.move(900, 135, { steps: 5 });
  await page.waitForFunction(() => document.documentElement.dataset.enhancedPointer === "active");
  await save(page, "01-live-overview");

  await page.getByRole("link", { name: "Events", exact: true }).click();
  await page.locator(".event-row").first().waitFor();
  await page.getByRole("button", { name: "Next page" }).click();
  await page.getByText(/11–20 records/).waitFor();
  await page.getByRole("button", { name: "Previous page" }).click();
  await page.getByLabel("Source filter").fill(source);
  await page.getByRole("button", { name: "Apply filters" }).click();
  await page.getByText("No matching events", { exact: true }).waitFor();

  await fault();
  const normal = await submit("normal");
  await openEvent(normal);
  const delivered = await until(() => detail(normal), row => row.status === "DELIVERED", "normal delivery");
  assert.equal(delivered.attempts[0].http_status, 200);
  await drawer.getByText("Already delivered.", { exact: true }).waitFor();
  assert.equal((await retry(normal, 1)).status(), 409);
  const repeated = await submit("normal");
  assert.equal(repeated.id, normal.id);
  const hash = createHash("sha256").update(JSON.stringify([source, normal.key])).digest("hex");
  const replay = await post(destination, normal.payload, { "Idempotency-Key": hash });
  assert.equal(replay.status, 200);
  assert.equal(replay.data.order_id, normal.payload.payload.order_id);
  log("NORMAL_AND_REPLAY", { id: normal.id, status: delivered.status, attempts: delivered.attempts.length, replay: replay.status });
  await closeEvent();

  await fault("unavailable", "automatic", 12);
  const automatic = await submit("automatic");
  await openEvent(automatic);
  await drawer.getByText(/Retry in \d+s/).waitFor();
  const scheduled = await detail(automatic);
  assert.equal(scheduled.status, "RETRY_SCHEDULED");
  assert.equal(scheduled.attempts[0].http_status, 503);
  await save(page, "05-live-retry-countdown");
  await fault();
  const recovered = await until(() => detail(automatic), row => row.status === "DELIVERED", "automatic recovery", 25_000);
  assert.deepEqual(recovered.attempts.map(item => item.http_status), [503, 200]);
  await drawer.getByText("Attempt 2", { exact: true }).waitFor();
  await save(page, "06-live-delivery-timeline");
  log("AUTOMATIC_RECOVERY", { id: automatic.id, next: scheduled.next_attempt_at, statuses: recovered.attempts.map(item => item.http_status) });
  await closeEvent();

  await fault("bad_request", "permanent");
  const permanent = await submit("permanent");
  const rejected = await until(() => detail(permanent), row => row.status === "FAILED", "terminal HTTP 400");
  assert.deepEqual(rejected.attempts.map(item => item.http_status), [400]);
  assert.equal((await retry(permanent, 1)).status(), 409);
  await fault("unavailable", "persistent");
  const persistent = await submit("persistent");
  await openEvent(persistent);
  const exhausted = await until(() => detail(persistent), row => row.status === "FAILED", "six-attempt exhaustion", 55_000);
  assert.equal(exhausted.attempts.length, 6);
  assert.ok(exhausted.attempts.every(attempt => attempt.http_status === 503 && !attempt.is_manual));
  assert.equal((await retry(persistent, 5)).status(), 409);
  const accepted = await browserRetry();
  assert.equal(accepted.attempt_count, 6);
  const afterOne = await until(() => detail(persistent),
    row => row.status === "FAILED" && row.attempt_count === 7, "first manual attempt");
  assert.ok(afterOne.attempts.at(-1).is_manual);
  const competing = await Promise.all([retry(persistent, 7), retry(persistent, 7)]);
  assert.deepEqual(competing.map(item => item.status()).sort(), [202, 409]);
  const afterTwo = await until(() => detail(persistent),
    row => row.status === "FAILED" && row.attempt_count === 8, "second manual attempt");
  assert.equal((await retry(persistent, 8)).status(), 409);
  assert.ok(afterTwo.attempts.slice(-2).every(item => item.is_manual));
  await drawer.getByText(/manual attempt budget is exhausted/).waitFor();
  log("EXHAUSTION_AND_CONFLICT", { id: persistent.id, automatic: 6, manual: 2, concurrent: competing.map(item => item.status()) });
  await closeEvent();

  await fault("rate_limit", "held", 35);
  const held = await submit("held");
  const holding = await until(() => detail(held), row => row.status === "FAILED", "active Retry-After hold");
  assert.equal((await retry(held, 1)).status(), 409);
  await openEvent(held);
  await drawer.getByText("Retry-After is still active.", { exact: true }).waitFor();
  await fault();
  await drawer.getByRole("button", { name: "Retry event" }).isEnabled();
  await until(() => drawer.getByRole("button", { name: "Retry event" }).isEnabled(), Boolean, "hold expiry", 43_000);
  await browserRetry();
  const manuallyRecovered = await until(() => detail(held), row => row.status === "DELIVERED", "manual recovery");
  assert.deepEqual(manuallyRecovered.attempts.map(item => item.http_status), [429, 200]);
  assert.ok(manuallyRecovered.attempts.at(-1).is_manual);
  log("MANUAL_RECOVERY", { id: held.id, hold: holding.retry_not_before, attempts: manuallyRecovered.attempts.map(item => [item.http_status, item.is_manual]) });
  await closeEvent();

  const normalRow = page.locator(".event-row").filter({ hasText: "normal" });
  await normalRow.getByRole("button", { name: "Copy event ID" }).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), normal.id);
  assert.equal(await drawer.count(), 0);
  await save(page, "02-live-events");

  // Target one event at a time so the actual receiver injects every slow response.
  if (Date.now() % 60_000 > 25_000) await wait(60_000 - Date.now() % 60_000 + 500);
  const slowEvents = [];
  for (let index = 1; index <= 6; index++) {
    const key = "slow-" + index;
    await fault("slow", key);
    const event = await submit(key);
    const result = await until(() => detail(event), row => row.status === "DELIVERED", "slow delivery");
    assert.equal(result.attempts[0].http_status, 200);
    assert.ok(result.attempts[0].duration_ms >= 1900);
    slowEvents.push(result.attempts[0]);
  }
  await fault();
  const minute = Math.floor(Date.parse(slowEvents[0].finished_at) / 60_000) * 60_000;
  assert.ok(slowEvents.every(item => Math.floor(Date.parse(item.finished_at) / 60_000) * 60_000 === minute));
  const windowStart = new Date(minute).toISOString().replace(".000Z", "Z");
  const telemetry = await until(async () => {
    const response = await page.request.get(url("/metrics?limit=8&destination=" + encodeURIComponent(destination)));
    assert.equal(response.status(), 200);
    return (await response.json()).items.find(row => row.window_start === windowStart);
  }, row => row?.anomaly_score, "closed-window model scoring", 90_000);
  assert.ok(telemetry.eligible && telemetry.anomaly_score.is_anomaly);
  assert.equal(telemetry.anomaly_score.model_version, "if-v2-d98e52d236ac428c");
  assert.equal(telemetry.anomaly_score.threshold, -0.018367479674222253);
  log("ANOMALY", { window: telemetry.window_start, attempts: telemetry.attempt_count, error: telemetry.error_rate,
    timeout: telemetry.timeout_rate, p95: telemetry.p95_latency_ms, retry: telemetry.retry_rate, score: telemetry.anomaly_score.score,
    threshold: telemetry.anomaly_score.threshold, id: telemetry.anomaly_score.id });
  await page.getByRole("link", { name: "Metrics", exact: true }).click();
  await page.getByRole("heading", { name: "Receiver metrics" }).waitFor();
  await page.locator(".metrics-grid svg[role=img]").first().waitFor();
  assert.equal(await page.locator(".metrics-grid svg[role=img]").count(), 5);
  const chart = page.getByRole("img", { name: /P95 latency/ });
  await chart.focus();
  await page.keyboard.press("ArrowLeft");
  await page.locator(".chart-tooltip").waitFor();
  await save(page, "03-live-metrics");

  await page.getByRole("link", { name: "Anomaly Alerts", exact: true }).click();
  const card = page.getByRole("button", { name: "View details for alert " + telemetry.anomaly_score.id });
  await card.waitFor();
  await save(page, "04-live-alerts");
  await card.locator(".alert-values").click();
  const alert = page.getByRole("dialog", { name: "Anomaly evidence" });
  await alert.waitFor();
  assert.equal((await alert.locator("[data-alert-detail-id]").textContent()).trim(), telemetry.anomaly_score.id);
  assert.equal(await alert.locator(".evidence > div").count(), 5);
  await alert.getByRole("button", { name: "Inspect stored threshold" }).click();
  await save(page, "07-live-anomaly-details");
  await page.keyboard.press("Escape");
  await alert.waitFor({ state: "hidden" });

  const beforeOffline = await page.locator(".alert-record").count();
  simulatedOffline = true;
  await context.setOffline(true);
  await page.locator(".data-freshness.stale").waitFor({ timeout: 12_000 });
  assert.equal(await page.locator(".alert-record").count(), beforeOffline);
  await context.setOffline(false);
  await page.locator(".data-freshness.stale").waitFor({ state: "hidden", timeout: 12_000 });
  simulatedOffline = false;
  await page.reload();
  await card.waitFor();
  assert.equal(new URL(page.url()).hash, "#alerts");
  const sessionBefore = await (await page.request.get(url("/auth/session"))).json();
  await wait(5_500);
  const sessionAfter = await (await page.request.get(url("/auth/session"))).json();
  assert.deepEqual(sessionAfter, sessionBefore);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  const count = monitoring;
  await wait(5_500);
  assert.equal(monitoring, count);
  assert.equal((await page.request.get(url("/events"))).status(), 401);
  assert.equal((await retry(persistent, 8)).status(), 401);

  for (const [name, viewport] of [["tablet", { width: 768, height: 1024 }], ["phone", { width: 390, height: 664 }]]) {
    const mobile = await browser.newContext({ ...devices[name === "tablet" ? "iPad Mini" : "iPhone 13"],
      defaultBrowserType: "chromium", viewport });
    const target = await mobile.newPage();
    await target.goto(base);
    await signIn(target);
    await target.locator(".summary-card").first().waitFor();
    assert.ok(await target.evaluate(width => document.documentElement.scrollWidth <= width + 1, viewport.width));
    await save(target, "08-live-" + name);
    await mobile.close();
  }
  assert.deepEqual(errors, []);
  log("PASS", { source, browser: "desktop, tablet and phone", liveScenarioGroups: 10 });
} finally {
  await fault().catch(error => console.error("Receiver reset failed:", error.message));
  await browser.close();
}
