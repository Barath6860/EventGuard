const liveExamples = {
  receiver: { unavailable: "temporary-503", timeout: "transport-timeout", bad_request: "permanent-400",
    rate_limit: "retry-within-cap" },
  automatic: { unavailable: "temporary-503", timeout: "transport-timeout", rate_limit: "retry-within-cap" },
  budget: { exhaust: "temporary-503", manual_recovery: "temporary-503" },
  retry_after: { within_cap: "retry-within-cap", above_cap: "retry-above-cap" },
  eligibility: { empty: "window-empty", sparse: "window-sparse", normal: "window-eligible", abnormal: "window-eligible" },
  webhook_security: { valid: "signature-valid", tampered: "signature-tampered" },
};

export function calculationFor(group, choice) {
  return liveExamples[group]?.[choice];
}

export async function readCalculation(caseId, signal) {
  const response = await fetch("/api/lab-calculation/" + encodeURIComponent(caseId), {
    credentials: "omit", cache: "no-store", signal,
  });
  if (response.status === 429) throw new Error("The live calculator is busy. Try again shortly or run the scenario demonstration.");
  if (!response.ok) throw new Error("Live calculations are unavailable. The archived scenario demonstration is still available.");
  const data = await response.json();
  if (data?.kind !== "live-calculation" || data.case !== caseId || !data.values) {
    throw new Error("The live calculator did not return a result. The archived scenario demonstration is still available.");
  }
  return data.values;
}

export function formatRecordedRun(run) {
  return {
    ...run,
    stage: "Final scenario result and technical evidence from archived EventGuard verification.",
    cleanup: run.profile + " · Archived synthetic verification evidence · Synced to this browser session only (no database write).",
  };
}

export function virtualWait(holdSeconds, elapsedSeconds) {
  return { remaining: Math.max(0, holdSeconds - elapsedSeconds), eligible: elapsedSeconds >= holdSeconds };
}
