import assert from "node:assert/strict";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { performance } from "node:perf_hooks";

const { chromium, devices } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const root = process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:5173/";
const account = JSON.parse(readFileSync(process.env.EVENTGUARD_LOGIN_FILE || ".env.auth-local/local-login.json"));
const output = resolve(process.env.EVENTGUARD_M16_OUTPUT || "docs/milestone-16-results");
mkdirSync(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
const media = (page, name) => page.screenshot({ path: resolve(output, name + ".png"), animations: "disabled" });
const endpoint = path => new URL("/api" + path, root).href;
const session = page => page.request.get(endpoint("/auth/session"));
const errors = [];
const summaryRequest = response => response.url() === endpoint("/dashboard/summary");

function instrument(page) {
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => {
    if (["warning", "error"].includes(message.type()) && !/\b401\b|ERR_INTERNET_DISCONNECTED/.test(message.text())) {
      errors.push(message.text());
    }
  });
}

async function signIn(page) {
  await page.getByLabel("Username", { exact: true }).fill(account.username);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.locator(".summary-card").first().waitFor();
  assert.equal(new URL(page.url()).hash, "#overview");
  const card = page.locator(".sidebar .account-card");
  if (await card.isVisible()) {
    const current = await (await session(page)).json();
    await card.getByText("Admin", { exact: true }).waitFor();
    await card.getByText(current.display_name, { exact: true }).waitFor();
  }
}

async function authClock(file) {
  const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  const page = await context.newPage();
  instrument(page);
  let time = Math.floor(Date.now() / 1000) * 1000;
  const sync = () => writeFileSync(file, String(time / 1000));
  async function advance(minutes) {
    time += minutes * 60_000;
    sync();
    await page.clock.fastForward(minutes * 60_000);
  }
  const warning = page.getByRole("dialog", { name: "Session ending soon" });
  sync();
  await page.clock.install({ time: new Date(time) });
  await page.goto(root);
  await signIn(page);
  const first = await (await session(page)).json();
  assert.equal(Date.parse(first.expires_at) - time, 3_600_000);
  assert.equal(Date.parse(first.absolute_expires_at) - time, 28_800_000);
  await advance(30);
  assert.deepEqual(await (await session(page)).json(), first);
  await advance(28);
  await warning.getByRole("button", { name: "Continue session" }).waitFor();
  await media(page, "auth-idle-warning");
  await advance(2);
  await page.getByText("Your session expired. Sign in again to continue.").waitFor();
  assert.equal((await session(page)).status(), 401);
  assert.equal((await page.request.post(endpoint("/auth/renew"), { headers: { Origin: new URL(root).origin } })).status(), 401);
  await signIn(page);
  const next = await (await session(page)).json();
  for (const [index, minutes] of [55, 55, 55, 55, 55, 55, 55, 34].entries()) {
    await advance(minutes);
    const link = page.getByRole("link", { name: index % 2 ? "Overview" : "Events", exact: true });
    const [response] = await Promise.all([page.waitForResponse(endpoint("/auth/renew")), link.click()]);
    assert.equal(response.status(), 200);
    assert.equal((await response.json()).absolute_expires_at, next.absolute_expires_at);
  }
  await advance(58);
  const [nearCap] = await Promise.all([
    page.waitForResponse(endpoint("/auth/renew")), warning.getByRole("button", { name: "Continue session" }).click(),
  ]);
  assert.equal((await nearCap.json()).expires_at, next.absolute_expires_at);
  await advance(1);
  await warning.getByText(/eight-hour session limit/).waitFor();
  await media(page, "auth-absolute-warning");
  await advance(2);
  await page.getByText("Your session expired. Sign in again to continue.").waitFor();
  assert.equal((await session(page)).status(), 401);
  assert.equal((await page.request.get(endpoint("/events"))).status(), 401);
  await context.close();
  return { idle_minutes: 60, absolute_hours: 8, warning_minutes: 2, expired_renewal_status: 401, continued_cap_verified: true };
}

async function dashboard() {
  const viewport = { width: 1440, height: 1000 };
  const context = await browser.newContext({ viewport, permissions: ["clipboard-read", "clipboard-write"] });
  const page = await context.newPage();
  instrument(page);
  const samples = [];
  await page.goto(root + "#events");
  assert.equal((await page.request.get(endpoint("/events"))).status(), 401);
  await signIn(page);
  const summary = await (await page.request.get(endpoint("/dashboard/summary"))).json();
  assert.equal(summary.total_events, Object.values(summary.totals).reduce((sum, count) => sum + count));
  await page.mouse.move(890, 130, { steps: 6 });
  await page.waitForFunction(() => document.documentElement.dataset.enhancedPointer === "active");
  await media(page, "live-overview");
  const first = await (await session(page)).json();
  for (let index = 0; index < 3; index++) {
    const start = performance.now();
    await page.waitForResponse(summaryRequest);
    samples.push(Math.round(performance.now() - start));
  }
  assert.deepEqual(await (await session(page)).json(), first);
  const manualStarted = performance.now();
  await Promise.all([page.waitForResponse(summaryRequest), page.getByRole("button", { name: "Refresh", exact: true }).click()]);
  const manualMs = Math.round(performance.now() - manualStarted);

  await page.getByRole("link", { name: "Events", exact: true }).click();
  await page.getByLabel("Status filter").selectOption("DELIVERED");
  await page.getByRole("button", { name: "Next page" }).click();
  await page.getByText(/11–20 records/).waitFor();
  const actual = new URL("http://127.0.0.1:5173/api/events");
  actual.searchParams.set("status", "DELIVERED");
  actual.searchParams.set("limit", "10");
  actual.searchParams.set("offset", "10");
  const known = await (await page.request.get(endpoint("/events") + actual.search)).json();
  await page.locator(".event-row").first().locator(".source-name").click();
  const detail = page.getByRole("dialog", { name: "Event details" });
  await detail.locator("dd").filter({ hasText: known.items[0].id }).first().waitFor();
  assert.ok(await detail.getByRole("button", { name: "Retry event" }).isDisabled());
  await page.keyboard.press("Escape");
  await detail.waitFor({ state: "hidden" });
  const [background] = await Promise.all([
    page.waitForResponse(response => response.url() === endpoint("/events") + "?limit=10&offset=10&status=DELIVERED"),
  ]);
  assert.equal(background.status(), 200);
  assert.equal(await page.getByLabel("Status filter").inputValue(), "DELIVERED");
  await page.getByRole("textbox", { name: "Search this event page" }).fill(known.items[0].event_key);
  await page.getByRole("button", { name: known.items[0].event_key, exact: true }).waitFor();
  await media(page, "live-events");
  await page.getByRole("link", { name: "Metrics", exact: true }).click();
  await page.locator(".metrics-grid svg[role=img]").first().waitFor();
  assert.equal(await page.locator(".metrics-grid svg[role=img]").count(), 5);
  await page.getByRole("img", { name: /P95 latency/ }).focus();
  await page.keyboard.press("ArrowLeft");
  await page.locator(".chart-tooltip").waitFor();
  await media(page, "live-metrics");
  await page.getByRole("link", { name: "Anomaly Alerts", exact: true }).click();
  const all = await (await page.request.get(endpoint("/alerts") + "?limit=100")).json();
  const historical = all.items.find(alert => alert.model_version !== "if-v2-d98e52d236ac428c");
  const selected = historical ?? all.items[0];
  assert.ok(selected);
  await page.getByRole("textbox", { name: "Alert model version" }).fill(selected.model_version);
  await page.getByRole("button", { name: "Apply filters" }).click();
  const card = page.getByRole("button", { name: "View details for alert " + selected.id });
  await card.focus();
  await page.keyboard.press("Enter");
  const evidence = page.getByRole("dialog", { name: "Anomaly evidence" });
  await evidence.locator("[data-alert-detail-id]").waitFor();
  assert.equal((await evidence.locator("[data-alert-detail-id]").textContent()).trim(), selected.id);
  assert.equal(await evidence.locator(".score-values strong").last().textContent(), String(selected.threshold));
  await media(page, "live-alert-evidence");
  await page.keyboard.press("Escape");
  await evidence.waitFor({ state: "hidden" });
  await context.setOffline(true);
  await page.locator(".data-freshness.stale").waitFor({ timeout: 12_000 });
  assert.ok(await card.count());
  await context.setOffline(false);
  await page.locator(".data-freshness.stale").waitFor({ state: "hidden", timeout: 12_000 });
  await page.reload();
  await page.locator(".alert-record").first().waitFor();
  assert.equal(new URL(page.url()).hash, "#alerts");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  assert.equal((await page.request.get(endpoint("/alerts"))).status(), 401);
  await context.close();

  for (const [name, profile] of [["tablet", "iPad Mini"], ["phone", "iPhone 13"]]) {
    const touch = await browser.newContext({ ...devices[profile], defaultBrowserType: "chromium" });
    const mobile = await touch.newPage();
    instrument(mobile);
    await mobile.goto(root);
    await signIn(mobile);
    const { width } = mobile.viewportSize();
    for (const [route, selector] of [["overview", ".summary-card"], ["events", ".event-row"],
      ["metrics", ".metrics-grid"], ["alerts", ".alert-record"]]) {
      await mobile.goto(root + "#" + route);
      await mobile.locator(selector).first().waitFor();
      assert.ok(await mobile.evaluate(deviceWidth => document.documentElement.scrollWidth <= deviceWidth + 1, width));
    }
    await media(mobile, name + "-live-alerts");
    await touch.close();
  }
  return { summary, auto_poll_intervals_ms: samples, manual_click_to_response_ms: manualMs,
    stored_alert: { model_version: selected.model_version, threshold: selected.threshold, id: selected.id },
    historical_found: Boolean(historical), routes: 4, viewports: 3 };
}

async function outage() {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(root);
  await signIn(page);
  const total = page.locator(".summary-number [aria-label]").first();
  const accepted = await total.getAttribute("aria-label");
  console.log("READY to stop the local FastAPI listener", accepted);
  const stale = page.locator(".data-freshness.stale");
  await stale.waitFor({ timeout: 90_000 });
  assert.equal(await total.getAttribute("aria-label"), accepted);
  await media(page, "actual-outage-stale");
  console.log("STALE snapshot preserved", accepted);
  await stale.waitFor({ state: "hidden", timeout: 45_000 });
  assert.equal(await total.getAttribute("aria-label"), accepted);
  return { accepted, previous_snapshot_preserved: true, fresh_after_api_restart: true };
}

try {
  const controlled = process.env.EVENTGUARD_VERIFY_CLOCK;
  const isOutage = process.argv.includes("--outage");
  const result = controlled ? await authClock(controlled) : isOutage ? await outage() : await dashboard();
  assert.deepEqual(errors, []);
  writeFileSync(resolve(output, controlled ? "browser-auth.json" : isOutage ? "browser-outage.json" : "browser-dashboard.json"),
    JSON.stringify(result, null, 2) + "\n");
  console.log("PASS", JSON.stringify(result));
} finally { await browser.close(); }
