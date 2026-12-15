import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { demonstrations } from "../frontend/src/data/lab.js";

const { chromium } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const url = process.argv[2];
const browser = await chromium.launch({
  executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
try {
  const desktop = await browser.newPage({ viewport: { width: 1360, height: 900 } });
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const publicRequests = [];
  desktop.on("request", request => {
    if (new URL(request.url()).pathname.startsWith("/api/")) {
      publicRequests.push({ path: new URL(request.url()).pathname, method: request.method() });
    }
  });
  await desktop.goto(url);
  await desktop.getByRole("button", { name: "Explore Demo" }).click();
  await desktop.getByRole("link", { name: "Testing Lab" }).click();
  await desktop.getByRole("heading", { name: "Testing Lab", exact: true }).waitFor();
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
  assert.ok(publicRequests.every(({ method, path }) => method === "GET" && !path.startsWith("/api/lab/")));
  assert.equal(publicRequests.filter(({ path }) => path.startsWith("/api/lab-calculation/")).length, 1);
  console.log(JSON.stringify({ groups: demonstrations.length, scenarios: checked, desktop: true,
    mobile: true, virtual_clock: true, live_calculation: true, tab_isolation: true, reload_reset: true }));
} finally {
  await browser.close();
}
