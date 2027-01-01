# EventGuard — Production readiness checks

**Decision: keep the current build in local testing.** Two large delivery tests completed. The dashboard was unable to handle a sudden burst of backup reads, and the full Python suite has a known model check failure. This validation used the application code at 2154bd5. No application settings or features were changed.

## Repeated combined load

| Local measurement | First tuned test | Repeat |
|---|---:|---:|
| Time to open 15,000 streams | 127.598 s | 121.539 s |
| Initial updates taking over 4 seconds | 100 | 257 |
| Delivery time from first submission | 901.562 s | 908.146 s |
| Last viewer saw completion | 910.356 s | 925.146 s |
| Connections with gaps over 20 seconds | 488 | 258 |
| Longest gap between messages | 26.610 s | 25.201 s |
| Deliveries, matching orders and receipts per test | 15,000 each | 15,000 each |

The repeat used a fresh local PostgreSQL instance, four workers and up to eight signed HTTP requests in flight. All 15,000 simulated connections shared one account and the same overview. The generator waited up to 30 seconds per message. These clients never switched to polling. Each stream received the final count. A separate read-only audit after shutdown checked every expected key from 0 through 14,999 against the delivery, matching order ID and receipt. All matched. No duplicate orders were observed. The repeat reached 16.52 deliveries per second. The slowest viewer saw completion 17 seconds after the database check. Delivery and submission overlap.

## One real browser and a forced worker exit

A separate local test used headless Chromium 158 with the built React dashboard. A test wrapper delayed the first stream and then interrupted messages on the next stream. The browser switched to polling and returned to live updates twice. It made two summary requests and three stream requests with one document load and no page errors.

The first duplicate burst stopped on HTTP 503. A follow-up sender respected the server's two-second Retry-After header and kept the same payment keys. In the completed browser test it retried three busy responses. The API accepted 200 valid submissions representing 100 unique payments. A conflicting payment with the same key received 409. An unsigned request received 401.

One test worker exited immediately after the real receiver confirmed the first order and before the worker saved that result. The test then started four normal workers. The original 30-second lease expired naturally. One abandoned attempt and 101 total attempts resulted in 100 delivered events, 100 orders and 100 receipts. Chromium displayed 100 delivered without a manual reload. This demonstrates recovery in this scenario. It does not test automatic process supervision or mass browser reconnection.

## Fallback pressure

Each simulated overview reads five endpoints for summary, events, alerts, metrics and circuits. A single missing response can prevent the overview from refreshing. We used 258 simulated clients because 258 streams experienced long gaps in the repeat. Their actual gaps may have occurred at different times. The synchronized test represents a worst case. Each trial ran separately from the 15,000-stream test and included 100 new signed payments.

| Scenario | Complete overview reads | HTTP 503 responses out of 1,290 | Webhooks delivered |
|---|---:|---:|---:|
| All clients start together | 21/258 (8.1%) | 1,037 | 100/100 |
| Starts spread over 30 seconds | 228/258 (88.4%) | 114 | 100/100 |

The 95th percentile webhook acknowledgement time was 3,404 ms during the simultaneous test and 990 ms in the spread test. Five seconds after each trial a single overview succeeded. These were separate synthetic HTTP tests with one login. They measured status codes for one refresh per client. They did not run React's full retry loop. The high-volume read limit helps explain why a surge can get busy responses while delivery continues. Spreading requests helped in this comparison, but 30 overviews still failed. Host load can affect the numbers.

**Suggested next test.** Compare a single shared overview response with the five separate requests, keeping access checks and overload limits in place. Then repeat with realistic reconnect timing. This change has not been implemented.

## Regression checks

The full Python suite had 260 passes and one failure. The selected Isolation Forest loaded twice and reproduced its scores. The comparison against the older model failed at tests/test_model_optimization.py line 70. It expected if-3eed57f24e1005ca and received if-9ba91a8f84e3b47a, the same mismatch documented in Milestone 20. The expected value is unchanged. All 27 frontend tests and the Vite build passed. The rebuilt files matched the browser test build.

Docker was unavailable. No Northflank resources were used. These tests do not cover production networking, separate machines, 15,000 different accounts, or sustained operation over many hours.

## Reproduce

Use the [Milestone 23 setup](milestone-23.md) and a fresh disposable native eventguard_test for each database scenario, including pytest. No other workers should be running. The extra scripts use ports 8791 and 8001. The optional browser test uses an existing Playwright Python installation and a Chromium executable set through CHROMIUM_PATH. It was tested on Linux. Neither is an application dependency.

```powershell
npm --prefix frontend test
npm --prefix frontend run build
python -m pytest -q
# Choose a fresh database for each of the following four commands.
python -m scripts.benchmark_m23 --viewers 15000 --count 15000
python -m scripts.check_burst
python -m scripts.check_burst --spread
# Adjust the executable path for your test machine.
$env:CHROMIUM_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"
python -m scripts.check_recovery
```

The burst script reports incomplete overviews separately from delivery checks. A successful exit alone does not mean all reads succeeded. See [recorded results](milestone-23-validation-results.json).

## Interview practice

1. How can 101 attempts safely produce exactly 100 orders?
2. Why can a dashboard fail to refresh while payments keep arriving?
3. What is the difference between 15,000 connections and 15,000 simultaneous payment requests?

Practice calculating how many HTTP reads 100 dashboards make if they all fall back once. Compare that count with the local limit of 32 active dashboard reads.
