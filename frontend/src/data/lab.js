export const demonstrations = [
  { key: "receiver", title: "Receiver modes", concept: "Observe delivery outcomes from the real simulator. The worker classifies observed HTTP statuses and transport errors.",
    cases: [["normal", "Normal payment", "HTTP 200 on the first attempt with one order and one receipt."],
      ["unavailable", "Unavailable (503)", "HTTP 503, a stored retry and eventual delivery."],
      ["slow", "Slow success", "HTTP 200 after about two seconds. No retry."],
      ["timeout", "Transport timeout", "No HTTP status on the initial timeout. Automatic recovery."],
      ["rate_limit", "Rate limiting (429)", "HTTP 429 and a retry at or after Retry-After."],
      ["bad_request", "Bad request (400)", "HTTP 400, terminal failure and no manual retry."],
      ["post_commit", "Post-commit timeout", "A real receipt exists before timeout. The retry returns HTTP 200."],
      ["invalid", "Invalid payment (422)", "Intake 202, receiver 422 for missing payload.status. No order or receipt."]] },
  { key: "idempotency", title: "Idempotency", concept: "Intake deduplicates accepted envelopes. The receiver independently protects the business operation with a stable key and a transaction.",
    cases: [["duplicate_intake", "Duplicate intake", "Send the same JSON twice and get the same accepted event ID."],
      ["duplicate_receiver", "Duplicate delivery", "Retry after a post-commit timeout and verify exactly one order and receipt."]] },
  { key: "conflict", title: "Changed-content conflict", concept: "Canonical payload hashing detects changed content under the same source and key.",
    cases: [["changed_content", "Different amount", "First intake 202, second 409. The originally stored amount remains 1500."]] },
  { key: "automatic", title: "Automatic retries", concept: "Backoff and jitter are persisted. At zero, a countdown means the event is due for pickup.",
    cases: [["unavailable", "Temporary 503", "The runner clears the fault after a real 503."],
      ["timeout", "Temporary timeout", "The runner clears the fault after the worker records a transport timeout."],
      ["rate_limit", "Temporary 429", "The worker recovers at or after the actual stored hold."]] },
  { key: "budget", title: "Attempt budget", concept: "The initial send consumes one of six automatic attempts. Each manual reservation can consume one of two additional slots.",
    cases: [["exhaust", "Exhaust all eight attempts", "Keep the fault active. Use Retry event twice, then verify the ninth reservation returns 409."],
      ["manual_recovery", "Manual recovery", "After six HTTP 503 attempts the runner restores normal mode. Schedule one manual retry."]] },
  { key: "retry_after", title: "Retry-After", concept: "A receiver can require a minimum wait. A wait greater than 30 seconds stops automatic scheduling while preserving the manual hold.",
    cases: [["within_cap", "Within the cap", "HTTP 429 and automatic delivery at or after the stored time."],
      ["above_cap", "Above the cap", "Run the early-retry check before the hold expires. Use Retry event after the hold ends."]] },
  { key: "rollback", title: "Transaction rollback", concept: "A duplicate order ID causes the receiver transaction to roll back the new receipt. Intake and failed delivery remain committed.",
    cases: [["same_order", "Repeat the order ID", "Different events share one order ID. The second receiver response is 409."]] },
  { key: "anomaly", title: "Anomaly detection", concept: "Isolation Forest scores destination windows. The stored classification can differ from the scenario expectation.",
    cases: [["slow", "Slow successes", "At least five observed attempts and high latency despite HTTP 200."],
      ["errors", "Elevated errors", "The worker records a batch of permanent HTTP 400 failures."],
      ["timeouts", "Elevated timeouts", "Report the actual transport timeouts and retries in the destination window."],
      ["combined", "Combined faults", "Slow successes, HTTP failures and transport timeouts share one window."]] },
  { key: "durability", title: "Worker crash recovery", concept: "A committed attempt and lease survive process interruption. The worker can abandon the expired attempt and replay safely.",
    cases: [["external_restart", "External worker restart", "Requires a dedicated demo worker and controlled external interruption. The website observes the real lease and recovery."]] },
  { key: "concurrent", title: "Concurrent retry reservations", concept: "PostgreSQL row locking and an expected attempt count protect the retry reservation.",
    cases: [["retry_race", "Competing reservations", "After six attempts, send two authenticated requests together. Expect one 202, one 409 and a stale-request 409."]] },
  { key: "healthy", title: "Healthy traffic during retry wait", concept: "The worker polls for due events. A stored future retry does not block healthy payments.",
    cases: [["scheduled_wait", "Healthy payments during a hold", "Three healthy events finish before the held payment's next retry becomes due."]] },
  { key: "eligibility", title: "ML window eligibility", concept: "Five observed attempts are required. A NULL value stays missing and an unscored window has no classification.",
    cases: [["empty", "Empty window", "Zero observations, all rates and P95 unavailable. Run a normal payment first on a fresh database."],
      ["sparse", "Sparse window", "Three observations, calculated rates, NULL P95 and no score."],
      ["normal", "Normal eligible window", "At least five healthy observations. Inspect the actual score and classification."],
      ["abnormal", "Abnormal eligible window", "At least five slow successful observations. Inspect actual alert evidence."]] },
  { key: "webhook_security", title: "Webhook Security — HMAC Verification",
    concept: "The backend signs synthetic requests. Intake checks the timestamp and exact bytes before storing an event.",
    cases: [["valid", "Valid signature", "Expect intake HTTP 202 and one successful delivery."],
      ["missing", "Missing signature", "Expect HTTP 401 and zero stored events."],
      ["invalid_signature", "Invalid signature", "A signature made with a different key returns HTTP 401."],
      ["tampered", "Tampered payment amount", "Changing the signed body returns HTTP 401."],
      ["expired", "Expired timestamp", "A valid signature on an old request returns HTTP 401."],
      ["future", "Future timestamp", "A valid signature beyond the clock tolerance returns HTTP 401."],
      ["duplicate", "Signed duplicate", "Identical and freshly signed replays reuse one event, order and receipt."],
      ["invalid_payload", "Signed invalid envelope", "Authentication succeeds. Payload validation returns HTTP 422."],
      ["conflict", "Signed conflicting content", "The changed amount returns HTTP 409. The original payment stays intact."]] },
  { key: "circuit", title: "Circuit Breaker", concept: "The worker pauses a destination after repeated failures and uses one real queued event to check recovery.",
    cases: [
      ["closed", "Normal closed operation", "A signed payment succeeds while the circuit stays closed."],
      ["opens", "Open after three failures", "Watch qualifying HTTP 503 results open the circuit."],
      ["deferred", "Durable pending payments", "Accept a new payment while the open circuit prevents an attempt."],
      ["recovers", "Successful recovery probe", "One eligible payment closes the circuit and the queue resumes."],
      ["reopens", "Failed recovery probe", "A failed probe reopens the circuit and starts a new cooldown."],
      ["neutral", "Non-qualifying failures", "HTTP 400 and 422 leave a closed circuit healthy. Two neutral probes are followed by a successful probe."],
      ["retry_after", "Retry-After integration", "The event still waits for its own Retry-After restriction."],
      ["concurrent", "Concurrent workers", "Start two isolated workers before observing the single recovery probe."],
      ["crash", "Worker crash and recovery", "Use the documented external worker restart and crash procedure in an isolated stack."],
      ["default_budget", "Default breaker retry budget", "Use the event drawer for two manual reservations after six automatic attempts."],
    ] },
];

export const runStates = {
  RUNNING: "Running", WAITING_WORKER: "Waiting for worker", WAITING_OPERATOR: "Waiting for operator",
  WAITING_WINDOW: "Waiting for metric window", PASSED: "Passed", FAILED: "Failed",
  INCOMPLETE: "Incomplete", CANCELLED: "Cancelled", INTERRUPTED: "Interrupted",
};

export const terminalStates = new Set(["PASSED", "FAILED", "INCOMPLETE", "CANCELLED", "INTERRUPTED"]);

export function retrySchedule(attempt) {
  if (!attempt.next_attempt_at || !attempt.finished_at) return null;
  const nominal = attempt.is_manual || attempt.attempt_no > 5 ? null : 2 ** (attempt.attempt_no - 1);
  const planned = (Date.parse(attempt.next_attempt_at) - Date.parse(attempt.finished_at)) / 1000;
  const holdControls = attempt.retry_not_before &&
    Date.parse(attempt.retry_not_before) >= Date.parse(attempt.next_attempt_at);
  return { nominal, planned, jitter: nominal != null && !holdControls && planned >= nominal ? planned - nominal : null };
}
