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
  if (response.status === 429) throw new Error("The live calculator is busy. Try again shortly or replay the recording.");
  if (!response.ok) throw new Error("Live calculations are unavailable. The recorded run is still available.");
  const data = await response.json();
  if (data?.kind !== "live-calculation" || data.case !== caseId || !data.values) {
    throw new Error("The live calculator did not return a result. The recorded run is still available.");
  }
  return data.values;
}

export function stepsFor(run) {
  const attempts = run.events.flatMap(event => event.attempts.map(attempt => ({
    eventId: event.id, eventName: event.event_key, number: attempt.attempt_no,
    time: attempt.finished_at || attempt.started_at,
  }))).sort((a, b) => Date.parse(a.time) - Date.parse(b.time));
  return [{ title: "Inspect intake responses" },
    ...attempts.map(attempt => ({ ...attempt, title: attempt.eventName + " · Attempt " + attempt.number })),
    { title: "Inspect final evidence" }];
}

export function replayFrame(run, steps, stepIndex) {
  const complete = stepIndex === steps.length - 1;
  const seen = steps.slice(1, stepIndex + 1);
  const events = complete ? run.events : run.events.flatMap(event => {
    const attempts = event.attempts.filter(item =>
      seen.some(step => step.eventId === event.id && step.number === item.attempt_no));
    if (!attempts.length) return [];
    return [{
      ...event, attempts, attempt_count: attempts.length, status: "Recorded attempts",
      manual_retry_count: undefined, confirmed_orders: undefined, receipt: null,
      lease_until: null, next_attempt_at: null, retry_not_before: null,
    }];
  });
  return {
    ...run, events, status: complete ? run.status : "REPLAYING",
    stage: complete ? "End of the recorded run." : steps[stepIndex].title,
    cleanup: run.profile + " · Observed results from the project verification archive.",
    summary: complete ? run.summary : {}, windows: complete ? run.windows : [],
    checks: complete ? run.checks : [], probe: complete ? run.probe : [],
    finished_at: complete ? run.finished_at : null,
  };
}

export function virtualWait(holdSeconds, elapsedSeconds) {
  return { remaining: Math.max(0, holdSeconds - elapsedSeconds), eligible: elapsedSeconds >= holdSeconds };
}
