# EventGuard interview demonstrations

Start with the [native setup and Testing Lab architecture](../testing-lab.md), then sign in at [EventGuard](http://127.0.0.1:5173/). These walkthroughs use the real local pipeline and generate synthetic events with a unique run source. Previously verified event IDs are historical references. Each new run gets new IDs.

## Project introduction

“My project is **EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**. I built it to handle the gaps between accepting a webhook and completing the receiver’s work. It verifies signed requests, durably queues events, and recovers eligible delivery failures. The receiver keeps order confirmation duplicate-safe. I used observed delivery attempts to detect abnormal behaviour and show the evidence in the dashboard.”

**Resume description.** Built EventGuard, a local webhook orchestration framework with HMAC-authenticated intake, PostgreSQL-backed worker coordination, bounded retries, a durable circuit breaker, transactional idempotency, and Isolation Forest monitoring.

## Short placement demonstration

1. Describe the problem. Payment notifications can fail, arrive late, or be delivered again after a lost reply. EventGuard stores accepted payments before trying delivery.
2. Show **Overview** and then **Testing Lab → Receiver modes → Normal payment → Run demonstration**. Show intake 202 and the worker’s HTTP 200, then open the event timeline.
3. Run **Automatic retries → Temporary 503**. Show the persisted retry time and successful recovery. Briefly explain the six-attempt budget, exponential backoff, and jitter.
4. Run **Idempotency → Duplicate delivery**. Show the actual timeout and later 200, then the one confirmed order and receipt. This is duplicate-safe business processing even though delivery was attempted more than once.
5. Run **Anomaly detection → Slow successes**. While the minute closes, explain why a slow HTTP 200 does not cause a retry. Show the stored score in **Metrics** and the corresponding **Anomaly Alerts** drawer if an alert is created. Explain that the score describes one destination window and does not identify the root cause.

## Detailed walkthrough

| Group | Demonstration |
| --- | --- |
| 1 | [All receiver modes](01_All_receiver_modes.md) |
| 2 | [Idempotency](02_Idempotency.md) |
| 3 | [Different content conflict](03_Different_content_conflict.md) |
| 4 | [Automatic retry](04_Automatic_retry.md) |
| 5 | [Attempt budget](05_Attempt_budget.md) |
| 6 | [Retry-After](06_Retry_After.md) |
| 7 | [Transaction rollback](07_Transaction_rollback.md) |
| 8 | [Anomaly detection](08_Anomaly_detection.md) |
| 9 | [Worker crash recovery](09_Worker_crash_recovery.md) |
| 10 | [Concurrent retry requests](10_Concurrent_retry_requests.md) |
| 11 | [Healthy traffic during retry waiting](11_Healthy_traffic_during_retries.md) |
| 12 | [ML window eligibility](12_ML_window_eligibility.md) |
| 13 | [Webhook Security — HMAC verification](13_webhook_security.md) |

Begin with the architecture, then cover receiver modes, automatic recovery, budget, Retry-After, idempotency, content conflict and rollback. Move to concurrency and healthy traffic, then the controlled worker-recovery exercise. Finish with the four metric eligibility cases, the actual Metrics and Alerts pages, and the [Milestone 16 measurements](../milestone-16.md). Discuss single-worker throughput, localhost trust, model errors, and the completed Docker runtime audit.

Select a subtest and use **Run demonstration**. Keep the tab open during operator steps. **Open event details** shows the standard drawer. **Cancel run** stops the orchestration and releases its owned fault. Accepted events remain durable. **Restore normal mode** cannot clear somebody else’s fault. [Manual Swagger and pgAdmin reference](../manual-testing-guide.md).

## Actual evidence

- [Chrome results and stored evidence](media/chrome-results.json)
- [Desktop Testing Lab](media/00-testing-lab-desktop.png)
- [Lab architecture, exact commands, and backend endpoints](../testing-lab.md)

## Demonstration 14

[Durable Circuit Breaker](14_circuit_breaker.md) covers restart-safe cooldowns, a single real recovery probe, event budgets and destination isolation.
