export const MODEL = {
  version: "if-v2-d98e52d236ac428c", threshold: -0.018367479674222253,
  training: 1000, trees: 128, samples: 256, features: 5,
};
export const STATUS = {
  DELIVERED: { label: "Delivered", tone: "green" },
  FAILED: { label: "Failed", tone: "red" },
  RETRY_SCHEDULED: { label: "Retry scheduled", tone: "amber" },
  PENDING: { label: "Pending", tone: "amber" },
  IN_PROGRESS: { label: "In progress", tone: "blue" },
};
export const METRICS = {
  p95_latency_ms: { label: "P95 latency", color: "#55a3ff", unit: "ms" },
  attempt_count: { label: "Attempts", color: "#65ddba", unit: "" },
  error_rate: { label: "Error rate", color: "#fa788e", unit: "%" },
  timeout_rate: { label: "Timeout rate", color: "#f5ba64", unit: "%" },
  retry_rate: { label: "Retry rate", color: "#a999fe", unit: "%" },
};

export function retryReason(event, now = Date.now()) {
  if (event.status === "DELIVERED") return "Already delivered.";
  if (event.status === "PENDING") return "Event is pending delivery.";
  if (event.status === "RETRY_SCHEDULED") return "Retry already scheduled.";
  if (event.status === "IN_PROGRESS") return "Event is currently in progress.";
  if (event.status !== "FAILED") return "Only failed events can be retried.";
  if (event.manual_retry_count >= 2 || event.attempt_count >= 8) return "The manual attempt budget is exhausted.";
  const attempt = event.attempts.at(-1);
  const retryable = attempt?.outcome === "ABANDONED" ? attempt.error_type === "lease_expired" :
    attempt?.outcome === "FAILED" && (attempt.retryable ??
      ([429, 502, 503, 504].includes(attempt.http_status) || ["timeout", "connection_error"].includes(attempt.error_type)));
  if (!attempt?.finished_at || !retryable) return "The last failure is permanent or does not allow retry.";
  if (event.retry_not_before && Date.parse(event.retry_not_before) > now) return "Retry-After is still active.";
  return "";
}

export function recentWindows(windows, minutes, now = Date.now()) {
  const boundary = Math.floor(now / 60_000) * 60_000;
  const byStart = new Map(windows.map(row => [Date.parse(row.window_start), row]));
  return Array.from({ length: minutes }, (_, index) => {
    const start = boundary - (minutes - index) * 60_000;
    return byStart.get(start) ?? { id: start, window_start: new Date(start).toISOString(), missing: true };
  });
}
