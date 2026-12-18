import assert from "node:assert/strict";
import test from "node:test";
import { enableVisitorAnalytics } from "../src/data/visitor-analytics.js";

function fixture({ recruiter = true, protocol = "https:", site = "eventguard-demo" } = {}) {
  const scripts = [];
  const browser = {
    EVENTGUARD_RECRUITER: recruiter,
    EVENTGUARD_GOATCOUNTER_SITE: site,
    location: { protocol },
  };
  const document = {
    getElementById: id => scripts.find(script => script.id === id),
    createElement: tag => ({ tag, setAttribute(name, value) { this[name] = value; } }),
    head: { append: script => scripts.push(script) },
  };
  return { browser, document, scripts };
}

test("public HTTPS recruiter loads GoatCounter asynchronously only once", () => {
  const { browser, document, scripts } = fixture();
  assert.equal(enableVisitorAnalytics(browser, document), true);
  assert.equal(enableVisitorAnalytics(browser, document), false);
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].tag, "script");
  assert.equal(scripts[0].src, "https://gc.zgo.at/count.js");
  assert.equal(scripts[0]["data-goatcounter"], "https://eventguard-demo.goatcounter.com/count");
  assert.equal(scripts[0].async, true);
});

test("private, HTTP, missing and unsafe configurations do not contact analytics", () => {
  for (const options of [
    { recruiter: false }, { protocol: "http:" }, { site: "" }, { site: null },
    { site: "evil.example" }, { site: "-invalid" }, { site: "invalid-" },
    { site: "x".repeat(64) }, { site: "x';alert(1)" },
  ]) {
    const { browser, document, scripts } = fixture(options);
    assert.equal(enableVisitorAnalytics(browser, document), false);
    assert.equal(scripts.length, 0);
  }
});
