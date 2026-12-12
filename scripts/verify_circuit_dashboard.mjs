import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const { chromium } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const url = process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:8099/";
const output = process.env.EVENTGUARD_LAB_EVIDENCE || "docs/milestone-17d-evidence/dashboard";
const login = JSON.parse(readFileSync(process.env.EVENTGUARD_LOGIN_FILE));
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
mkdirSync(output, { recursive: true });

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const endpoint = path => new URL("/api" + path, url).href;
  assert.equal((await page.request.get(endpoint("/dashboard/circuits"))).status(), 401);
  await page.goto(url);
  await page.getByLabel("Username", { exact: true }).fill(login.username);
  await page.getByLabel("Password", { exact: true }).fill(login.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  const overview = page.getByRole("region", { name: "Circuit breaker for order-confirmation" });
  await overview.getByText("CLOSED", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Testing Lab", exact: true }).click();
  await page.getByLabel("Demonstration", { exact: true }).selectOption("circuit");
  await page.getByLabel("Subtest", { exact: true }).selectOption("deferred");
  const start = page.waitForResponse(response => response.request().method() === "POST" &&
    response.url() === endpoint("/lab/runs"));
  await page.getByRole("button", { name: "Run demonstration" }).click();
  const reply = await start;
  assert.equal(reply.status(), 202);
  const run = await reply.json();
  const resultUrl = endpoint("/lab/runs/" + run.id);
  const getRun = async () => (await page.request.get(resultUrl)).json();
  let event;
  for (let i = 0; i < 30 && !event; i += 1) {
    event = (await getRun()).snapshots?.["Circuit opened"] &&
      (await getRun()).events.find(item => item.event_key === "payment-04" && item.wait_reason === "circuit");
    if (!event) await page.waitForTimeout(300);
  }
  assert.ok(event);
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await overview.getByText("OPEN", { exact: true }).waitFor();
  await overview.getByText("3 / 3", { exact: true }).waitFor();
  await page.screenshot({ path: output + "/overview-open.png" });
  const data = await (await page.request.get(endpoint("/dashboard/circuits"))).json();
  assert.equal(data[0].failure_threshold, 3);
  assert.ok(data[0].deferred_events >= 1);
  const row = page.getByText("payment-04", { exact: true }).first();
  await row.click();
  const drawer = page.getByRole("dialog", { name: "Event details" });
  await drawer.getByText("Waiting for the destination circuit", { exact: true }).waitFor();
  await page.screenshot({ path: output + "/drawer-waiting.png" });
  await drawer.getByRole("button", { name: "Close", exact: true }).click();
  const project = process.env.EVENTGUARD_ISOLATED_DOCKER_PROJECT;
  let restart;
  if (project?.startsWith("eventguard-circuit-")) {
    execFileSync("docker", ["compose", "-p", project, "restart", "backend"], { stdio: "ignore", timeout: 20000 });
    for (let i = 0; i < 30; i += 1) {
      const response = await page.request.get(endpoint("/dashboard/circuits"));
      if (response.ok()) {
        const state = (await response.json())[0];
        assert.equal(state.state, "OPEN");
        assert.equal(state.generation, data[0].generation);
        assert.equal(state.next_probe_at, data[0].next_probe_at);
        assert.equal((await page.request.get(resultUrl)).status(), 404);
        restart = { state, durable_open: true, previous_lab_run: 404 };
        break;
      }
      await page.waitForTimeout(300);
    }
    assert.ok(restart);
  }
  await overview.getByText("CLOSED", { exact: true }).waitFor({ timeout: 65_000 });
  const detail = await (await page.request.get(endpoint("/events/" + event.id))).json();
  assert.equal(detail.status, "DELIVERED");
  assert.deepEqual(errors, []);
  writeFileSync(output + "/dashboard.json", JSON.stringify({ initial: "CLOSED", open: data, restart,
    drawer_wait: "circuit", final: detail.status, run_id: run.id, errors }, null, 2));
  console.log("Dashboard and event drawer showed authenticated live circuit state through recovery.");
} finally {
  await browser.close();
}
