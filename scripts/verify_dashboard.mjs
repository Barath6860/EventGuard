// Optional real-browser verification. Set EVENTGUARD_PLAYWRIGHT to the installed module path.
import assert from "node:assert/strict";
import { FIXTURES } from "../frontend/src/data/mock.js";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const dependency = process.env.EVENTGUARD_PLAYWRIGHT;
if (!dependency) throw new Error("Set EVENTGUARD_PLAYWRIGHT to playwright/index.mjs.");
const { chromium, devices } = await import(pathToFileURL(dependency));
const destination = resolve("docs/milestone-14-media");
mkdirSync(destination, { recursive: true });
const base = process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:5173/";
const chrome = process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const loginFile = process.env.EVENTGUARD_LOGIN_FILE ||
  resolve(".env.auth-local/local-login.json");
if (!loginFile) throw new Error("Set EVENTGUARD_LOGIN_FILE to the private local login file.");
const login = JSON.parse(readFileSync(loginFile, "utf8"));
const browser = await chromium.launch({ executablePath: chrome, headless: true });
const errors = [];
const backendRequests = [];
const checks = [];

function instrument(page) {
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => {
    const url = message.location().url;
    const expected401 = /\/api\/auth\/(session|login|renew)$/.test(url) && message.text().includes("401");
    if (!expected401 && ["error", "warning"].includes(message.type())) errors.push(message.text());
  });
  page.on("request", request => {
    if (["8000", "8001"].includes(new URL(request.url()).port)) backendRequests.push(request.url());
  });
}

async function signIn(page, password = login.password, status = 200) {
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  await page.getByLabel("Username", { exact: true }).fill(login.username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  const submit = page.getByRole("button", { name: "Sign in", exact: true });
  const [response] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/api/auth/login")),
    submit.click(),
  ]);
  assert.equal(response.status(), status);
}

async function snap(page, filename) {
  if (!/^0?9-|^10-|^13-/.test(filename)) {
    await page.evaluate(() => dispatchEvent(new PointerEvent("pointerout")));
  }
  await page.waitForTimeout(340);
  await page.screenshot({ path: resolve(destination, filename), animations: "disabled" });
}

async function noPageOverflow(page) {
  await page.locator(".page").evaluate(element =>
    Promise.all(element.getAnimations().map(animation => animation.finished.catch(() => {}))));
  const { width } = page.viewportSize();
  assert.ok(await page.evaluate(expected => {
    const root = document.documentElement;
    return root.scrollWidth <= expected + 1 && innerWidth <= expected + 1;
  }, width), "Content must fit the configured viewport width.");
}

async function topbarReady(page) {
  const date = page.locator(".workspace-date");
  await date.waitFor();
  const expected = await page.evaluate(() => {
    const now = new Date();
    return [new Intl.DateTimeFormat("en-GB", {
      timeZone: "UTC", day: "2-digit", month: "short", year: "numeric",
    }).format(now) + " · UTC", now.toISOString().slice(0, 10)];
  });
  assert.deepEqual([await date.textContent(), await date.getAttribute("datetime")], expected);
  assert.equal(await page.locator(".topbar").getByText("Mock data", { exact: true }).count(), 0);
  assert.ok(await page.locator(".topbar").evaluate(header => {
    const breadcrumb = header.querySelector(".top-left").getBoundingClientRect();
    const actions = header.querySelector(".top-actions").getBoundingClientRect();
    return breadcrumb.right <= actions.left && actions.right <= innerWidth;
  }), "Topbar breadcrumb and actions must fit side by side.");
  await noPageOverflow(page);
}

async function overviewReady(page) {
  const summary = page.locator("#main-content .page > .summary-grid:first-child");
  await summary.waitFor();
  assert.equal(await summary.locator(".summary-card").count(), 4);
  assert.equal(await page.locator(".page-head,.hero-topology,.snapshot-time").count(), 0);
  const gap = await summary.evaluate(grid =>
    grid.getBoundingClientRect().top - document.querySelector(".topbar").getBoundingClientRect().bottom);
  assert.ok(gap >= 0 && gap <= 32, "Summary cards must start directly below the topbar.");
  await topbarReady(page);
}

async function signedInOverview(page) {
  await overviewReady(page);
  assert.equal(new URL(page.url()).hash, "#overview");
  const sidebar = page.getByRole("navigation", { name: "Monitoring pages" });
  assert.equal(await sidebar.getByRole("link", { name: "Overview", exact: true }).getAttribute("aria-current"), "page");
  await page.locator(".top-left").getByText("Workspace", { exact: true }).waitFor();
  await page.locator(".top-left").getByText("Overview", { exact: true }).waitFor();
  assert.equal(await page.getByRole("dialog").count(), 0);
}

async function pageTitle(page, name) {
  await page.getByRole("heading", { level: 1, name }).waitFor();
  await topbarReady(page);
}

try {
  const desktop = await browser.newContext({ viewport: { width: 1440, height: 1000 },
    permissions: ["clipboard-read", "clipboard-write"] });
  const page = await desktop.newPage();
  instrument(page);
  await page.addInitScript(() => {
    window.eventguardCanvasFrames = 0;
    window.eventguardLineCount = 0;
    const originalLine = CanvasRenderingContext2D.prototype.lineTo;
    CanvasRenderingContext2D.prototype.lineTo = function (x, y) {
      if (this.canvas.classList.contains("trailing-cursor")) window.eventguardLineCount += 1;
      return originalLine.call(this, x, y);
    };
    window.eventguardRing = null;
    window.eventguardDot = null;
    const originalArc = CanvasRenderingContext2D.prototype.arc;
    CanvasRenderingContext2D.prototype.arc = function (x, y, radius, ...args) {
      if (this.canvas.classList.contains("trailing-cursor")) {
        if (radius > 10) window.eventguardRing = { x, y, radius };
        else window.eventguardDot = { x, y, radius };
      }
      return originalArc.call(this, x, y, radius, ...args);
    };
    const original = CanvasRenderingContext2D.prototype.clearRect;
    CanvasRenderingContext2D.prototype.clearRect = function (...args) {
      if (this.canvas.classList.contains("trailing-cursor")) {
        window.eventguardCanvasFrames += 1;
      }
      return original.apply(this, args);
    };
  });
  await page.goto(new URL("#metrics", base).href, { waitUntil: "domcontentloaded" });
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  assert.equal(await page.locator(".shell").count(), 0);
  assert.equal(new URL(page.url()).hash, "#metrics");
  await snap(page, "11-sign-in.png");
  await signIn(page, login.password + "!", 401);
  await page.getByRole("alert").getByText("Incorrect username or password.").waitFor();
  assert.equal(new URL(page.url()).hash, "#metrics");
  assert.equal(await page.locator(".shell").count(), 0);
  await signIn(page);
  const cookie = (await desktop.cookies()).find(cookie => cookie.name === "eventguard_session");
  assert.ok(cookie?.httpOnly && cookie.sameSite === "Strict");
  assert.equal(await page.evaluate(() => document.cookie.includes("eventguard_session")), false);
  await page.getByRole("status", { name: "Loading dashboard" }).waitFor();
  await signedInOverview(page);
  assert.equal(await page.locator(".shell").evaluate(shell => getComputedStyle(shell).animationName), "sign-in-enter");
  await page.getByText("Delivery performance", { exact: true }).waitFor();
  const drift = page.locator(".drift-track.near");
  const startY = await drift.evaluate(track => track.getBoundingClientRect().top);
  await page.waitForFunction(y => document.querySelector(".drift-track.near").getBoundingClientRect().top < y - 2, startY);
  await snap(page, "01-desktop-overview.png");
  await page.locator(".sidebar").getByText("Mock data", { exact: true }).waitFor();
  const account = page.locator(".sidebar .account-card");
  await account.getByText("Admin", { exact: true }).waitFor();
  assert.equal(await account.getByText("Barath", { exact: true }).count(), 1);
  assert.equal(await account.locator(".account-icon svg").count(), 1);
  assert.equal(await page.getByText("Local workspace", { exact: true }).count(), 0);
  assert.equal(await account.getByText("Mock data", { exact: true }).count(), 0);
  await page.locator(".top-left").getByText("Workspace", { exact: true }).waitFor();
  assert.equal(await page.locator(".operating-strip > div").count(), 3);
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await page.getByText("Demo data refreshed.").waitFor();
  await page.getByRole("button", { name: "Dismiss notification" }).click();
  checks.push("Overview starts with four cards, UTC topbar date, mock footer, refresh and dismissible toast");

  await page.mouse.move(1080, 119, { steps: 16 });
  await page.waitForFunction(() => document.documentElement.dataset.enhancedPointer === "active");
  await page.waitForTimeout(130);
  assert.ok(await page.evaluate(() => {
    const canvas = document.querySelector(".trailing-cursor");
    const d = canvas.width / innerWidth;
    const sample = canvas.getContext("2d").getImageData(Math.round(1080 * d), Math.round(119 * d), 1, 1).data;
    return sample[1] > sample[0] && sample[3] > 100;
  }));
  assert.deepEqual(await page.evaluate(() => window.eventguardDot), { x: 1080, y: 119, radius: 3 });
  await page.mouse.move(960, 155);
  await page.waitForFunction(() => window.eventguardDot?.x === 960 && window.eventguardRing.x > 970);
  await page.waitForFunction(() => window.eventguardRing.x === 960 && window.eventguardRing.y === 155);
  assert.equal(await page.evaluate(() => window.eventguardRing.radius), 21.5);
  assert.equal(await page.evaluate(() => window.eventguardLineCount), 0);
  await snap(page, "09-network-cursor.png");
  const refresh = page.getByRole("button", { name: "Refresh", exact: true });
  await refresh.hover();
  await snap(page, "10-cursor-button-hover.png");
  assert.equal(await page.evaluate(() => window.eventguardRing.radius), 21.5);
  await refresh.click();
  await page.getByText("Demo data refreshed.").waitFor();
  await page.getByRole("button", { name: "Dismiss notification" }).click();
  await page.waitForTimeout(720);
  const settled = await page.evaluate(() => window.eventguardCanvasFrames);
  await page.waitForTimeout(180);
  assert.equal(await page.evaluate(() => window.eventguardCanvasFrames), settled);
  const effects = page.getByRole("button", { name: "Enhanced cursor effects" });
  await effects.click();
  await page.mouse.move(850, 250);
  assert.equal(await page.locator("html").getAttribute("data-enhanced-pointer"), null);
  await effects.click();
  await page.mouse.move(880, 350, { steps: 5 });
  await page.waitForFunction(() => document.documentElement.dataset.enhancedPointer === "active");
  await page.emulateMedia({ reducedMotion: "reduce" });
  assert.equal(await drift.evaluate(track => getComputedStyle(track).animationName), "none");
  await page.mouse.move(900, 350);
  assert.equal(await page.locator(".trailing-cursor").evaluate(canvas => getComputedStyle(canvas).display), "none");
  assert.equal(await page.locator("html").getAttribute("data-enhanced-pointer"), null);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  checks.push("Upward background drift, exact dot, trailing ring, no connecting lines, button click, idle and reduced motion");

  const overviewChart = page.getByRole("img", { name: /P95 delivery latency/ });
  await overviewChart.hover();
  await page.locator(".chart-tooltip").waitFor();
  assert.equal(await page.locator("html").getAttribute("data-enhanced-pointer"), null);
  await overviewChart.focus();
  await page.keyboard.press("ArrowLeft");
  await page.locator(".chart-crosshair").waitFor({ state: "attached" });
  await page.getByRole("button", { name: "Errors & timeouts" }).click();
  await page.getByRole("button", { name: "Timeout rate", exact: true }).click();
  assert.equal(await page.getByRole("button", { name: "Timeout rate", exact: true }).getAttribute("aria-pressed"), "false");
  await page.getByRole("button", { name: "15m" }).click();
  assert.equal(await page.getByRole("button", { name: "15m" }).getAttribute("aria-pressed"), "true");
  checks.push("Chart pointer and keyboard crosshair, time range and independent series toggle");

  const drawer = page.getByRole("dialog", { name: "Event details" });
  const anomaly = page.getByRole("dialog", { name: "Anomaly evidence" });

  async function assertEventDetails(fixture) {
    await drawer.getByRole("heading", { name: fixture.event_key, exact: true }).waitFor();
    await drawer.getByText(fixture.id, { exact: true }).waitFor();
  }

  const recentEvent = FIXTURES.events[2];
  const recentRow = page.locator(".recent-events .event-row").filter({ hasText: recentEvent.event_key });
  await recentRow.locator(".source-name").click();
  await assertEventDetails(recentEvent);
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });

  for (const fixture of FIXTURES.alerts.filter(alert => alert.active).slice(0, 3)) {
    const preview = page.locator(".recent-alerts").getByRole("button", { name: "View details for alert " + fixture.id });
    await preview.locator("strong").click();
    await anomaly.waitFor();
    assert.equal((await anomaly.locator("[data-alert-detail-id]").textContent()).trim(), fixture.id);
    await page.keyboard.press("Escape");
    await anomaly.waitFor({ state: "hidden" });
  }
  checks.push("Overview recent event row and all displayed anomaly previews open their matching drawers");

  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await page.locator(".shell.collapsed").waitFor();
  await page.keyboard.press("Shift+Tab");
  assert.ok(await account.evaluate(card => card === document.activeElement));
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".account-copy")).opacity === "1");
  await account.hover();
  await snap(page, "13-account-collapsed.png");
  await page.getByRole("link", { name: "Events", exact: true }).hover();
  await page.getByRole("link", { name: "Events", exact: true }).click();
  await pageTitle(page, "Delivery events");
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  const search = page.getByRole("textbox", { name: "Search events" });
  await search.hover();
  assert.equal(await search.evaluate(input => getComputedStyle(input).cursor), "text");
  assert.equal(await page.locator("html").getAttribute("data-enhanced-pointer"), null);
  await search.fill("nonexistent_event");
  await page.getByRole("heading", { name: "No matching events" }).waitFor();
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await page.getByLabel("Status filter").selectOption("FAILED");
  await page.getByLabel("Source filter").selectOption("order-service");
  assert.ok(await page.locator("tbody tr").count() > 0);
  assert.equal(await page.locator("tbody tr").filter({ hasNotText: "Failed" }).count(), 0);
  await page.getByLabel("Event type filter").selectOption("order.confirmed");
  assert.ok(await page.locator("tbody tr").count() > 0);
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await page.getByRole("button", { name: "Next page" }).click();
  await page.getByText(/11–20 of/).waitFor();
  await page.getByRole("button", { name: "Previous page" }).click();
  await page.getByLabel("Rows per page").selectOption("25");
  assert.equal(await page.locator("tbody tr").count(), 25);
  await page.getByLabel("Rows per page").selectOption("10");
  const firstEvent = FIXTURES.events[0];
  await page.getByRole("button", { name: "Copy event ID", exact: true }).first().click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), firstEvent.id);
  assert.equal(await drawer.count(), 0);
  await page.getByRole("button", { name: "Dismiss notification" }).click();
  await page.mouse.move(10, 2);
  await snap(page, "02-events.png");
  checks.push("Responsive sidebar, event filters, reset, pagination, clipboard and native input cursor");

  for (const [index, selector] of [[0, ".source-name"], [2, "td:nth-child(4)"], [3, "td:nth-child(5)"],
    [4, "td:nth-child(6)"], [5, "td:last-child"], [6, ".event-row-arrow"]]) {
    const fixture = FIXTURES.events[index];
    const row = page.locator(".event-row").filter({ hasText: fixture.event_key });
    const cell = row.locator(selector);
    await cell.hover();
    assert.equal(await page.locator("html").getAttribute("data-enhanced-pointer"), "active");
    await cell.click(selector === "td:last-child" ? { position: { x: 3, y: 3 } } : {});
    await assertEventDetails(fixture);
    if (index === 0) {
      const disabled = drawer.getByRole("button", { name: "Retry event" });
      assert.ok(await disabled.isDisabled());
      assert.equal(await disabled.getAttribute("class"), "button retry-action");
      assert.equal(await disabled.evaluate(button => getComputedStyle(button).cursor), "not-allowed");
      await drawer.getByText("Already delivered.", { exact: true }).waitFor();
      const appearance = await disabled.evaluate(button => getComputedStyle(button).backgroundColor);
      await disabled.hover();
      assert.equal(await disabled.evaluate(button => getComputedStyle(button).backgroundColor), appearance);
      assert.equal(await disabled.evaluate(button => getComputedStyle(button).boxShadow), "none");
    }
    await page.keyboard.press("Escape");
    await drawer.waitFor({ state: "hidden" });
    assert.ok(await row.locator(".event-link").evaluate(button => document.activeElement === button));
  }
  const selectable = page.locator(".event-row .source-name").first();
  const selectionBox = await selectable.boundingBox();
  await page.mouse.move(selectionBox.x + 1, selectionBox.y + selectionBox.height / 2);
  await page.mouse.down();
  await page.mouse.move(selectionBox.x + selectionBox.width - 1, selectionBox.y + selectionBox.height / 2, { steps: 12 });
  await page.mouse.up();
  assert.ok(await page.evaluate(() => window.getSelection().toString().length > 0));
  assert.equal(await drawer.count(), 0);
  await page.evaluate(() => window.getSelection().removeAllRanges());
  checks.push("Event rows open from multiple cells and whitespace; text stays selectable, copy stays isolated, disabled retry stays muted");

  const trigger = page.getByRole("button", { name: "evt_11245", exact: true });
  await trigger.focus();
  await page.keyboard.press("Enter");
  await drawer.getByRole("heading", { name: "Delivery timeline" }).waitFor();
  assert.equal(await drawer.locator(".timeline li").count(), 6);
  await drawer.getByText("Mock payload", { exact: true }).click();
  await drawer.locator("pre").waitFor();
  await drawer.evaluate(element => element.scrollTop = 0);
  await snap(page, "03-event-details.png");
  const retry = drawer.getByRole("button", { name: "Retry event" });
  assert.ok(await retry.isEnabled());
  assert.ok((await retry.getAttribute("class")).includes("primary"));
  await retry.click();
  const modal = page.getByRole("dialog", { name: "Schedule a mock retry?" });
  await modal.waitFor();
  await snap(page, "07-manual-retry.png");
  await modal.getByRole("button", { name: "Confirm mock retry" }).click();
  await drawer.getByText("Mock retry scheduled. No delivery request was sent.").waitFor();
  assert.equal(await drawer.locator(".timeline li").count(), 6);
  assert.equal(await retry.isDisabled(), true);
  await drawer.getByText("Retry already scheduled.", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });
  assert.equal(await trigger.evaluate(button => document.activeElement === button), true);
  await page.getByRole("button", { name: "Dismiss notification" }).click();
  checks.push("Drawer, timeline, payload preview, modal, mock retry, Escape and focus restoration");

  await page.getByRole("link", { name: "Metrics", exact: true }).click();
  await pageTitle(page, "Receiver metrics");
  assert.equal(await page.locator(".metrics-grid svg[role=img]").count(), 5);
  const metricsChart = page.getByRole("img", { name: /P95 latency/ });
  const box = await metricsChart.boundingBox();
  for (const [index, text] of [[13, "Sparse window"], [14, "Empty window"]]) {
    await page.mouse.move(box.x + 49 + (box.width - 62) * index / 59, box.y + 75);
    await page.locator(".chart-tooltip").getByText(new RegExp(text)).waitFor();
    await page.locator(".chart-tooltip").getByText("—", { exact: true }).waitFor();
  }
  await page.mouse.move(8, 5);
  await snap(page, "04-metrics.png");
  checks.push("All five metrics, explicit empty and sparse windows, null tooltip values");

  await page.getByRole("link", { name: "Anomaly Alerts", exact: true }).click();
  await pageTitle(page, "Anomaly alerts");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await skip.focus();
  await page.keyboard.press("Enter");
  assert.equal(await page.evaluate(() => location.hash), "#alerts");
  assert.equal(await page.evaluate(() => document.activeElement.id), "main-content");
  await page.getByLabel("Alert activity").selectOption("false");
  assert.equal(await page.locator(".alert-record .badge.red").count(), 0);
  await page.getByLabel("Alert model version").selectOption("if-3eed57f24e1005ca");
  assert.equal(await page.locator(".alert-record").count(), 1);
  await page.getByLabel("Alert model version").selectOption("");
  await page.getByLabel("Alert activity").selectOption("");
  const alertSearch = page.getByRole("textbox", { name: "Search alerts" });
  await alertSearch.fill(FIXTURES.alerts[0].id);
  assert.equal(await page.locator(".alert-record").count(), 1);
  await alertSearch.fill("does-not-exist");
  await page.getByText("No matching alerts").waitFor();
  await alertSearch.clear();
  assert.equal(await page.locator(".alert-record").count(), FIXTURES.alerts.length);
  assert.deepEqual(await page.evaluate(() =>
    [...document.querySelectorAll(".trailing-cursor,.network-atmosphere,.network-drift")].map(el => getComputedStyle(el).pointerEvents)),
  ["none", "none", "none"]);
  await page.mouse.move(8, 5);
  await snap(page, "05-anomaly-alerts.png");

  for (const [index, fixture] of FIXTURES.alerts.entries()) {
    const card = page.getByRole("button", { name: "View details for alert " + fixture.id });
    await card.locator(".alert-values").click({ position: { x: 12, y: 9 } });
    await anomaly.waitFor();
    assert.equal((await anomaly.locator("[data-alert-detail-id]").textContent()).trim(), fixture.id);
    assert.equal(await anomaly.locator(".detail-title .badge").textContent(), fixture.active ? "Active" : "Inactive");
    assert.deepEqual(await anomaly.locator("time").evaluateAll(times => times.map(time => time.dateTime)),
      [fixture.window_start, fixture.window_end, fixture.first_detected_at]);
    assert.equal(await anomaly.locator(".evidence > div").count(), 5);
    assert.equal(await anomaly.locator(".score-values strong").first().textContent(), String(fixture.score));
    assert.equal(await anomaly.locator(".score-values strong").last().textContent(), String(fixture.threshold));
    await anomaly.getByText(fixture.model_version, { exact: true }).waitFor();
    await anomaly.getByText(/flagged this window because its decision score was/).waitFor();
    if (index === 0) {
      const threshold = anomaly.getByRole("button", { name: "Inspect stored threshold" });
      await threshold.hover();
      assert.equal(await threshold.getAttribute("aria-pressed"), "true");
      await anomaly.getByRole("button", { name: "Inspect decision score" }).focus();
      await page.keyboard.press("Space");
      assert.equal(await anomaly.locator(".score-inspection").textContent(), "Decision score: " + fixture.score);
      await snap(page, "06-anomaly-details.png");
      await anomaly.getByRole("button", { name: "Close" }).click();
    } else await page.keyboard.press("Escape");
    await anomaly.waitFor({ state: "hidden" });
    assert.equal(await card.evaluate(button => document.activeElement === button), true);
  }
  const keyboardCard = page.getByRole("button", { name: "View details for alert " + FIXTURES.alerts.at(-1).id });
  await keyboardCard.focus();
  await page.keyboard.press("Space");
  await anomaly.waitFor();
  assert.equal((await anomaly.locator("[data-alert-detail-id]").textContent()).trim(), FIXTURES.alerts.at(-1).id);
  await page.keyboard.press("Escape");
  await anomaly.waitFor({ state: "hidden" });
  assert.equal(await page.locator(".trailing-cursor").count(), 1);
  checks.push("All " + FIXTURES.alerts.length + " alert cards open their own drawer from the card body; keyboard, scale, status and timestamps verified");
  await keyboardCard.click();
  await anomaly.waitFor();
  await page.reload();
  await pageTitle(page, "Anomaly alerts");
  assert.equal(new URL(page.url()).hash, "#alerts");
  assert.equal(await page.getByRole("link", { name: "Anomaly Alerts", exact: true }).getAttribute("aria-current"), "page");
  assert.equal(await page.getByRole("dialog").count(), 0);
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
  const staleSession = await page.request.get(new URL("/api/auth/session", base).href);
  assert.equal(staleSession.status(), 401);
  assert.equal((await desktop.cookies()).some(cookie => cookie.name === "eventguard_session"), false);
  assert.equal(await page.locator(".shell").count(), 0);

  await page.clock.install();
  await signIn(page);
  await signedInOverview(page);
  await page.getByRole("link", { name: "Events", exact: true }).click();
  await pageTitle(page, "Delivery events");
  const sessionSearch = page.getByRole("textbox", { name: "Search events" });
  await sessionSearch.fill("evt_11245");
  await page.getByRole("button", { name: "evt_11245", exact: true }).click();
  await drawer.getByRole("button", { name: "Retry event" }).click();
  await page.getByRole("dialog", { name: "Schedule a mock retry?" }).waitFor();
  await page.clock.fastForward(3_601_000);
  await page.getByRole("alert").getByText("Your session expired. Sign in again to continue.").waitFor();
  assert.equal(await page.locator(".shell").count(), 0);
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(new URL(page.url()).hash, "#events");

  await page.clock.setSystemTime(Date.now());
  await signIn(page);
  await signedInOverview(page);
  await page.getByRole("link", { name: "Events", exact: true }).click();
  await pageTitle(page, "Delivery events");
  assert.equal(await sessionSearch.inputValue(), "");
  assert.equal(await page.getByRole("dialog").count(), 0);
  checks.push("Protected deep link, failed and successful login, Overview breadcrumb and sidebar, valid refresh, logout, expiration and clean re-login");
  await desktop.close();
  checks.push("Alert filters, historic model, threshold scale, five evidence values and one cursor instance");

  const tablet = await browser.newContext({ ...devices["iPad Mini"], viewport: { width: 768, height: 1024 } });
  const medium = await tablet.newPage();
  instrument(medium);
  await medium.goto(base);
  await signIn(medium);
  await overviewReady(medium);
  await medium.getByText("Delivery performance", { exact: true }).waitFor();
  await noPageOverflow(medium);
  await tablet.close();

  const mobile = await browser.newContext({ ...devices["iPhone 13"], defaultBrowserType: "chromium" });
  const phone = await mobile.newPage();
  instrument(phone);
  await phone.goto(base);
  await signIn(phone);
  await overviewReady(phone);
  await phone.getByText("Delivery performance", { exact: true }).waitFor();
  await snap(phone, "08-mobile-overview.png");
  assert.equal(await phone.locator(".trailing-cursor").evaluate(canvas => getComputedStyle(canvas).display), "none");
  assert.equal(await phone.getByRole("button", { name: "Enhanced cursor effects" }).isVisible(), false);
  await phone.getByRole("button", { name: "Open navigation" }).tap();
  const phoneNav = phone.getByRole("dialog", { name: "Navigation" });
  await phoneNav.locator(".account-card").getByText("Barath", { exact: true }).waitFor();
  await snap(phone, "14-account-mobile.png");
  await phone.getByRole("navigation", { name: "Monitoring pages" }).getByRole("link", { name: "Events", exact: true }).tap();
  await pageTitle(phone, "Delivery events");
  await phone.getByRole("textbox", { name: "Search events" }).waitFor();
  assert.equal(await phone.locator(".table-scroll").evaluate(element => element.scrollWidth > element.clientWidth), true);
  await phone.locator(".event-row .source-name").first().tap();
  const phoneEvent = phone.getByRole("dialog", { name: "Event details" });
  await phoneEvent.getByText(FIXTURES.events[0].id, { exact: true }).waitFor();
  await noPageOverflow(phone);
  assert.ok(await phoneEvent.evaluate(drawer => drawer.scrollWidth <= drawer.clientWidth + 1));
  await phoneEvent.getByRole("button", { name: "Close" }).tap();
  await phoneEvent.waitFor({ state: "hidden" });
  await phone.getByRole("button", { name: "Open navigation" }).tap();
  await phone.getByRole("navigation", { name: "Monitoring pages" }).getByRole("link", { name: "Anomaly Alerts", exact: true }).tap();
  const phoneCard = phone.getByRole("button", { name: "View details for alert " + FIXTURES.alerts.at(-1).id });
  await pageTitle(phone, "Anomaly alerts");
  await phoneCard.tap();
  const phoneDrawer = phone.getByRole("dialog", { name: "Anomaly evidence" });
  await phoneDrawer.waitFor();
  assert.equal((await phoneDrawer.locator("[data-alert-detail-id]").textContent()).trim(), FIXTURES.alerts.at(-1).id);
  assert.equal(await phoneDrawer.evaluate(drawer => drawer.scrollWidth <= drawer.clientWidth + 1), true);
  await phoneDrawer.getByRole("button", { name: "Close" }).tap();
  await phoneDrawer.waitFor({ state: "hidden" });
  await phone.getByRole("button", { name: "Open navigation" }).tap();
  await phone.getByRole("navigation", { name: "Monitoring pages" }).getByRole("link", { name: "Metrics", exact: true }).tap();
  await pageTitle(phone, "Receiver metrics");
  assert.equal(await phone.locator(".metrics-grid svg[role=img]").count(), 5);
  await phone.setViewportSize({ width: 320, height: 650 });
  await topbarReady(phone);
  checks.push("Touch event and anomaly drawers, and aligned topbar at 320 px");
  await mobile.close();
  checks.push("Tablet and touch-phone layouts, mobile navigation, bounded table overflow");

  const clockPath = process.env.EVENTGUARD_VERIFY_CLOCK;
  if (clockPath) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const authPage = await context.newPage();
    instrument(authPage);
    let now = Math.floor(Date.now() / 1000) * 1000;
    const syncServer = () => writeFileSync(clockPath, String(now / 1000));
    async function advance(minutes) {
      now += minutes * 60_000;
      syncServer();
      await authPage.clock.fastForward(minutes * 60_000);
    }
    const sessionUrl = new URL("/api/auth/session", base).href;
    const renewUrl = new URL("/api/auth/renew", base).href;
    const origin = new URL(base).origin;
    const status = () => authPage.request.get(sessionUrl);
    const warning = authPage.getByRole("dialog", { name: "Session ending soon" });
    syncServer();
    await authPage.clock.install({ time: new Date(now) });
    await authPage.goto(base);
    await signIn(authPage);
    await signedInOverview(authPage);
    const issued = await (await status()).json();
    assert.equal(Date.parse(issued.expires_at) - now, 3_600_000);
    assert.equal(Date.parse(issued.absolute_expires_at) - now, 28_800_000);
    await advance(30);
    assert.deepEqual(await (await status()).json(), issued);
    await authPage.reload();
    await overviewReady(authPage);
    assert.deepEqual(await (await status()).json(), issued);
    await advance(28);
    await warning.waitFor();
    await warning.getByText(/Time remaining/).waitFor();
    await snap(authPage, "15-session-idle-warning.png");
    const [continued] = await Promise.all([
      authPage.waitForResponse(renewUrl),
      warning.getByRole("button", { name: "Continue session" }).click(),
    ]);
    assert.equal(continued.status(), 200);
    const next = await continued.json();
    assert.equal(Date.parse(next.expires_at) - now, 3_600_000);
    assert.equal(next.absolute_expires_at, issued.absolute_expires_at);
    await warning.waitFor({ state: "hidden" });
    await advance(60);
    await authPage.getByText("Your session expired. Sign in again to continue.").waitFor();
    assert.equal((await status()).status(), 401);
    assert.equal((await authPage.request.post(renewUrl, { headers: { Origin: origin } })).status(), 401);

    await signIn(authPage);
    await signedInOverview(authPage);
    const fresh = await (await status()).json();
    assert.notEqual(fresh.absolute_expires_at, issued.absolute_expires_at);
    for (const [index, minutes] of [55, 55, 55, 55, 55, 55, 55, 34].entries()) {
      await advance(minutes);
      const link = authPage.getByRole("link", { name: index % 2 ? "Overview" : "Events", exact: true });
      const [result] = await Promise.all([authPage.waitForResponse(renewUrl), link.click()]);
      assert.equal(result.status(), 200);
      assert.equal((await result.json()).absolute_expires_at, fresh.absolute_expires_at);
    }
    await advance(58);
    const [nearCap] = await Promise.all([
      authPage.waitForResponse(renewUrl),
      warning.getByRole("button", { name: "Continue session" }).click(),
    ]);
    assert.equal(nearCap.status(), 200);
    assert.equal((await nearCap.json()).expires_at, fresh.absolute_expires_at);
    await advance(1);
    await warning.getByText(/eight-hour session limit/).waitFor();
    assert.equal(await warning.getByRole("button", { name: "Continue session" }).count(), 0);
    await snap(authPage, "16-session-absolute-warning.png");
    await advance(2);
    await authPage.getByText("Your session expired. Sign in again to continue.").waitFor();
    assert.equal((await status()).status(), 401);
    assert.equal((await authPage.request.post(renewUrl, { headers: { Origin: origin } })).status(), 401);
    await signIn(authPage);
    await signedInOverview(authPage);
    await advance(58);
    await warning.getByRole("button", { name: "Sign out" }).click();
    await authPage.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
    assert.equal((await status()).status(), 401);
    await context.close();
    checks.push("Real server and browser clock: polling and reload, idle warning and continuation, activity renewal, absolute warning and cap, expired renewals, modal logout");
  }

  if (process.env.EVENTGUARD_RECORD === "1") {
    const videoContext = await browser.newContext({ viewport: { width: 1440, height: 900 },
      recordVideo: { dir: destination, size: { width: 1280, height: 800 } } });
    const clip = await videoContext.newPage();
    instrument(clip);
    await clip.goto(base);
    await signIn(clip);
    await clip.getByText("Delivery performance", { exact: true }).waitFor();
    for (const [x, y] of [[1060, 120], [875, 150], [625, 245], [1287, 30], [885, 460], [125, 190]]) {
      await clip.mouse.move(x, y, { steps: 20 }); await clip.waitForTimeout(400);
    }
    await clip.getByRole("link", { name: "Events", exact: true }).click();
    await clip.waitForTimeout(650);
    await clip.getByRole("button", { name: "evt_11245", exact: true }).click();
    await clip.waitForTimeout(650);
    await clip.getByRole("button", { name: "Retry event" }).click();
    await clip.waitForTimeout(900);
    await clip.keyboard.press("Escape");
    await clip.waitForTimeout(220);
    await clip.keyboard.press("Escape");
    await clip.waitForTimeout(220);
    await clip.getByRole("link", { name: "Metrics", exact: true }).click();
    await clip.waitForTimeout(550);
    await clip.getByRole("img", { name: /P95 latency/ }).hover();
    await clip.waitForTimeout(650);
    const video = clip.video();
    await videoContext.close();
    await video.saveAs(resolve(destination, "dashboard-demo.webm"));
    await video.delete();
    checks.push("Short Chrome recording of movement, navigation, chart and retry interactions");
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(backendRequests, []);
  console.log(checks.map(check => "PASS " + check).join("\n"));
  console.log("PASS No unexpected browser errors/warnings or direct requests to backend ports");
} finally {
  await browser.close();
}
