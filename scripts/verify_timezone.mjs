import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const browserModule = process.env.EVENTGUARD_PLAYWRIGHT;
const { chromium, devices } = await import(pathToFileURL(browserModule));
const base = process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:5173/";
const login = JSON.parse(readFileSync(process.env.EVENTGUARD_LOGIN_FILE || ".env.auth-local/local-login.json"));
const directory = process.env.EVENTGUARD_TIMEZONE_EVIDENCE || "docs/timezone-evidence";
mkdirSync(directory, { recursive: true });
const browser = await chromium.launch({ executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const errors = [];

function watch(page) {
  page.on("pageerror", error => errors.push(error.message));
}

const zoneRadio = (page, zone) => page.getByRole("radio", { name: zone, exact: true });
async function selectZone(page, zone) {
  await page.locator(".timezone-toggle label").filter({ hasText: new RegExp("^" + zone + "$") }).click();
  assert.equal(await zoneRadio(page, zone).isChecked(), true);
}

async function signIn(page) {
  await page.getByLabel("Username", { exact: true }).fill(login.username);
  await page.getByLabel("Password", { exact: true }).fill(login.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.locator(".summary-card").first().waitFor();
}

const show = (page, hash) => page.goto(new URL("#" + hash, base).href);
async function snap(page, name) {
  await page.screenshot({ path: directory + "/" + name + ".png", animations: "disabled" });
}

async function fit(page) {
  const width = page.viewportSize().width;
  const layout = await page.evaluate(() => {
    const controls = document.querySelector(".time-controls").getBoundingClientRect();
    const actions = document.querySelector(".action-controls").getBoundingClientRect();
    const overlapping = controls.left < actions.right && controls.right > actions.left &&
      controls.top < actions.bottom && controls.bottom > actions.top;
    return { width: document.documentElement.scrollWidth, overlapping };
  });
  assert.ok(layout.width <= width + 1, "Page exceeds viewport width");
  assert.equal(layout.overlapping, false);
}

async function chartTimes(page, zone) {
  const chart = page.getByRole("img", { name: /P95 latency/ });
  await chart.focus();
  const tick = chart.locator("text[data-window-start]").first();
  const value = await tick.getAttribute("data-window-start");
  const expected = new Intl.DateTimeFormat("en-GB", { timeZone: zone === "IST" ? "Asia/Kolkata" : "UTC",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(value));
  assert.equal(await tick.textContent(), expected);
  assert.match(await chart.getAttribute("aria-label"), new RegExp("Time shown in " + zone));
  await page.locator(".chart-tooltip").getByText(new RegExp(zone)).first().waitFor();
}

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  watch(page);
  await page.clock.install();
  let requests = 0;
  page.on("request", request => { if (new URL(request.url()).pathname.startsWith("/api/")) requests++; });
  await page.goto(base);
  await signIn(page);
  assert.ok(await zoneRadio(page, "IST").isChecked());
  const freshness = page.locator(".data-freshness time");
  await freshness.waitFor();
  assert.match(await freshness.textContent(), /IST$/);
  assert.match(await page.locator(".recent-alerts time").first().textContent(), /IST$/);
  const created = page.locator(".event-row time").first();
  await created.waitFor();
  const original = await created.getAttribute("datetime");
  const firstLabel = await created.textContent();
  await snap(page, "after-ist-overview");

  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 200);
  const beforeSwitch = requests;
  await selectZone(page, "UTC");
  assert.equal(await created.getAttribute("datetime"), original);
  assert.notEqual(await created.textContent(), firstLabel);
  assert.match(await freshness.textContent(), /UTC$/);
  assert.match(await page.locator(".recent-alerts time").first().textContent(), /UTC$/);
  await snap(page, "after-utc-overview");
  await zoneRadio(page, "UTC").focus();
  await page.keyboard.press("ArrowLeft");
  assert.ok(await zoneRadio(page, "IST").isChecked());
  assert.equal(await created.textContent(), firstLabel);
  assert.equal(requests, beforeSwitch, "Timezone changes must not issue API requests");
  await page.clock.resume();

  await show(page, "events");
  await page.getByRole("columnheader", { name: "Created IST" }).waitFor();
  const row = page.locator(".event-row").first();
  await row.locator(".source-name").click();
  const eventDrawer = page.getByRole("dialog", { name: "Event details" });
  await eventDrawer.getByText("Created IST", { exact: true }).waitFor();
  const timestamp = eventDrawer.locator(".timeline-card time").first();
  assert.match(await timestamp.textContent(), /IST$/);
  assert.match(await timestamp.getAttribute("title"), /IST$/);
  await snap(page, "after-ist-event");
  const eventId = (await eventDrawer.locator(".detail-grid .wide dd").textContent()).trim();
  await page.keyboard.press("Escape");
  await eventDrawer.waitFor({ state: "hidden" });

  await show(page, "metrics");
  await page.locator(".metrics-grid").waitFor();
  await chartTimes(page, "IST");
  await selectZone(page, "UTC");
  await chartTimes(page, "UTC");
  assert.match(await page.locator(".metrics-banner").textContent(), /UTC/);
  await page.reload();
  await page.locator(".metrics-grid").waitFor();
  assert.ok(await zoneRadio(page, "UTC").isChecked());
  assert.equal(new URL(page.url()).hash, "#metrics");
  await show(page, "alerts");
  await page.locator(".alert-record").first().click();
  const alert = page.getByRole("dialog", { name: "Anomaly evidence" });
  await alert.getByText("Last updated", { exact: true }).waitFor();
  assert.match(await alert.locator(".alert-detail-grid time").first().textContent(), /UTC$/);
  assert.ok((await alert.locator(".alert-detail-grid time").count()) >= 4);
  await page.keyboard.press("Escape");
  await alert.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  await signIn(page);
  assert.ok(await zoneRadio(page, "UTC").isChecked());

  // A test-only response makes the newest plotted window reliably scored.
  const now = await page.evaluate(() => Date.now());
  const end = Math.floor(now / 60_000) * 60_000;
  const metric = { id: "timezone-window", window_start: new Date(end - 60_000).toISOString(),
    window_end: new Date(end).toISOString(), eligible: true, attempt_count: 6, p95_latency_ms: 2100,
    retry_rate: 0, error_rate: 0, timeout_rate: 0,
    anomaly_score: { score: -.1, threshold: -.018, is_anomaly: true, scored_at: new Date(end + 2000).toISOString() } };
  const metricsPattern = "**/api/metrics?*";
  await page.route(metricsPattern, route => route.fulfill({ json: { items: [metric], limit: 60, offset: 0, has_more: false } }));
  await show(page, "metrics");
  await page.locator(".metrics-grid").waitFor();
  await chartTimes(page, "UTC");
  const tooltip = page.locator(".chart-tooltip");
  assert.match(await tooltip.getByText(/Scored/).textContent(), /UTC$/);
  await selectZone(page, "IST");
  await chartTimes(page, "IST");
  assert.match(await tooltip.getByText(/Scored/).textContent(), /IST$/);
  await tooltip.getByText(/Ends/).waitFor();
  await page.unroute(metricsPattern);

  // Keep the scheduled event response and browser clock fixed while a second tab selects a zone.
  const apiEvent = new URL("/api/events/" + eventId, base).href;
  const persisted = await (await page.request.get(apiEvent)).json();
  const due = new Date((await page.evaluate(() => Date.now())) + 30_000).toISOString();
  await page.route(apiEvent, route => route.fulfill({ json: { ...persisted, status: "RETRY_SCHEDULED", next_attempt_at: due } }));
  const peer = await context.newPage();
  watch(peer);
  await peer.goto(base);
  await peer.locator(".summary-card").first().waitFor();
  await show(page, "events");
  await page.getByRole("button", { name: persisted.event_key, exact: true }).click();
  const countdown = eventDrawer.locator(".retry-clock .delivery-state");
  await countdown.getByText(/Retry in/).waitFor();
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 200);
  const before = await countdown.textContent();
  const dueLabel = eventDrawer.locator(".retry-clock time");
  await selectZone(peer, "UTC");
  await dueLabel.getByText(/UTC$/, { exact: false }).waitFor();
  assert.equal(await dueLabel.getAttribute("datetime"), due);
  assert.equal(await countdown.textContent(), before);
  await selectZone(peer, "IST");
  await dueLabel.getByText(/IST$/, { exact: false }).waitFor();
  assert.equal(await countdown.textContent(), before);
  await page.clock.resume();
  await page.keyboard.press("Escape");
  await eventDrawer.waitFor({ state: "hidden" });
  await page.unroute(apiEvent);

  const sessionData = await (await page.request.get(new URL("/api/auth/session", base).href)).json();
  const advance = Date.parse(sessionData.expires_at) - (await page.evaluate(() => Date.now())) - 118_000;
  await page.clock.fastForward(advance);
  const warning = page.getByRole("dialog", { name: "Session ending soon" });
  await warning.waitFor();
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 150);
  const remaining = warning.locator(".confirm-info strong");
  const remainingBefore = await remaining.textContent();
  // The fake clock advances every tab in this context. Exercise the same storage
  // event that a real second tab emits, while the session warning blocks input.
  for (const zone of ["UTC", "IST"]) {
    await page.evaluate(value => window.dispatchEvent(new StorageEvent("storage", {
      key: "eventguard.timezone", newValue: value,
    })), zone);
    await page.locator('.timezone-toggle[data-zone="' + zone + '"]').waitFor({ state: "attached" });
    assert.equal(await remaining.textContent(), remainingBefore);
  }
  console.log("PASS desktop, live pages, preference persistence, and fixed-clock checks");
  await context.close();

  for (const [name, device] of [["tablet", "iPad Mini"], ["mobile", "iPhone 13"]]) {
    const reducedMotion = name === "mobile" ? "reduce" : "no-preference";
    const screen = await browser.newContext({ ...devices[device], defaultBrowserType: "chromium", reducedMotion });
    const target = await screen.newPage();
    watch(target);
    await target.goto(base);
    await signIn(target);
    assert.ok(await zoneRadio(target, "IST").isChecked());
    await selectZone(target, "UTC");
    await selectZone(target, "IST");
    for (const [route, selector] of [["overview", ".summary-card"], ["events", ".event-row"],
      ["metrics", ".metrics-grid"], ["alerts", ".alert-record"]]) {
      await show(target, route);
      await target.locator(selector).first().waitFor();
      await fit(target);
    }
    if (name === "mobile") {
      assert.ok(await target.locator(".timezone-toggle").evaluate(element =>
        parseFloat(getComputedStyle(element, "::before").transitionDuration) < .05));
      await target.setViewportSize({ width: 320, height: 650 });
      await fit(target);
    }
    await snap(target, "after-" + name);
    await screen.close();
  }
  assert.deepEqual(errors, []);
  console.log("PASS desktop, tablet and phone; four live pages; keyboard; refresh/re-login; zero API calls on switch; chart scoring times and both fixed-clock countdowns");
} finally { await browser.close(); }
