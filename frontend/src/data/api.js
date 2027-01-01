export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, { signal, body, validate } = {}) {
  let response;
  try {
    response = await fetch("/api" + path, {
      signal, credentials: "same-origin", cache: "no-store",
      ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Could not reach EventGuard. Check that the local API is running.");
  }
  if (response.status === 401) {
    globalThis.window?.dispatchEvent(new Event("eventguard:session-expired"));
    throw new ApiError("Your session expired. Sign in again to continue.", 401);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(typeof data?.detail === "string" ? data.detail : "EventGuard could not complete the request (" + response.status + ").", response.status);
  }
  if (!validate?.(data)) throw new ApiError("EventGuard returned an invalid response.", response.status);
  return data;
}

function query(path, options) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(options)) {
    if (value != null && value !== "") params.set(key, String(value));
  }
  return path + "?" + params;
}

const record = value => Boolean(value && typeof value === "object" && typeof value.id === "string");
const event = value => record(value) && typeof value.event_key === "string" && typeof value.status === "string" &&
  Number.isInteger(value.attempt_count) && Number.isInteger(value.manual_retry_count);
const windowRow = value => record(value) && typeof value.window_start === "string" && typeof value.window_end === "string";
const alert = value => windowRow(value) && typeof value.model_version === "string" && Number.isFinite(value.score) &&
  Number.isFinite(value.threshold) && Boolean(value.evidence);
const page = check => value => Array.isArray(value?.items) && value.items.every(check) &&
  Number.isInteger(value.limit) && Number.isInteger(value.offset) && typeof value.has_more === "boolean";

export const receiverDestination = import.meta.env?.VITE_EVENTGUARD_RECEIVER_URL ||
  "http://127.0.0.1:" + (import.meta.env?.VITE_EVENTGUARD_RECEIVER_PORT || "8001") + "/demo/receive";

export function getEvents(limit = 25, offset = 0, filters = {}, signal) {
  const { status, source, event_type } = filters;
  return request(query("/events", { limit, offset, status, source, event_type }), { signal, validate: page(event) });
}

export function getEvent(id, signal) {
  return request("/events/" + encodeURIComponent(id), {
    signal, validate: value => event(value) && Array.isArray(value.attempts),
  });
}

export function getMetrics({ limit = 60, offset = 0, destination = receiverDestination, start_at, end_at, model_version } = {}, signal) {
  return request(query("/metrics", { limit, offset, destination, start_at, end_at, model_version }),
    { signal, validate: page(windowRow) });
}

export function getAlerts({ limit = 20, offset = 0, destination, active, model_version } = {}, signal) {
  return request(query("/alerts", { limit, offset, destination, active, model_version }), { signal, validate: page(alert) });
}

const circuits = value => Array.isArray(value) && value.every(row =>
  typeof row?.destination_id === "string" &&
  ["CLOSED", "OPEN", "HALF_OPEN"].includes(row.state) && Number.isInteger(row.failure_count));

const summary = value => Number.isInteger(value?.total_events) && Number.isInteger(value?.active_alerts) &&
  ["DELIVERED", "FAILED", "RETRY_SCHEDULED", "PENDING", "IN_PROGRESS"].every(status => Number.isInteger(value.totals?.[status]));

export function getOverview(signal) {
  return request(query("/dashboard/overview", { destination: receiverDestination }), {
    signal, validate: value => summary(value?.summary) && circuits(value.circuits) &&
      Array.isArray(value.events) && value.events.every(event) &&
      Array.isArray(value.alerts) && value.alerts.every(alert) &&
      Array.isArray(value.windows) && value.windows.every(windowRow),
  });
}

export function getCircuits(signal) {
  return request("/dashboard/circuits", { signal, validate: circuits });
}

export function getSummary(signal) {
  return request("/dashboard/summary", { signal, validate: summary });
}

export function retryEvent(id, expectedAttemptCount, signal) {
  return request("/events/" + encodeURIComponent(id) + "/retry", {
    signal, body: { expected_attempt_count: expectedAttemptCount },
    validate: value => value?.event_id === id && value.status === "RETRY_SCHEDULED" && typeof value.next_attempt_at === "string",
  });
}

const labView = value => record(value) && Array.isArray(value.events) && typeof value.status === "string";

export function getLab(signal) {
  return request("/lab", { signal, validate: value => typeof value?.enabled === "boolean" });
}

export function getLabRun(id, signal) {
  return request("/lab/runs/" + encodeURIComponent(id), { signal, validate: labView });
}

export function labCommand(command, body) {
  return request("/lab/" + command, { body, validate: value => labView(value) || typeof value?.message === "string" });
}
