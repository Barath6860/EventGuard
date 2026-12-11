export const SNAPSHOT = "2026-12-11T10:00:00Z";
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
const route = "http://127.0.0.1:8001/demo/receive";
const time = seconds => new Date(Date.parse(SNAPSHOT) + seconds * 1000).toISOString();
const uuid = (kind, number) => kind + "0000000-0000-4000-8000-" + String(number).padStart(12, "0");

function makeEvent(index) {
  const distribution = (index * 97) % 1284;
  let status = distribution < 1148 ? "DELIVERED" : distribution < 1196 ? "FAILED" :
    distribution < 1248 ? "RETRY_SCHEDULED" : distribution < 1276 ? "PENDING" : "IN_PROGRESS";
  const top = ["DELIVERED", "FAILED", "RETRY_SCHEDULED", "DELIVERED", "DELIVERED", "PENDING", "IN_PROGRESS", "FAILED"];
  if (index < top.length) status = top[index];
  const sources = ["payment-service", "order-service", "billing-service", "inventory-service"];
  const types = ["payment.succeeded", "order.confirmed", "invoice.created", "inventory.reserved"];
  const group = index % 4;
  const created = -8 - index * 17;
  const terminal = status === "FAILED";
  const retryable = terminal && index % 3 === 1;
  const onHold = retryable && index !== 1 && index % 5 === 0;
  const exhausted = retryable && !onHold && index !== 1 && index % 7 === 0;
  const count = retryable ? (onHold ? 1 : exhausted ? 8 : 6) :
    status === "PENDING" ? 0 : status === "DELIVERED" && index % 13 === 5 ? 3 : 1;
  const attempts = Array.from({ length: count }, (_, i) => {
    const last = i === count - 1;
    const running = last && status === "IN_PROGRESS";
    const delivered = last && status === "DELIVERED";
    const code = running ? null : delivered ? 200 : terminal && !retryable ? 400 : onHold ? 429 : 503;
    const started = created + 1 + i * 3;
    return {
      attempt_no: i + 1, started_at: time(started), finished_at: running ? null : time(started + 1),
      duration_ms: running ? null : 22 + (index * 13 + i * 5) % 170, http_status: code,
      outcome: running ? "STARTED" : delivered ? "DELIVERED" : "FAILED",
      error_type: code >= 400 ? "http_error" : null,
      scheduled_at: i ? time(started - 1) : null,
      next_attempt_at: !last || status === "RETRY_SCHEDULED" ? time(last ? 22 + index % 60 : started + 3) : null,
      retry_not_before: onHold ? time(650) : null, is_manual: i >= 6,
      retryable: code === 503 || code === 429,
    };
  });
  return {
    id: uuid("e", index + 1), source: sources[group], event_key: "evt_" + (70214 - index).toString(16).toUpperCase(),
    event_type: types[group], status, attempt_count: count, manual_retry_count: exhausted ? 2 : 0,
    created_at: time(created), updated_at: attempts.at(-1)?.started_at ?? time(created),
    next_attempt_at: status === "RETRY_SCHEDULED" ? time(22 + index % 60) : null,
    retry_not_before: onHold ? time(650) : null, attempts,
    // The upcoming live API omits this. Only synthetic fixtures have a payload preview.
    mock_payload: { order_id: "DEMO-" + (4216 + index), amount: 2499 + index * 100, currency: "INR" },
  };
}

function makeWindow(index) {
  const sparse = index === 13;
  const empty = index === 14;
  const points = [6, 21, 34, 49, 55];
  const anomaly = points.includes(index);
  const amplitude = anomaly ? (index === 49 ? 440 : 275) : 0;
  const minutes = index - 60;
  const count = sparse ? 3 : empty ? 0 : 19 + (index * 7) % 12;
  const end = time((minutes + 1) * 60);
  const id = uuid("b", index + 1);
  const score = sparse || empty ? null : {
    id: uuid("a", index + 1), model_version: MODEL.version, window_revision: 1,
    score: anomaly ? -0.08 - index * .00331 : .018 + index % 7 * .005,
    threshold: MODEL.threshold, is_anomaly: anomaly, scored_at: time((minutes + 1) * 60 + 4),
  };
  return {
    id, destination: route, window_start: time(minutes * 60), window_end: end, revision: 1,
    eligible: !sparse && !empty, anomaly_score: score, attempt_count: count, abandoned_count: 0,
    p95_latency_ms: sparse || empty ? null : Math.round(114 + 32 * Math.sin(index * .59) + (index * 19 % 52) + amplitude),
    error_rate: empty ? null : (anomaly ? 7 : index % 5 === 0 ? 1 : 0) / count,
    timeout_rate: empty ? null : (anomaly ? 2 : 0) / count,
    retry_rate: empty ? null : (anomaly ? 5 : index % 6 === 0 ? 1 : 0) / count,
  };
}

const windows = Array.from({ length: 60 }, (_, index) => makeWindow(index));
const alerts = windows.filter(window => window.anomaly_score?.is_anomaly).map((window, index) => ({
  ...window.anomaly_score, window_id: window.id, destination: window.destination,
  window_start: window.window_start, window_end: window.window_end, active: index > 1,
  first_detected_at: window.anomaly_score.scored_at, updated_at: window.anomaly_score.scored_at,
  evidence: Object.fromEntries([...Object.keys(METRICS), "abandoned_count"].map(key => [key, window[key]])),
})).reverse();
const historic = alerts.at(-1);
alerts.push({ ...historic, id: uuid("c", 1), model_version: "if-3eed57f24e1005ca", threshold: -0.03911712719232241 });

export const FIXTURES = { events: Array.from({ length: 1284 }, (_, index) => makeEvent(index)), windows, alerts };

export function filterEvents(events, filters) {
  const query = (filters.search || "").trim().toLowerCase();
  return events.filter(event =>
    (!filters.status || event.status === filters.status) &&
    (!filters.source || event.source === filters.source) &&
    (!filters.event_type || event.event_type === filters.event_type) &&
    (!query || [event.id, event.event_key, event.source, event.event_type].some(value => value.toLowerCase().includes(query)))
  );
}

export function pageItems(items, offset, limit) {
  return { items: items.slice(offset, offset + limit), limit, offset, has_more: offset + limit < items.length };
}

export function retryReason(event, now = Date.parse(SNAPSHOT)) {
  if (event.status === "DELIVERED") return "Already delivered.";
  if (event.status === "PENDING") return "Event is pending delivery.";
  if (event.status === "RETRY_SCHEDULED") return "Retry already scheduled.";
  if (event.status === "IN_PROGRESS") return "Event is currently in progress.";
  if (event.status !== "FAILED") return "Only failed events can be retried.";
  if (event.manual_retry_count >= 2 || event.attempt_count >= 8) return "The two manual attempts are exhausted.";
  if (!event.attempts.at(-1)?.retryable) return "The last failure is permanent.";
  if (event.retry_not_before && Date.parse(event.retry_not_before) > now) return "Retry-After is still active.";
  return "";
}

export function reserveMockRetry(events, id, expected) {
  const selected = events.find(event => event.id === id);
  if (!selected || selected.attempt_count !== expected) throw new Error("Event changed. Refresh before retrying.");
  const unavailable = retryReason(selected);
  if (unavailable) throw new Error(unavailable);
  return events.map(event => event.id === id ? {
    ...event, status: "RETRY_SCHEDULED", next_attempt_at: SNAPSHOT, updated_at: SNAPSHOT,
    manual_retry_count: event.manual_retry_count + 1,
  } : event);
}

export function createMockApi(fixtures = FIXTURES, delay = 180) {
  let data = { ...fixtures };
  const wait = () => new Promise(resolve => setTimeout(resolve, delay));
  return {
    async read() { await wait(); return data; },
    async retry(id, { expected_attempt_count }) {
      await wait();
      data = { ...data, events: reserveMockRetry(data.events, id, expected_attempt_count) };
      return data;
    },
  };
}
