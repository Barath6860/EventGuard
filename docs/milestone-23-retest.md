# EventGuard — Milestone 23 performance retest

These are local tests with synthetic payments, PostgreSQL, four fixed workers and one operator. No public deployment was used. Each database run used a fresh database. The new tests ran in sequence to avoid other load tests competing for CPU. The [previous runs](milestone-23-scale.md) sometimes overlapped, so differences in timing cannot be attributed to code alone.

## What changed

- In backend/app/live.py, database_view reads the latest hour once for the operator. encode_batch groups the rows by actual destination, keeps up to 60 per group and prepares an empty result for unknown filters. An unfiltered view gets the latest 60 overall. The other four sections were already common. No viewer-supplied filter names are saved in the cache.
- snapshot shares these prepared results for one second per operator. subscribe picks the correct result for each listener. A slow viewer keeps only the newest message. The feed sends groups of 48 and checks for a heartbeat after five seconds of silence. Busy servers may take longer. Other views still have their original separate keys.
- backend/app/main.py holds the temporary per-process state. backend/app/auth.py verifies every token and expiry even when several requests share one pending settings file read. Completed settings reads are discarded. tests/test_live.py covers separate filters, operator cache separation, expiry and valid and invalid cookies arriving together.
- backend/app/limits.py allows up to 768 concurrent overview reads separately from the 32 other reads. The 16 intake and 16,000 stream limits remain. More waiting connections can use more memory. The overview can lag by a cache interval plus processing time. Above 3,840 metric rows in the hour the overview fails explicitly instead of silently leaving out results. This is a new capacity limit. The other endpoints still work independently.
- backend/worker/queue.py uses PostgreSQL's statement start time for a healthy destination's due check after obtaining the circuit lock. This saves one database request per healthy claim check. Separate clock checks for probes, lease creation and completion remain. Durability, retry rules and receiver deduplication stay in place.
- scripts/dashboard_load.mjs now opens up to 100 live connections at a time until all 15,000 are open together. Previously the driver's 512 socket limit could block it after 512 successful open streams. The burst and polling tests still use up to 512 sockets, including queue time in the reported delays. ROADMAP.md and docs/final-report-performance.md summarize this retest.

## Dashboard results

The different filters are synthetic destinations without metric history. The app supports one local login. These tests do not establish capacity for different accounts or populated histories.

| Scenario | Previous final successes | New final successes | Successful requests | Time for 95% of successful responses | Completed after 60 s |
|---|---:|---:|---:|---:|---:|
| Open live streams | 64 | 15,000 | 15,000 | 1.483 s | N/A |
| Burst | 191 | 15,000 | 15,000 | 17.787 s | N/A |
| One minute of fallback, different filters | 221 | 15,000 | 54,327 | 16.722 s | 10,692 |
| One minute of fallback, same filter | 230 | 15,000 | 58,867 | 13.551 s | 11,276 |

All streams received an initial overview within four seconds of their request and stayed open through the end of the ramp. Connecting everyone took 51.069 seconds. During the burst 12,843 requests took over four seconds. The fallback driver stops scheduling after one minute and allows queued reads to finish. The two runs finished after 75.815 and 73.344 seconds. All returned valid overviews. A successful last read can still be slow.

A preliminary run before sharing pending settings reads took 39.278 seconds for the burst. The final run took 19.355 seconds. These are single observations.

## Regression and recovery

267 Python tests passed with two dependency warnings. 30 frontend tests and the build passed. Chromium returned to Live twice with one document load, two fallback reads, three stream requests and zero page errors. Forced failures produced waits of 5.21 and 10.43 seconds, then 4.19 seconds after success. Four busy replies were retried. Two copies of 100 valid submissions produced 100 records. Conflicting data received 409 and unsigned data received 401. Despite a forced worker crash there were 101 attempts and only 100 matching orders and receipts.

## Reproduce locally

Use the [native local setup](milestone-23.md) and Node 24. Use a fresh disposable local eventguard_test before each Python scenario. Stop all other workers. Run these PowerShell commands from the repository root. The browser check needs Playwright and Chromium.

```powershell
npm --prefix frontend test
npm --prefix frontend run build
$env:EVENTGUARD_DB = "eventguard_test"
python -m alembic upgrade head
python -m pytest -q
$env:CHROMIUM_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"
# Before each command below, start a fresh test database and run python -m alembic upgrade head
python -m scripts.check_dashboard_scale --viewers 15000
python -m scripts.check_recovery
python -m scripts.benchmark_m23 --viewers 15000 --count 15000
python -m scripts.benchmark_m23 --viewers 1 --count 15000
python -m scripts.check_dashboard_scale --viewers 15000 --count 15000
```

## Interview practice

1. Why does a successful final refresh still allow a slow dashboard?
2. Which parts of the overview can two viewers share safely?
3. Why did 101 delivery attempts create only 100 orders?

Practice adding a test that changes one destination's metric window and checks both filtered results after the cache expires.

## Payment results

Each run sent 15,000 signed events with eight submissions in flight. Times begin at the first submission, after opening the live streams. All three runs matched 15,000 delivered events, 15,000 orders and 15,000 receipts.

| Dashboard load | Previous seconds | New seconds | Acknowledgement time for 95% |
|---|---:|---:|---:|
| One live dashboard | 765.882 | 467.926 | 214.16 ms |
| 15,000 live viewers of the same overview | 832.323 | 510.069 | 499.56 ms |
| 15,000 filters polling for the first minute | 607.00 | 514.33 | 262.95 ms |

The live tests each needed 15,000 attempts. One viewer saw 32.06 deliveries per second on average. With 15,000 viewers this was 29.41. All connected in 44.439 seconds, with the slowest first response at 3.887 seconds. All saw the final count within 519.525 seconds of starting submission. Zero connections had gaps over 20 seconds compared with 4,650 previously. The longest gap between messages including heartbeats was 13.178 seconds. This measures connection activity, not the age of every displayed value.

During the combined fallback check all 15,000 dashboards had successful first and last reads, up from 88 successful last reads. All 45,897 reads succeeded. Of these, 38,596 took over four seconds and 11,998 completed after the one-minute window. The 95th percentile was 19.772 seconds. Dashboard traffic ended after 78.967 seconds while workers continued processing. Every expected payment key matched its order and receipt.

**Decision** — All executed checks passed. Keep the four fixed workers. Long fallback waits, untested populated filters, separate accounts and sustained production traffic remain open concerns. These results do not demonstrate production readiness or 15,000 payments per second.

[Recorded measurements](milestone-23-retest-results.json)
