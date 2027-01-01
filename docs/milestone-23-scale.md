# EventGuard — Local checks at 15,000 requests

## How to read the tests

A successful webhook submission means the event is stored. The delivery checks also compare event IDs with orders and receipts. Eight requests can be in flight, with four fixed workers processing the queue. A batch of 15,000 does not mean 15,000 per second.

The local application loads one operator account. The shared stream test opens separate connections to the same view. To test the cost of independent views without changing sign-in, the separate-view test requests a different synthetic destination filter for each simulated user. This prevents sharing database work across those views. It does not exercise 15,000 separate logins. The filters have no stored metric windows, so populated individual histories may cost more.

### Live connections and fallback

The shared benchmark opens streams in groups of up to 100 and holds them until delivery. The client times out after 30 seconds of silence. It does not automatically reconnect. The real browser waits four seconds for initial data and 20 seconds between updates. We report gaps separately where available.

The separate-view check requests 15,000 unique streams and holds each successful one open until all attempts finish. The application allows 64 simultaneous distinct feed keys per process. A stream that returns HTTP 200 and ends before sending its first dashboard snapshot is counted as a failure.

The Node driver schedules 15,000 virtual dashboards with at most 512 sockets at once. It checks the response for all five overview sections. A burst sends one request per dashboard. The one-minute scenarios use the actual frontend jitter and backoff code, with the stream unavailable for the whole minute. Users continue after success. After the minute, the generator lets queued requests finish. Late counts include requests completed after the deadline. Elapsed time and response times include the client's own queue. Real browser tabs may behave differently.

### Reproduction

Use the existing [local test setup](milestone-23.md). Each Python database test requires its own fresh, migrated native eventguard_test with no other workers, using synthetic data only. Use Node 24 and Python in the project environment. The browser test needs Playwright and a local Chromium executable. These PowerShell commands assume the repository root. Never run them against the public site.

```powershell
npm --prefix frontend test
npm --prefix frontend run build
python -m pytest -q
$env:CHROMIUM_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"
python -m scripts.check_recovery
python -m scripts.benchmark_m23 --viewers 1 --count 15000
python -m scripts.check_dashboard_scale --viewers 15000
python -m scripts.benchmark_m23 --viewers 15000 --count 15000
python -m scripts.check_dashboard_scale --viewers 15000 --count 15000
```

The dashboard suite returns a failure if any scenario misses the final refresh target. It records results for each mode before reporting that failure. A failed test should stay visible.

## What changed

- scripts/benchmark_m23.py allows a test scenario to reuse the existing disposable setup.
- scripts/check_dashboard_scale.py logs into the test service, launches the dashboard driver and records the result.
- scripts/dashboard_load.mjs runs the virtual viewers locally. The temporary session is passed over standard input and excluded from reports.
- ROADMAP.md, docs/final-report-performance.md and this report record the results. No application limits or delivery code changed.

## Interview practice

1. Why is 15,000 shared connections different from 15,000 independent dashboard views?
2. Why can an HTTP 200 stream still fail to display anything?
3. What evidence shows that an accepted payment actually reached the receiver?

Practice calculating the number of overview requests per second if 15,000 dashboards refresh every five seconds. Compare that with the earlier five-request design.

## Results

**The independent-view target failed.** Only 64 out of 15,000 distinct streams returned an initial overview and remained open. The remaining 14,936 ended without a snapshot. Of the 64 successful streams, 62 took longer than the browser's four-second initial wait. Successful response p95 was 4.751 seconds. The attempt took 251.779 seconds in total, with at most 512 simultaneous sockets in this driver.

The limit is explicit in backend/app/live.py. Subscription keys include the username, view and filters. The application creates one producer per key. Once 64 are active a new key gets no producer and its stream ends. Changing the numeric cap alone would allow many more repeating database reads. The fallback endpoint combines sections, but cannot combine work across unrelated keys.

The first combined shared-stream attempt passed 12,500 connected viewers and then one reader timed out waiting 30 seconds for a message. The test stopped before webhook submission. It overlapped other local tests. Separate databases isolate data, but CPU and memory are shared. Treat the measurements as local stress evidence, not a hardware rating.

The full Python suite passed 265 tests with two dependency warnings. The frontend passed 30 tests and built successfully. These checks cover correctness and cannot establish capacity.

### Overview reads

| Mode | Users | First success on first attempt | At least one success | Successful last attempt | HTTP 200 | HTTP 503 | Duration |
|---|---:|---:|---:|---:|---:|---:|---:|
| Separate filters, one burst | 15,000 | 191 | 191 | 191 | 191 | 14,809 | 22.858 s |
| Separate filters, one minute of polling | 15,000 | 264 | 747 | 221 | 768 | 46,759 | 61.122 s |
| Shared filter, one minute of polling | 15,000 | 826 | 2,712 | 230 | 3,199 | 51,580 | 60.210 s |

All three overview scenarios failed. One-minute results include 119 late completions with separate filters and 114 with a shared filter. Response p95 among successes was 21.296 seconds in the burst, 10.573 seconds during separate polling and 3.684 seconds with a shared filter. These include time in the client queue and exclude failed requests. The burst was queued together, not sent on 15,000 simultaneous sockets.

The read limit is 32 concurrent requests in the local API process. A busy response is an intentional safeguard. With a five-second average healthy interval, 15,000 dashboards would ask for roughly 3,000 overview reads per second before accounting for response time or backoff. Aggregation cuts the number of requests per refresh but does not guarantee this throughput.

The dashboard-only runs used an empty test database. They overlapped the separate single-viewer webhook test on the same host. Test independent user accounts only after account support exists. The distinct filters are a way to measure separate work and cannot establish tenant access isolation.

### Browser and crash recovery

The separate Chromium test passed. Two copies of each of 100 valid submissions produced 100 stored events. The test sender retried three busy responses. A different payload using the same key received 409 and the unsigned request received 401. After the receiver saved an order, a forced worker exit caused another attempt. There were 101 attempts in total, 100 matched orders and 100 receipts. The page returned to Live twice with one document load, two overview reads, three stream requests and no page errors. Gaps after two forced errors were 5.39 and 10.59 seconds. A successful refresh reset the wait to 4.29 seconds.

### One dashboard, 15,000 signed payments

All 15,000 submissions were accepted in 292.172 seconds. The 95th percentile acknowledgement took 383.23 milliseconds. Four workers delivered all 15,000 in 765.882 seconds from the first submission, or 19.59 per second. The matching order and receipt counts were 15,000 each, the receiver totals were also 15,000 each, and there were 15,000 attempts. The dashboard received the final count. Its longest message gap was 2.301 seconds. This test overlapped other local work and its timings are not an isolated benchmark.

### Isolated repeat with 15,000 shared SSE connections and 15,000 payments

With the other tests stopped, the existing benchmark opened all 15,000 streams in 92.110 seconds. Eighteen took more than four seconds for the first snapshot. The slowest first snapshot took 4.747 seconds. The API accepted all 15,000 signed requests in 829.892 seconds. The 95th percentile acknowledgement took 1,007.42 ms.

All 15,000 delivery attempts matched 15,000 orders and 15,000 receipts. Delivery took 832.323 seconds from first submission (18.02 per second), and all 15,000 test connections saw the final count by 841.267 seconds. However, 4,650 connections (31%) had a gap longer than 20 seconds, with a longest gap of 21.723 seconds. The 30-second test client stayed connected while a browser could have entered fallback. The number affected is cumulative and does not mean they all disconnected together.

### Combined distinct overview fallback and payment intake

The last test started 15,000 signed webhook submissions with eight in flight alongside the first minute of polling for 15,000 distinct dashboard filters. The generator let pending reads finish, then stopped adding dashboard traffic. This scenario does not hold 15,000 requests in flight or maintain the outage for the full delivery batch.

Only 314 dashboards succeeded on their first read, 948 succeeded at least once and 88 succeeded on the final read. Of 52,133 reads there were 992 successes and 51,141 HTTP 503 responses. The test lasted 62.132 seconds including 652 late completions. Successful read p95 was 4.573 seconds. The dashboard check failed.

All 15,000 signed submissions were accepted. Acknowledgement p95 for the whole batch was 259.45 ms. The final database check matched each expected key from 0 to 14,999 to a delivered event, order with its expected ID, and receipt. It found 15,000 stored events, orders and receipts in 607.0 seconds. The script exited with a failure specifically for the dashboard scenario.

[Recorded measurements](milestone-23-scale-results.json) include the failed setup attempt. Timings vary with host load and the random schedule. The three batches used different workloads, so their durations are not a speedup comparison.
