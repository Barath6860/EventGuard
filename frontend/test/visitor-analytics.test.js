import assert from "node:assert/strict";
import test from "node:test";
import { enableVisitorAnalytics } from "../src/data/visitor-analytics.js";

const exampleToken = "a".repeat(32);

function fixture({ recruiter = true, protocol = "https:", token = exampleToken } = {}) {
  const scripts = [];
  const browser = {
    EVENTGUARD_RECRUITER: recruiter,
    EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN: token,
    location: { protocol },
  };
  const document = {
    getElementById: id => scripts.find(script => script.id === id),
    createElement: tag => ({ tag, setAttribute(name, value) { this[name] = value; } }),
    head: { append: script => scripts.push(script) },
  };
  return { browser, document, scripts };
}

test("public HTTPS recruiter loads Cloudflare Web Analytics asynchronously only once", () => {
  const { browser, document, scripts } = fixture();
  assert.equal(enableVisitorAnalytics(browser, document), true);
  assert.equal(enableVisitorAnalytics(browser, document), false);
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].tag, "script");
  assert.equal(scripts[0].type, "module");
  assert.equal(scripts[0].src, "https://static.cloudflareinsights.com/beacon.min.js");
  assert.deepEqual(JSON.parse(scripts[0]["data-cf-beacon"]), { token: exampleToken, spa: false });
  assert.equal(scripts[0].async, true);
});

test("private, HTTP, missing and unsafe configurations do not contact analytics", () => {
  for (const options of [
    { recruiter: false }, { protocol: "http:" }, { token: "" }, { token: null },
    { token: "evil.example" }, { token: "a".repeat(31) }, { token: "a".repeat(33) },
    { token: "x".repeat(32) }, { token: "x';alert(1)" },
  ]) {
    const { browser, document, scripts } = fixture(options);
    assert.equal(enableVisitorAnalytics(browser, document), false);
    assert.equal(scripts.length, 0);
  }
});
