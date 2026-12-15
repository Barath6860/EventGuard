import { demonstrations } from "./lab.js";

export const MAX_SESSION_RUNS = 40;
export const MIN_ATTEMPTS = 5;
const TRANSPORT_ERRORS = new Set(["timeout", "connection_error", "transport_error"]);
const STATUS_KEYS = ["DELIVERED", "FAILED", "RETRY_SCHEDULED", "PENDING", "IN_PROGRESS"];

function shiftIso(value, deltaMs) {
  if (!value) return null;
  const parsed = Date.parse(value);
  if (!Number.isFinite(parsed)) return value;
  return new Date(parsed + deltaMs).toISOString();
}

export function deriveFailureReason(event) {
  const attempts = event.attempts || [];
  const last = attempts.at(-1);
  if (event.status !== "FAILED" && last?.outcome !== "FAILED") return null;
  if (!last) return "Delivery failed";
  if (last.error_type === "timeout") return "Transport timeout (receiver did not respond within deadline)";
  if (last.error_type === "connection_error") return "Connection error while reaching receiver";
  if (last.error_type === "lease_expired") return "Attempt lease expired before completion";
  if (last.http_status === 400) return "HTTP 400 Bad Request (permanent policy failure)";
  if (last.http_status === 422) return "HTTP 422 Unprocessable Content (payload validation failed)";
  if (last.http_status === 409) return "HTTP 409 Conflict (receiver rolled back duplicate order)";
  if (last.http_status === 429) return "HTTP 429 Too Many Requests (Retry-After exceeded automatic cap)";
  if (last.http_status === 503) return "HTTP 503 Service Unavailable (attempt budget exhausted)";
  if (last.http_status != null) return "HTTP " + last.http_status + " (" + (last.error_type || "delivery failed") + ")";
  return last.error_type ? last.error_type.replaceAll("_", " ") : "Delivery failed";
}

function pickClosedMinuteSlot(targetEndMs, occupiedStarts) {
  let endMs = Math.floor(targetEndMs / 60_000) * 60_000;
  let startMs = endMs - 60_000;
  for (let i = 0; i < 60 && occupiedStarts.has(startMs); i++) {
    startMs -= 60_000;
    endMs -= 60_000;
  }
  return {
    startMs,
    endMs,
    window_start: new Date(startMs).toISOString(),
    window_end: new Date(endMs).toISOString(),
  };
}

export function summarizeObservedAttempts(attempts) {
  const durations = [];
  let errors = 0;
  let timeouts = 0;
  let retries = 0;
  let abandoned = 0;

  for (const attempt of attempts) {
    if (attempt.outcome === "ABANDONED") {
      abandoned += 1;
      continue;
    }
    if (!["DELIVERED", "FAILED"].includes(attempt.outcome) || attempt.duration_ms == null) {
      continue;
    }
    if (attempt.http_status == null && !TRANSPORT_ERRORS.has(attempt.error_type)) {
      continue;
    }
    durations.push(attempt.duration_ms);
    if (attempt.outcome === "FAILED") errors += 1;
    if (attempt.error_type === "timeout") timeouts += 1;
    if (attempt.attempt_no > 1) retries += 1;
  }

  const count = durations.length;
  if (count === 0) {
    return {
      attempt_count: 0,
      abandoned_count: abandoned,
      error_rate: null,
      timeout_rate: null,
      p95_latency_ms: null,
      retry_rate: null,
      eligible: false,
    };
  }
  const sorted = [...durations].sort((a, b) => a - b);
  const p95 = count >= MIN_ATTEMPTS ? sorted[Math.ceil(0.95 * count) - 1] : null;
  return {
    attempt_count: count,
    abandoned_count: abandoned,
    error_rate: errors / count,
    timeout_rate: timeouts / count,
    p95_latency_ms: p95,
    retry_rate: retries / count,
    eligible: count >= MIN_ATTEMPTS,
  };
}

function scenarioMeta(options) {
  const group = demonstrations.find(item => item.key === options?.group);
  const subtest = group?.cases.find(([key]) => key === options?.case);
  return {
    groupTitle: group?.title || options?.group || "Testing Lab",
    caseTitle: subtest?.[1] || options?.case || "Scenario",
    scenarioTitle: (group?.title || options?.group || "Testing Lab") + " · " + (subtest?.[1] || options?.case || "Scenario"),
  };
}

export function createSessionExecution(
  rawRun,
  executionNumber,
  executedAtMs = Date.now(),
  occupiedWindowStarts = new Set(),
  destination = "http://127.0.0.1:8001/demo/receive",
) {
  const executionId = "demo-run-" + executionNumber;
  const meta = scenarioMeta(rawRun.options);
  const refMs = Date.parse(rawRun.finished_at || rawRun.started_at);
  const deltaMs = Number.isFinite(refMs) ? executedAtMs - refMs : 0;

  const events = (rawRun.events || []).map(rawEvent => {
    const attempts = (rawEvent.attempts || []).map(attempt => ({
      ...attempt,
      started_at: shiftIso(attempt.started_at, deltaMs),
      finished_at: shiftIso(attempt.finished_at, deltaMs),
      scheduled_at: shiftIso(attempt.scheduled_at, deltaMs),
      next_attempt_at: shiftIso(attempt.next_attempt_at, deltaMs),
      retry_not_before: shiftIso(attempt.retry_not_before, deltaMs),
    }));
    const createdAt = shiftIso(rawEvent.created_at, deltaMs) || new Date(executedAtMs).toISOString();
    const lastAttempt = attempts.at(-1);
    const updatedAt = lastAttempt?.finished_at || lastAttempt?.started_at || createdAt;
    const demoId = "demo-" + executionNumber + "-" + rawEvent.id;
    return {
      ...rawEvent,
      id: demoId,
      original_id: rawEvent.id,
      source: "demo:" + rawRun.id,
      event_type: rawEvent.event_type || "payment.succeeded",
      destination_id: "order-confirmation",
      destination,
      created_at: createdAt,
      updated_at: updatedAt,
      next_attempt_at: shiftIso(rawEvent.next_attempt_at, deltaMs),
      retry_not_before: shiftIso(rawEvent.retry_not_before, deltaMs),
      lease_until: shiftIso(rawEvent.lease_until, deltaMs),
      receipt: rawEvent.receipt ? { processed_at: shiftIso(rawEvent.receipt.processed_at, deltaMs) } : null,
      attempts,
      failure_reason: deriveFailureReason(rawEvent),
      wait_reason: null,
      is_demo: true,
      demo_origin: "archived_verification",
      demo_profile: rawRun.profile,
      scenario_id: rawRun.id,
      scenario_title: meta.scenarioTitle,
      execution_id: executionId,
      execution_number: executionNumber,
    };
  });

  const rawWindow = rawRun.windows?.[0] || null;
  let recordedWindow = null;
  let alert = null;

  if (rawWindow) {
    const slot = pickClosedMinuteSlot(executedAtMs, occupiedWindowStarts);
    const origEndMs = Date.parse(rawWindow.window_end);
    const windowDelta = Number.isFinite(origEndMs) ? slot.endMs - origEndMs : deltaMs;
    const score = rawWindow.anomaly_score
      ? {
        ...rawWindow.anomaly_score,
        id: "demo-score-" + executionNumber,
        window_revision: 1,
        scored_at: shiftIso(rawWindow.anomaly_score.scored_at, windowDelta),
      }
      : null;

    recordedWindow = {
      id: "demo-win-" + executionNumber,
      destination,
      window_start: slot.window_start,
      window_end: slot.window_end,
      revision: 1,
      attempt_count: rawWindow.attempt_count,
      abandoned_count: rawWindow.abandoned_count ?? 0,
      error_rate: rawWindow.error_rate ?? null,
      timeout_rate: rawWindow.timeout_rate ?? null,
      p95_latency_ms: rawWindow.p95_latency_ms ?? null,
      retry_rate: rawWindow.retry_rate ?? null,
      eligible: Boolean(rawWindow.eligible),
      anomaly_score: score,
      is_demo: true,
      scenario_id: rawRun.id,
      scenario_title: meta.scenarioTitle,
    };

    if (rawWindow.alert && score?.is_anomaly) {
      const detectedAt = shiftIso(rawWindow.alert.detected_at || score.scored_at, windowDelta);
      alert = {
        id: "demo-alert-" + executionNumber,
        window_id: recordedWindow.id,
        destination,
        window_start: slot.window_start,
        window_end: slot.window_end,
        model_version: score.model_version,
        window_revision: 1,
        score: score.score,
        threshold: score.threshold,
        is_anomaly: true,
        scored_at: score.scored_at,
        active: Boolean(rawWindow.alert.active),
        first_detected_at: detectedAt,
        updated_at: detectedAt,
        evidence: {
          attempt_count: recordedWindow.attempt_count,
          abandoned_count: recordedWindow.abandoned_count,
          error_rate: recordedWindow.error_rate,
          timeout_rate: recordedWindow.timeout_rate,
          p95_latency_ms: recordedWindow.p95_latency_ms,
          retry_rate: recordedWindow.retry_rate,
        },
        is_demo: true,
        demo_profile: rawRun.profile,
        scenario_id: rawRun.id,
        scenario_title: meta.scenarioTitle,
        associated_events: events.map(event => ({
          id: event.id,
          event_key: event.event_key,
          status: event.status,
          attempt_count: event.attempt_count,
          http_statuses: event.attempts.map(item => item.http_status ?? item.error_type ?? "—"),
        })),
      };
    }
  }

  const allAttempts = events.flatMap(event => event.attempts);
  const probes = allAttempts.filter(attempt => attempt.is_circuit_probe);
  const circuitObservation = rawRun.options?.group === "circuit" || probes.length > 0
    ? {
      scenarioId: rawRun.id,
      scenarioTitle: meta.scenarioTitle,
      probeCount: probes.length,
      probeSuccesses: probes.filter(attempt => attempt.outcome === "DELIVERED").length,
      probeFailures: probes.filter(attempt => attempt.outcome === "FAILED").length,
      openedDuringRun: Boolean(rawRun.checks?.some(check => /open/i.test(check.expected)) || probes.length > 0),
      finalState: "CLOSED",
      maxGeneration: Math.max(0, ...allAttempts.map(attempt => attempt.circuit_generation ?? 0)),
      observedAt: new Date(executedAtMs).toISOString(),
    }
    : null;

  return {
    executionId,
    executionNumber,
    executedAt: new Date(executedAtMs).toISOString(),
    executedAtMs,
    scenarioId: rawRun.id,
    scenarioTitle: meta.scenarioTitle,
    profile: rawRun.profile,
    run: rawRun,
    events,
    recordedWindow,
    alert,
    circuitObservation,
  };
}

export function appendDemoExecution(previousExecutions, execution) {
  if (previousExecutions.some(item => item.executionId === execution.executionId)) {
    return previousExecutions;
  }
  const next = [...previousExecutions, execution];
  return next.length > MAX_SESSION_RUNS ? next.slice(next.length - MAX_SESSION_RUNS) : next;
}

export function occupiedWindowStartSet(executions, dbWindows = []) {
  const occupied = new Set();
  for (const row of dbWindows || []) {
    const start = Date.parse(row.window_start);
    if (Number.isFinite(start)) occupied.add(start);
  }
  for (const exec of executions || []) {
    if (exec.recordedWindow) {
      const start = Date.parse(exec.recordedWindow.window_start);
      if (Number.isFinite(start)) occupied.add(start);
    }
  }
  return occupied;
}

export function buildDemoState(executions, dbWindows = [], destination = "http://127.0.0.1:8001/demo/receive") {
  const demoEvents = [];
  const eventsById = new Map();
  const statusCounts = Object.fromEntries(STATUS_KEYS.map(key => [key, 0]));
  const recordedWindows = [];
  const demoAlerts = [];
  const nonWindowExecutions = [];
  let retriedEvents = 0;
  let totalRetries = 0;
  let probeCount = 0;
  let probeSuccesses = 0;
  let probeFailures = 0;
  let lastCircuitObservation = null;

  for (let index = executions.length - 1; index >= 0; index -= 1) {
    const exec = executions[index];
    for (const event of exec.events) {
      demoEvents.push(event);
      eventsById.set(event.id, event);
      if (Object.hasOwn(statusCounts, event.status)) {
        statusCounts[event.status] += 1;
      }
      if (event.attempt_count > 1) {
        retriedEvents += 1;
        totalRetries += event.attempt_count - 1;
      }
    }
    if (exec.recordedWindow) {
      recordedWindows.push(exec.recordedWindow);
    } else if (exec.events.some(event => event.attempts.length > 0)) {
      nonWindowExecutions.push(exec);
    }
    if (exec.alert) {
      demoAlerts.push(exec.alert);
    }
    if (exec.circuitObservation) {
      probeCount += exec.circuitObservation.probeCount;
      probeSuccesses += exec.circuitObservation.probeSuccesses;
      probeFailures += exec.circuitObservation.probeFailures;
      if (!lastCircuitObservation) lastCircuitObservation = exec.circuitObservation;
    }
  }

  let sessionAggWindow = null;
  if (nonWindowExecutions.length > 0) {
    const nonWindowAttempts = nonWindowExecutions.flatMap(exec => exec.events.flatMap(event => event.attempts));
    const metrics = summarizeObservedAttempts(nonWindowAttempts);
    if (metrics.attempt_count > 0 || metrics.abandoned_count > 0) {
      const occupied = occupiedWindowStartSet(executions, dbWindows);
      const latestMs = Math.max(...nonWindowExecutions.map(exec => exec.executedAtMs));
      const slot = pickClosedMinuteSlot(latestMs, occupied);
      sessionAggWindow = {
        id: "demo-session-agg",
        destination,
        window_start: slot.window_start,
        window_end: slot.window_end,
        revision: 1,
        ...metrics,
        anomaly_score: null,
        is_demo: true,
        scenario_title: "Session non-window executions",
      };
    }
  }

  const demoWindows = sessionAggWindow ? [sessionAggWindow, ...recordedWindows] : recordedWindows;
  demoWindows.sort((left, right) => Date.parse(right.window_start) - Date.parse(left.window_start));

  return {
    executions,
    events: demoEvents,
    eventsById,
    statusCounts,
    windows: demoWindows,
    alerts: demoAlerts,
    activeAlertCount: demoAlerts.filter(item => item.active).length,
    retryStats: { retriedEvents, totalRetries },
    circuitSummary: lastCircuitObservation
      ? { ...lastCircuitObservation, totalProbes: probeCount, probeSuccesses, probeFailures }
      : null,
  };
}

export function mergeSummary(dbSummary, demoState) {
  if (!dbSummary) return dbSummary;
  const totals = {};
  for (const status of STATUS_KEYS) {
    totals[status] = (dbSummary.totals?.[status] ?? 0) + (demoState.statusCounts?.[status] ?? 0);
  }
  return {
    totals,
    total_events: (dbSummary.total_events ?? 0) + demoState.events.length,
    active_alerts: (dbSummary.active_alerts ?? 0) + demoState.activeAlertCount,
    demo_retry_stats: demoState.retryStats,
  };
}

export function filterDemoEvents(events, filters = {}) {
  return events.filter(event =>
    (!filters.status || event.status === filters.status) &&
    (!filters.source || event.source === filters.source) &&
    (!filters.event_type || event.event_type === filters.event_type));
}

export function filterDemoAlerts(alerts, filters = {}) {
  const activeFilter = filters.active === "" || filters.active == null ? null : String(filters.active) === "true";
  return alerts.filter(alert =>
    (activeFilter === null || alert.active === activeFilter) &&
    (!filters.model_version || alert.model_version === filters.model_version));
}

export function mergePaginatedItems(filteredDemo, offset, limit, dbPage) {
  const demoSlice = filteredDemo.slice(offset, offset + limit);
  const remaining = limit - demoSlice.length;
  const dbItems = dbPage?.items ?? [];
  const items = remaining > 0 ? [...demoSlice, ...dbItems.slice(0, remaining)] : demoSlice;
  const hasMore = remaining > 0
    ? Boolean(dbPage?.has_more)
    : offset + limit < filteredDemo.length || dbItems.length > 0;
  return { items, limit, offset, has_more: hasMore };
}

export function mergeWindows(dbWindows = [], demoWindows = []) {
  const byStart = new Map();
  for (const row of dbWindows) {
    const key = Date.parse(row.window_start);
    if (Number.isFinite(key)) byStart.set(key, row);
  }
  for (const row of demoWindows) {
    const key = Date.parse(row.window_start);
    if (Number.isFinite(key)) byStart.set(key, row);
  }
  return Array.from(byStart.values()).sort(
    (left, right) => Date.parse(right.window_start) - Date.parse(left.window_start),
  );
}

export function mergeCircuits(dbCircuits = [], demoState) {
  if (!demoState?.circuitSummary) return dbCircuits;
  const summary = demoState.circuitSummary;
  if (!dbCircuits.length) {
    return [{
      destination_id: "order-confirmation",
      state: summary.finalState,
      failure_count: 0,
      failure_threshold: 3,
      cooldown_seconds: 30,
      cooldown_remaining_seconds: 0,
      opened_at: null,
      next_probe_at: null,
      transitioned_at: summary.observedAt,
      probe_until: null,
      generation: summary.maxGeneration,
      deferred_events: 0,
      session_probes: summary.totalProbes,
      session_probe_successes: summary.probeSuccesses,
      session_probe_failures: summary.probeFailures,
      session_scenario: summary.scenarioTitle,
    }];
  }
  return dbCircuits.map((circuit, index) => index > 0 ? circuit : {
    ...circuit,
    transitioned_at: summary.observedAt,
    session_probes: summary.totalProbes,
    session_probe_successes: summary.probeSuccesses,
    session_probe_failures: summary.probeFailures,
    session_scenario: summary.scenarioTitle,
  });
}
