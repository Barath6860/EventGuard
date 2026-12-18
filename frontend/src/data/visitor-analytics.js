export function enableVisitorAnalytics(browser, document) {
  const token = browser.EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN;
  const validToken = typeof token === "string" && /^[a-f0-9]{32}$/i.test(token);

  // Track only the HTTPS recruiter application, never local or operator sessions.
  if (browser.EVENTGUARD_RECRUITER !== true || browser.location.protocol !== "https:" || !validToken) {
    return false;
  }

  const scriptId = "eventguard-visitor-analytics";
  if (document.getElementById(scriptId)) {
    return false;
  }

  const script = document.createElement("script");
  script.id = scriptId;
  script.type = "module";
  script.async = true;
  script.src = "https://static.cloudflareinsights.com/beacon.min.js";
  // Measure a website entry rather than every dashboard tab interaction.
  script.setAttribute("data-cf-beacon", JSON.stringify({ token, spa: false }));
  document.head.append(script);
  return true;
}
