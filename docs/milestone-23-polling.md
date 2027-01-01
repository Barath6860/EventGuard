# Milestone 23 — Dashboard recovery after a broken live connection

## Why the dashboard slowed down

A browser normally receives updates over one open connection (SSE). When that connection breaks, the dashboard can ask for the data itself. This is backup polling. The overview asks for five things at once. If 258 dashboards do this together, the server can get 1,290 requests in a burst. It can reply with HTTP 503, meaning it is busy. A missing response leaves that overview incomplete.

## What changed

- **Random timing (jitter).** Each overview with existing live data waits a random 0–30 seconds before the first backup read. If live data returns sooner, it cancels the read. A new overview with no data waits at most 1.5 seconds after its first stream failure. If SSE is unavailable, the dashboard still has a way to load data.
- **Longer waits after errors (exponential backoff).** The first failed overview read leads to a 5–10 second wait. The second leads to 10–20 seconds. Later waits stay between 15 and 30 seconds. These ranges start after each failed read. Further stream errors cannot start another timer while one is pending.
- **Recovery.** A successful read resets the delay to 4–6 seconds. A valid live message stops backup reads. Manual refresh still works immediately when idle. Hidden tabs cancel timers. Webhook workers and payment retries have their own schedules.
- **Trade-off.** During a long outage the displayed data can be older. Random timing reduces the chance of a rush. It cannot guarantee a maximum number of requests per second.

## Model check

The original model's cutoff differed by about 0.00000000000000011 between runs on different systems. That was enough to produce a different version ID. For the original dataset seed, the ID calculation now uses the recorded cutoff only within 0.000000000000001 of it. Scoring still uses the learned value. All other fields, including library versions, remain part of the ID. The expected ID remains `if-3eed57f24e1005ca`. The selected worker model is unchanged.

## How to repeat the local checks

Use the [Milestone 23 setup](milestone-23.md) from the repository root. Use a new, empty, migrated native eventguard_test database for each Python command, without other workers. Run only on a disposable local machine. The scripts were tested on Linux. These are PowerShell commands for an equivalent setup with Python, Node, PostgreSQL, Playwright and a local Chrome installation.

```powershell
npm --prefix frontend test
npm --prefix frontend run build
python -m pytest -q
python -m scripts.check_burst
python -m scripts.check_burst --fixed
python -m scripts.check_burst --jitter
$env:CHROMIUM_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"
python -m scripts.check_recovery
```

## Files and practice

- frontend/src/data/pollDelay.js chooses a delay from the polling interval, failure count and connection state. frontend/src/data/usePolling.js schedules or cancels the read. frontend/test/pollDelay.test.js checks the ranges and cap.
- scripts/check_burst.py uses the frontend timing function to schedule simulated HTTP reads. scripts/check_recovery.py checks the built dashboard in Chromium.
- backend/ml/anomaly_model.py computes the baseline ID. backend/ml/optimization.py shares its reference cutoff. tests/test_model_optimization.py checks rounding and real changes.
- ROADMAP.md, docs/final-report-performance.md and this note record the outcome.

1. Why can a fixed retry time cause another rush?
2. Why should a successful read reset the wait?
3. Why can a dashboard show stale data even when delivery succeeds?

Practice calculating how many requests 50 overviews make in one round. Then explain how jitter changes the timing of those requests.

## How the comparison works

Each run uses a fresh local PostgreSQL database, four workers, 100 synthetic signed payments and 258 simulated overviews with one login. Each overview needs five successful HTTP responses. The count of 258 comes from the earlier 15,000-stream test. The simulation assumes these users lost their streams together. It does not open 258 browsers or simulate live connections returning. Node runs the same delay function used in React. The Python driver waits for all five results in each round. React can report an error as soon as one request fails. In the browser a live update can also cancel a scheduled read.

The immediate control runs once. The fixed control starts immediately and waits five seconds between failed rounds. Both retry tests stop after the first complete refresh or six attempts. Six is a test limit only. A visible dashboard keeps trying during the outage. The fixed control models the regular timer without extra stream failure callbacks. The new simulation starts with the interrupted stream delay, assuming existing data. Neither models a mass first login.

For a longer outage use `python -m scripts.check_burst --sustained` against another fresh database. In that run successful dashboards continue to refresh for a minute. The script counts users with at least one successful refresh separately from users whose last refresh succeeded. HTTP 503 totals include every failed read, even if the next round succeeds.

## Recorded runs

| Run | Newly successful dashboards by attempt | Webhook acknowledgement p95 |
|---|---|---:|
| Immediate only | 18 | 1443.03 ms |
| Five-second fixed timer | 26, 49, 54, 28, 22, 31 | 2333.85 ms |
| Jitter and backoff, first run | 236, 20, 2 | 572.66 ms |
| Jitter and backoff, second run | 220, 35, 3 | 726.54 ms |

The fixed test failed its completion assertion as intended when 48 clients still lacked a full refresh. The immediate test has no retry assertion. Each run used a separate database. See the [performance report](final-report-performance.md) for total HTTP requests and completion times. The measured acknowledgement times depend on the test machine and how much the dashboard requests overlap with the payments.

## Chromium results

With the random value fixed at 0.04 for repeatable browser timing, the dashboard switched to polling and back to Live twice. It made two backup summary requests and three stream requests in one page load without page errors. The receiver saved one order before a simulated worker crash. After recovery 101 attempts produced 100 matching orders and receipts from 100 unique events. The dashboard showed 100 delivered.

In a second scenario the browser kept receiving HTTP 503 on the stream. The test intercepted two summary requests and returned 503, then allowed real reads. Measured gaps were 5.26 seconds, 10.47 seconds and 4.23 seconds. This confirms that further stream failures did not cause immediate retries and that the wait reset after a complete refresh. The load simulations used normal random values.

## One-minute outage

The sustained test failed the all-users check. 36 users had no successful refresh, 222 succeeded at least once, and 63 succeeded on their final read. There were 3,822 HTTP 200 and 3,223 HTTP 503 responses over 60.223 seconds. The webhook acknowledgement p95 was 623.32 ms. The database recorded 100 deliveries, 100 orders, 100 receipts and zero abandoned attempts. A single follow-up overview passed. The failure was kept visible in the test.
