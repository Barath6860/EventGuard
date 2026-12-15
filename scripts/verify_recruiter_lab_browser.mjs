import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { demonstrations } from "../frontend/src/data/lab.js";

const { chromium } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const [url, operatorUrl] = process.argv.slice(2);
const browser = await chromium.launch({
  executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
try {
  const desktop = await browser.newPage({ viewport: { width: 1360, height: 900 } });
  const publicRequests = [];
  desktop.on("request", request => {
    if (new URL(request.url()).pathname.startsWith("/api/")) {
      publicRequests.push({ path: new URL(request.url()).pathname, method: request.method() });
    }
  });
  await desktop.goto(url);
  const sidebar = desktop.getByRole("navigation", { name: "Monitoring pages" });
  await sidebar.getByRole("link", { name: "Overview", exact: true }).waitFor();
  await desktop.getByRole("heading", { name: "Delivery performance", exact: true }).waitFor();
  assert.equal(await sidebar.getByRole("link", { name: "Overview", exact: true }).getAttribute("aria-current"), "page");
  assert.equal(new URL(desktop.url()).hash, "");
  assert.deepEqual(await sidebar.getByRole("link").evaluateAll(
    links => links.map(link => link.getAttribute("aria-label"))),
    ["Overview", "Events", "Metrics", "Anomaly Alerts", "Testing Lab"]);
  assert.equal(await desktop.getByRole("button", { name: "Explore Demo" }).count(), 0);
  assert.equal(await desktop.getByRole("heading", { name: "Webhook delivery you can inspect" }).count(), 0);
  assert.equal(await desktop.getByRole("heading", { name: "Sign in to EventGuard" }).count(), 0);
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
      await desktop.getByRole("button", { name: /Run demonstration|Replay demonstration/ }).click();
      await desktop.getByRole("heading", { name: "Recorded EventGuard run" }).waitFor();
      await desktop.getByRole("button", { name: "Show final evidence" }).click();
      await desktop.getByText("End of the recorded run.").waitFor();
      await desktop.getByRole("button", { name: "Reset demonstration" }).click();
      checked++;
    }
  }
  await desktop.getByLabel("Demonstration").selectOption("retry_after");
  await desktop.getByLabel("Subtest").selectOption("above_cap");
  await desktop.getByRole("button", { name: "Run live calculation" }).click();
  await desktop.getByRole("heading", { name: "Live calculation" }).waitFor();
  for (let step = 0; step < 7; step++) {
    await desktop.getByRole("button", { name: "Advance 5 seconds" }).click();
  }
  await desktop.getByText("Elapsed 35 s · Hold satisfied").waitFor();
  assert.equal(await mobile.getByRole("heading", { name: "Live calculation" }).count(), 0);
  assert.equal(await mobile.getByRole("heading", { name: "Recorded EventGuard run" }).count(), 0);
  await mobile.getByLabel("Subtest").selectOption("post_commit");
  await mobile.getByRole("button", { name: "Run demonstration" }).click();
  await mobile.getByRole("button", { name: "Next step" }).click();
  await mobile.getByRole("heading", { name: "Generated events" }).waitFor();
  assert.equal(await mobile.getByRole("button", { name: "Open event details" }).count(), 0);
  await mobile.getByRole("button", { name: "Play timeline" }).click();
  await mobile.getByText("End of the recorded run.").waitFor({ timeout: 6000 });
  await mobile.getByRole("button", { name: "Replay demonstration" }).click();
  await mobile.getByText("Step 1 of", { exact: false }).waitFor();
  await mobile.reload();
  await mobile.getByRole("heading", { name: "Testing Lab", exact: true }).waitFor();
  assert.equal(await mobile.getByRole("heading", { name: "Recorded EventGuard run" }).count(), 0);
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
  console.log(JSON.stringify({ groups: demonstrations.length, scenarios: checked, desktop: true,
    direct_overview: true, mobile: true, virtual_clock: true, live_calculation: true,
    tab_isolation: true, reload_reset: true, private_sign_in_gate: operatorUrl ? true : undefined }));
} finally {
  await browser.close();
}
