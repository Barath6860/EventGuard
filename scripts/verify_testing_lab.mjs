import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const { chromium, devices } = await import(pathToFileURL(process.env.EVENTGUARD_PLAYWRIGHT));
const url = process.env.EVENTGUARD_DASHBOARD_URL || "http://127.0.0.1:5173/";
const browser = await chromium.launch({
  executablePath: process.env.EVENTGUARD_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
const login = JSON.parse(readFileSync(process.env.EVENTGUARD_LOGIN_FILE || ".env.auth-local/local-login.json"));
const folder = process.env.EVENTGUARD_LAB_EVIDENCE || "docs/interview-demos/media";
const saved = process.env.EVENTGUARD_LAB_RESUME && existsSync(folder + "/chrome-results.json") ? JSON.parse(readFileSync(folder + "/chrome-results.json", "utf8")) : {};
const results = saved.results || {};
const errors = [];
mkdirSync(folder, { recursive: true });

const plan = {
  receiver: ["normal", "unavailable", "slow", "timeout", "rate_limit", "bad_request", "post_commit", "invalid"],
  idempotency: ["duplicate_intake", "duplicate_receiver"],
  conflict: ["changed_content"],
  automatic: ["unavailable", "timeout", "rate_limit"],
  budget: ["exhaust", "manual_recovery"],
  retry_after: ["within_cap", "above_cap"],
  rollback: ["same_order"],
  anomaly: ["slow", "errors", "timeouts", "combined"],
  durability: ["external_restart"],
  concurrent: ["retry_race"],
  healthy: ["scheduled_wait"],
  eligibility: ["empty", "sparse", "normal", "abnormal"],
  circuit: ["closed", "opens", "deferred", "recovers", "reopens", "neutral", "retry_after", "concurrent", "crash", "default_budget"],
  webhook_security: ["valid", "missing", "invalid_signature", "tampered", "expired", "future",
    "duplicate", "invalid_payload", "conflict"],
};
const selectedGroups = process.env.EVENTGUARD_LAB_GROUPS?.split(",") || Object.keys(plan);
const finalStates = ["PASSED", "FAILED", "CANCELLED", "INCOMPLETE"];
const retryCodes = saved.retryCodes || [];
const authCodes = [];
let activeRunId;

function keep() {
  writeFileSync(folder + "/chrome-results.json", JSON.stringify({ results, errors, retryCodes, authCodes }, null, 2));
}
function note(message) { process.stdout.write(message + "\n"); }

async function signIn(page) {
  await page.goto(url);
  await page.getByLabel("Username", { exact: true }).fill(login.username);
  await page.getByLabel("Password", { exact: true }).fill(login.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.locator(".summary-card").first().waitFor();
}

async function snapshot(page, name) {
  await page.screenshot({ path: folder + "/" + name + ".png", animations: "disabled" });
}

async function route(page, name) {
  await page.goto(new URL("#" + name, url).href);
}

async function data(page) {
  const path = activeRunId ? "/api/lab/runs/" + activeRunId : "/api/lab";
  const response = await page.request.get(new URL(path, url).href, { timeout: 4000 });
  assert.equal(response.status(), 200);
  const body = await response.json();
  return activeRunId ? body : body.run;
}
async function waitRun(page, predicate, timeout = 265_000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const run = await data(page).catch(() => null);
    if (run && (predicate(run) || finalStates.includes(run.status))) return run;
    await new Promise(resolve => setTimeout(resolve, 275));
  }
  throw new Error("Timed out waiting for recorded experiment state.");
}

async function manuallyRetry(page) {
  await page.getByRole("button", { name: /Open event details/ }).first().click();
  const drawer = page.getByRole("dialog", { name: "Event details" });
  await drawer.getByText(/manual slots available/).waitFor();
  await drawer.getByRole("button", { name: "Retry event" }).click();
  const confirm = page.getByRole("button", { name: "Confirm retry" });
  const responsePromise = page.waitForResponse(response => response.request().method() === "POST" && /\/api\/events\/.+\/retry$/.test(response.url()));
  await confirm.click();
  const response = await responsePromise;
  retryCodes.push(response.status());
  assert.equal(response.status(), 202);
  await drawer.getByRole("button", { name: "Close", exact: true }).click();
  await drawer.waitFor({ state: "hidden" });
}

async function operator(page, group, test) {
  if (group === "budget" || (group === "circuit" && test === "default_budget")) {
    const exhaust = test === "exhaust" || test === "default_budget";
    const limits = exhaust ? [6, 7] : [6];
    for (const limit of limits) {
      const run = await waitRun(page, r => r.status === "WAITING_OPERATOR" && r.events[0]?.attempt_count === limit);
      if (finalStates.includes(run.status)) return;
      await manuallyRetry(page);
    }
    if (exhaust) {
      const run = await waitRun(page, r => r.action === "budget_probe");
      if (!run.action) return;
      await snapshot(page, "05-eight-attempts");
      await page.getByRole("button", { name: "Verify ninth reservation is rejected" }).click();
    }
  } else if (group === "retry_after" && test === "above_cap") {
    const run = await waitRun(page, r => r.action === "hold_probe");
    if (!run.action) return;
    await page.getByRole("button", { name: "Verify early retry is rejected" }).click();
    const hold = await waitRun(page, r => r.stage.startsWith("Hold expired"));
    if (!finalStates.includes(hold.status)) await manuallyRetry(page);
  } else if (group === "concurrent") {
    const run = await waitRun(page, r => r.action === "race");
    if (run.action) await page.getByRole("button", { name: "Send competing retry requests" }).click();
  } else if ((group === "circuit" && test === "crash") || group === "durability") {
    const project = process.env.EVENTGUARD_ISOLATED_DOCKER_PROJECT;
    if (project?.startsWith("eventguard-circuit-")) {
      const docker = (...args) => execFileSync(process.env.EVENTGUARD_DOCKER || "docker",
        ["compose", "-p", project, ...args], { stdio: "ignore", timeout: 20_000 });
      if (group === "circuit") {
        const opened = await waitRun(page, r => Boolean(r.snapshots["Before external worker restart"]));
        if (finalStates.includes(opened.status)) return;
        docker("restart", "worker");
      }
      const ready = await waitRun(page, r => group === "circuit"
        ? Boolean(r.snapshots["Owned committed probe"])
        : r.events.some(event => event.receipt && event.attempts.some(attempt => attempt.outcome === "STARTED")));
      if (finalStates.includes(ready.status)) return;
      docker("kill", "-s", "SIGKILL", "worker");
      docker("start", "worker");
    } else if (!process.env.EVENTGUARD_EXTERNAL_RECOVERY) {
      note("External recovery requires the dedicated isolated-worker procedure.");
    }

  }
}

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  const anonymous = await page.request.get(new URL("/api/lab", url).href);
  authCodes.push(anonymous.status());
  assert.equal(anonymous.status(), 401);
  await signIn(page);
  await page.getByRole("link", { name: "Testing Lab", exact: true }).click();
  await page.getByText("Receiver reachable", { exact: true }).waitFor();
  await snapshot(page, "00-testing-lab-desktop");
  const forged = await page.request.post(new URL("/api/lab/runs", url).href, {
    data: { group: "receiver", case: "normal" }, headers: { Origin: "http://localhost:9999" },
  });
  authCodes.push(forged.status());
  assert.equal(forged.status(), 403);
  for (const group of selectedGroups) {
    for (const test of plan[group]) {
      const key = group + "_" + test;
      if (process.env.EVENTGUARD_LAB_CASES && !process.env.EVENTGUARD_LAB_CASES.split(",").includes(key)) continue;
      try {
        await page.getByLabel("Demonstration", { exact: true }).selectOption(group);
        await page.getByLabel("Subtest", { exact: true }).selectOption(test);
        const start = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/api/lab/runs")).catch(error => error);
        await page.getByRole("button", { name: "Run demonstration" }).click();
        const response = await start;
        if (response instanceof Error) throw response;
        assert.equal(response.status(), 202);
        activeRunId = (await response.json()).id;
        await operator(page, group, test);
        if ((group === "automatic" && test === "unavailable") || (group === "receiver" && test === "rate_limit")) {
          await page.locator(".lab-clock").first().waitFor({ timeout: 12_000 });
          await snapshot(page, "04-live-retry");
        }
        const run = await waitRun(page, () => false);
        await page.locator('.lab-progress[data-run-state="' + run.status + '"]').waitFor();
        results[key] = run;
        note(key + " " + run.status + " " + run.id);
        if (test === plan[group][0] || group === "eligibility") await snapshot(page, key);
        if (group === "anomaly" && test === "slow" && run.windows[0]?.alert) {
          await route(page, "alerts");
          const id = run.windows[0].alert.id.slice(0, 4);
          await page.locator(".alert-record").filter({ hasText: id }).first().click();
          await page.getByRole("dialog", { name: "Anomaly evidence" }).waitFor();
          await snapshot(page, "08-live-alert");
          await route(page, "lab");
        }
      } catch (error) {
        results[key] = { status: "INCOMPLETE", error: error.message.split("\n")[0], last: await data(page).catch(() => null) };
        note(key + " FAILED TO VERIFY " + error.message.split("\n")[0]);
        const cancel = page.getByRole("button", { name: "Cancel run" });
        if (await cancel.isVisible()) {
          await page.keyboard.press("Escape");
          await cancel.click().catch(() => {});
          await waitRun(page, () => false, 15_000).catch(() => {});
        }
      }
      keep();
    }
  }
  if (!process.env.EVENTGUARD_LAB_SKIP_LAYOUT) {
    await route(page, "lab");
    await page.getByText("Receiver reachable", { exact: true }).waitFor();
    await page.getByLabel("Demonstration", { exact: true }).selectOption("budget");
    await page.getByLabel("Subtest", { exact: true }).selectOption("exhaust");
    const start = page.waitForResponse(r => r.url().endsWith("/api/lab/runs") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Run demonstration" }).click();
    const admission = await start;
    assert.equal(admission.status(), 202);
    activeRunId = (await admission.json()).id;
    const active = await waitRun(page, run => run.events[0]?.attempts[0]?.http_status === 503, 15000);
    assert.equal(active.cleanup, "Lab fault active");
    await page.getByRole("button", { name: "Cancel run" }).click();
    const cancelled = await waitRun(page, r => r.status === "CANCELLED");
    assert.equal(cancelled.status, "CANCELLED");
    assert.equal(cancelled.cleanup, "Receiver restored to normal");
    results.cancellation = cancelled;
    await page.getByRole("button", { name: "Restore normal mode" }).click();
    await page.getByText("Receiver is in normal mode.", { exact: true }).waitFor();
    for (const [name, device] of [["tablet", "iPad Mini"], ["phone", "iPhone 13"]]) {
      const mobile = await browser.newContext({ ...devices[device], defaultBrowserType: "chromium", reducedMotion: "reduce" });
      const view = await mobile.newPage();
      view.on("pageerror", error => errors.push(error.message));
      await signIn(view);
      for (const [hash, marker] of [["overview", ".summary-card"], ["events", ".event-row"], ["metrics", ".metrics-grid"],
        ["alerts", ".alert-record"], ["lab", ".lab-receiver"]]) {
        await route(view, hash);
        await view.locator(marker).first().waitFor();
        assert.ok(await view.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      }
      await snapshot(view, "00-testing-lab-" + name);
      await mobile.close();
    }
    results.responsive = { status: "PASSED", viewports: ["desktop", "iPad Mini", "iPhone 13"] };
  }
  keep();
  assert.deepEqual(errors, []);
} finally {
  keep();
  await browser.close();
}
