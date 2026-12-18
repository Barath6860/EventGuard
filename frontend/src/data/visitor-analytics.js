export function enableVisitorAnalytics(browser, document) {
  const site = browser.EVENTGUARD_GOATCOUNTER_SITE;
  const validSite = typeof site === "string" && /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(site);

  // Track only the HTTPS recruiter application, never local or operator sessions.
  if (browser.EVENTGUARD_RECRUITER !== true || browser.location.protocol !== "https:" || !validSite) {
    return false;
  }

  const scriptId = "eventguard-visitor-analytics";
  if (document.getElementById(scriptId)) {
    return false;
  }

  const script = document.createElement("script");
  script.id = scriptId;
  script.async = true;
  script.src = "https://gc.zgo.at/count.js";
  script.setAttribute("data-goatcounter", `https://${site}.goatcounter.com/count`);
  document.head.append(script);
  return true;
}
