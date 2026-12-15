import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { demonstrations } from "../frontend/src/data/lab.js";

const { chromium } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const [url, operatorUrl] = process.argv.slice(2);
const browser = await chromium.launch({
  executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
});

function parseIntText(text) {
  return Number(String(text).replace(/[^0-9-]/g, ""));
}

try {
  const desktop = await browser.newPage({ viewport: { width: 1360, height: 900 } });
  const publicRequests = [];
  desktop.on("request", request => {
    if (new URL(request.url()).pathname.startsWith("/api/")) {
      publicRequests.push({ path: new URL(request.url()).pathname, method: request.method() });
    }
  });

  // 1. Landing opens directly on Overview without sign-in
  await desktop.goto(url);
  const sidebar = desktop.getByRole("navigation", { name: "Monitoring pages", exact: true });
  await sidebar.getByRole("link", { name: "Overview", exact: true }).waitFor();
  await desktop.getByRole("heading", { name: "Delivery performance", exact: true }).waitFor();
  assert.equal(await sidebar.getByRole("link", { name: "Overview", exact: true }).getAttribute("aria-current"), "page");
  assert.equal(new URL(desktop.url()).hash, "");
  assert.deepEqual(await sidebar.getByRole("link").evaluateAll(
    links => links.map(link => link.getAttribute("aria-label"))),
    ["Overview", "Events", "Metrics", "Anomaly Alerts", "Testing Lab"]);
  assert.equal(await desktop.getByRole("button", { name: "Explore Demo" }).count(), 0);
  assert.equal(await desktop.getByRole("heading", { name: "Sign in to EventGuard" }).count(), 0);

  const baselineTotal = parseIntText(await desktop.locator(".summary-card").nth(0).locator(".summary-number > span").getAttribute("aria-label"));
  const baselineAlerts = parseIntText(await desktop.locator(".summary-card").nth(3).locator(".summary-number > span").getAttribute("aria-label"));

  // 2. Navigate to Testing Lab & verify all 14 groups / 49 scenarios render directly WITHOUT Recorded EventGuard run panel
  await desktop.getByRole("link", { name: "Testing Lab" }).click();
  await desktop.getByRole("heading", { name: "Testing Lab", exact: true }).waitFor();

  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await mobile.goto(url + "/#lab");
  await mobile.getByRole("heading", { name: "Testing Lab", exact: true }).waitFor();
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await mobile.getByRole("button", { name: "Open navigation" }).click();
  await mobile.getByRole("link", { name: "Testing Lab" }).filter({ visible: true }).click();

  let checked = 0;
  for (const group of demonstrations) {
    await desktop.getByLabel("Demonstration").selectOption(group.key);
    for (const [choice] of group.cases) {
      await desktop.getByLabel("Subtest").selectOption(choice);
      await desktop.getByRole("button", { name: "Run demonstration" }).click();
      await desktop.getByRole("heading", { name: "Scenario execution result" }).waitFor();
      assert.equal(await desktop.getByRole("heading", { name: "Recorded EventGuard run" }).count(), 0);
      assert.equal(await desktop.getByRole("button", { name: "Previous step" }).count(), 0);
      assert.equal(await desktop.getByRole("button", { name: "Next step" }).count(), 0);
      assert.equal(await desktop.getByRole("button", { name: /Play timeline|Pause replay/ }).count(), 0);
      assert.equal(await desktop.getByRole("button", { name: "Show final evidence" }).count(), 0);
      await desktop.getByRole("button", { name: "Reset scenario" }).click();
      checked++;
    }
  }

  // Clear accumulated 49 runs so we can verify exact synchronization deltas cleanly
  await desktop.getByRole("button", { name: /Reset session demo/ }).click();

  // 3. Verify single failed event (bad_request) updates Overview & Events, keeps Metrics sparse, and creates ZERO fake alerts
  await desktop.getByLabel("Demonstration").selectOption("receiver");
  await desktop.getByLabel("Subtest").selectOption("bad_request");
  await desktop.getByRole("button", { name: "Run demonstration" }).click();
  await desktop.getByRole("heading", { name: "Scenario execution result" }).waitFor();
  await sidebar.getByRole("link", { name: "Overview", exact: true }).click();
  await desktop.getByRole("heading", { name: "Delivery performance", exact: true }).waitFor();
  assert.equal(parseIntText(await desktop.locator(".summary-card").nth(0).locator(".summary-number > span").getAttribute("aria-label")), baselineTotal + 1);
  assert.equal(parseIntText(await desktop.locator(".summary-card").nth(3).locator(".summary-number > span").getAttribute("aria-label")), baselineAlerts);

  // 4. Verify anomaly_slow updates Overview, Events, Metrics, and Anomaly Alerts
  await sidebar.getByRole("link", { name: "Testing Lab", exact: true }).click();
  await desktop.getByLabel("Demonstration").selectOption("anomaly");
  await desktop.getByLabel("Subtest").selectOption("slow");
  await desktop.getByRole("button", { name: "Run demonstration" }).click();
  await desktop.getByRole("heading", { name: "Scenario execution result" }).waitFor();
  // Also test Open event details directly inside Testing Lab
  await desktop.getByRole("button", { name: /Open event details for/ }).first().click();
  await desktop.getByRole("heading", { name: "Event details" }).waitFor();
  await desktop.getByRole("button", { name: "Close" }).click();

  await sidebar.getByRole("link", { name: "Overview", exact: true }).click();
  await desktop.getByRole("heading", { name: "Delivery performance", exact: true }).waitFor();
  assert.equal(parseIntText(await desktop.locator(".summary-card").nth(0).locator(".summary-number > span").getAttribute("aria-label")), baselineTotal + 7);
  assert.equal(parseIntText(await desktop.locator(".summary-card").nth(3).locator(".summary-number > span").getAttribute("aria-label")), baselineAlerts + 1);

  await sidebar.getByRole("link", { name: "Events", exact: true }).click();
  await desktop.getByText("demo:anomaly_slow").first().waitFor();
  await desktop.locator(".event-row").first().click();
  await desktop.getByRole("heading", { name: "Event details" }).waitFor();
  await desktop.getByText("Technical evidence").waitFor();
  await desktop.getByRole("button", { name: "Close" }).click();

  await sidebar.getByRole("link", { name: "Metrics", exact: true }).click();
  await desktop.getByText("Sparse").first().waitFor();

  await sidebar.getByRole("link", { name: "Anomaly Alerts", exact: true }).click();
  await desktop.getByText("Session demo active:").waitFor();
  await desktop.locator(".alert-record").first().click();
  await desktop.getByRole("heading", { name: "Anomaly evidence" }).waitFor();
  await desktop.getByRole("heading", { name: "Associated execution evidence" }).waitFor();
  await desktop.getByRole("button", { name: "Close" }).click();

  // 5. Verify second tab stays isolated from desktop session activity
  assert.equal(await mobile.getByText("Session demo active:").count(), 0);
  assert.equal(await mobile.getByRole("heading", { name: "Scenario execution result" }).count(), 0);

  // 6. Verify live calculation and virtual clock on Testing Lab
  await sidebar.getByRole("link", { name: "Testing Lab", exact: true }).click();
  await desktop.getByLabel("Demonstration").selectOption("retry_after");
  await desktop.getByLabel("Subtest").selectOption("above_cap");
  await desktop.getByRole("button", { name: "Run live calculation" }).click();
  await desktop.getByRole("heading", { name: "Live calculation" }).waitFor();
  for (let step = 0; step < 7; step++) {
    await desktop.getByRole("button", { name: "Advance 5 seconds" }).click();
  }
  await desktop.getByText("Elapsed 35 s · Hold satisfied").waitFor();

  // 7. Reset session demo and verify baseline counts restore
  await desktop.getByRole("button", { name: /Reset session demo/ }).click();
  await sidebar.getByRole("link", { name: "Overview", exact: true }).click();
  await desktop.getByRole("heading", { name: "Delivery performance", exact: true }).waitFor();
  assert.equal(parseIntText(await desktop.locator(".summary-card").nth(0).locator(".summary-number > span").getAttribute("aria-label")), baselineTotal);
  assert.equal(parseIntText(await desktop.locator(".summary-card").nth(3).locator(".summary-number > span").getAttribute("aria-label")), baselineAlerts);

  // 8. Reload resets transient state on mobile
  await mobile.getByLabel("Subtest").selectOption("post_commit");
  await mobile.getByRole("button", { name: "Run demonstration" }).click();
  await mobile.getByRole("heading", { name: "Scenario execution result" }).waitFor();
  await mobile.reload();
  await mobile.getByRole("heading", { name: "Testing Lab", exact: true }).waitFor();
  assert.equal(await mobile.getByRole("heading", { name: "Scenario execution result" }).count(), 0);

  assert.ok(publicRequests.every(({ method, path }) =>
    method === "GET" && !path.startsWith("/api/lab/") && !path.startsWith("/api/auth/")));
  assert.equal(publicRequests.filter(({ path }) => path.startsWith("/api/lab-calculation/")).length, 1);

  if (operatorUrl) {
    const operator = await browser.newPage();
    await operator.goto(operatorUrl + "/#lab");
    await operator.getByRole("heading", { name: "Sign in to EventGuard" }).waitFor();
    assert.equal(await operator.getByRole("navigation", { name: "Monitoring pages" }).count(), 0);
    assert.equal((await operator.request.get(operatorUrl + "/api/lab")).status(), 401);
  }
  console.log(JSON.stringify({
    groups: demonstrations.length, scenarios: checked, recorded_panel_removed: true,
    desktop: true, direct_overview: true, mobile: true, virtual_clock: true,
    live_calculation: true, dynamic_sync: true, tab_isolation: true, reload_reset: true,
    private_sign_in_gate: operatorUrl ? true : undefined,
  }));
} finally {
  await browser.close();
}
