# EventGuard manual testing guide

Project: **EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**.

This guide uses the native Windows services and **synthetic payments**. Each scenario uses the real intake API, PostgreSQL, worker and receiver. The expected results below are demonstration checks. The live verification section records the runs actually executed for this guide.

## Signed intake workflow (Milestone 17C)

Start with the [HMAC setup and Python signing example](milestone-17c-hmac.md#native-windows-startup). For each payment body below, paste the exact JSON into a UTF-8 file, then sign and send it from PowerShell. These instructions replace the old unsigned intake steps. Continue to use Receiver Swagger for fault controls and Backend Swagger for authenticated read and retry endpoints.

~~~powershell
$paymentFile = Join-Path $env:TEMP 'eventguard-demo-payment.json'
notepad $paymentFile
.\.venv\Scripts\python.exe -m source.payment --body-file $paymentFile
~~~

The syntax for Docker is `.\.venv\Scripts\python.exe -m source.payment --docker --body-file $paymentFile`. Keep the source and event key aligned with the selected fault. For a duplicate test, send the same file again. A changed amount under the same identity returns 409 when signed. For the deliberate receiver 422 test, sign the JSON with the missing payment status as shown. That envelope is accepted by intake and rejected later by the receiver. Intake returns 401 for unsigned requests. Use Lab group 13 for authentication failures.

## Before testing

Open three tabs:

| Tab | URL | What you use it for |
| --- | --- | --- |
| Backend Swagger | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | Inspect the intake schema, use the signed CLI for submissions, and inspect `GET /events/{event_id}`, or request `POST /events/{event_id}/retry` |
| Receiver Swagger | [127.0.0.1:8001/docs](http://127.0.0.1:8001/docs) | Apply and reset `POST /demo/fault-mode` |
| Dashboard | [127.0.0.1:5173](http://127.0.0.1:5173/) | Sign in, inspect Events, Metrics and Anomaly Alerts, and request manual retries |

Keep PostgreSQL running with `eventguard_dev`. If a service is down, start only that service. Use separate PowerShell terminals from the EventGuard project directory:

~~~powershell
# FastAPI
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Receiver, in a separate terminal
$env:EVENTGUARD_DEMO_FAULTS = '1'
.\.venv\Scripts\python.exe -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001

# One worker, in a separate terminal
.\.venv\Scripts\python.exe -m backend.worker.worker --database eventguard_dev --receiver-port 8001

# Dashboard, in a separate terminal
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
~~~

- **Swagger sequence.** Expand the exact operation, click **Try it out**, replace the example body with the supplied JSON and click **Execute**. For a path parameter, paste the UUID from the intake response into the `event_id` field. For protected read/retry operations, sign in first using the dashboard in the same browser profile and use `127.0.0.1` consistently. If Swagger returns 401, sign in on **Backend Swagger → POST /api/auth/login → Try it out** using the username and password from your ignored local login file. Swagger sends the session cookie automatically. The sign-in endpoint may not offer a schema-generated body editor because it reads raw JSON. If so, use the dashboard or use the same-origin PowerShell login shown in Test 4. Intake and the enabled loopback fault control do not require a dashboard sign-in.
- **Events sequence.** Open **Events**, type the exact source into the source filter, apply the filter, and search for the exact key given in each scenario. Click the row to see the status, retry controls and delivery timeline. Clear stale status filters and refresh when needed. A visible waiting drawer refreshes about once a second. The countdown reaches zero before the worker necessarily picks up the event. Use the recorded timestamps for precision.
- **Use fresh identities.** The `placement-demo-1211-v1` bodies below were reserved for your walkthrough. For a later run, replace the source suffix and each order-ID suffix consistently in both the fault and payment bodies. You can also change the event keys. Reuse the exact identity and body only when deliberately demonstrating an identical repeat. The fault control holds **one target at a time** and replaces its current configuration with every call. Run these tests in sequence.
- **Reset after every scenario.** On Receiver Swagger, execute **POST /demo/fault-mode** with this body whenever a test says to reset. Check the HTTP **200** response with `"mode": "normal"`. If an in-flight request already selected a fault, resetting only affects subsequent requests.

```json
{"mode":"normal"}
```

## Why the original event failed

I inspected event `64e1ef93-d209-42b9-9cf3-8845c7b350c5` in `eventguard_dev`. Its saved payload has `order_id`, `amount` and `currency`, but omits the required **`payload.status`**. Validating that actual payload against `PaymentDetails` returned `status: Field required`. I sent a fresh diagnostic request to the live receiver with the same missing field and a correctly computed idempotency header. It responded **422** with `{"detail":"Expected a valid paid order."}`. The original attempt's saved error and the live diagnostic agree. The worker stores the HTTP status and a generic failure string, not the original receiver response body. I found no copy of the historical response body in the repository's saved logs.

The two validation steps serve different purposes:

1. **Intake** checks that the event envelope is valid and that `payload` is a JSON object. It commits before acknowledging with **202 Accepted**.
2. **The receiver** checks the computed idempotency header, event type and the payment-specific schema. The missing field causes a validation error. The transaction rolls back its tentative receipt, so there is no order or receipt for this failed event.
3. **The worker** records HTTP 422 as a terminal HTTP failure. There was one automatic attempt, zero manual attempts, no scheduled retry, and the retry button was disabled. Fix the originating payment and submit it as a **new** event. Submitting changed content under the old key returns 409.

| Field | Actual contract |
| --- | --- |
| `source` | String, 1–128 characters after trimming. It names the producer and forms half of the event's identity. |
| `event_key` | String, 1–128 characters after trimming. It identifies one event within that producer. |
| `event_type` | String accepted in the envelope. This receiver processes `payment.succeeded`. |
| `payload` | JSON object holding the payment fields. |
| `payload.order_id` | String, 1–128 characters after trimming. Use a fresh order ID for each distinct confirmation. The receiver enforces order ID uniqueness. |
| `payload.amount` | JSON integer from 1 through 9223372036854775807. A quoted string, decimal, boolean, zero or negative amount fails validation. The demo stores the integer as sent. |
| `payload.currency` | String of exactly three ASCII uppercase letters, such as `INR`. The schema checks the format and has no currency allowlist. |
| `payload.status` | String with the exact value `payment_success`. It is required. It differs from the event type and from the receiver's saved confirmation status, `CONFIRMED`. |

The backend worker supplies `Idempotency-Key` on delivery. You do not add it to the intake JSON. For direct receiver inspection, `POST /demo/receive` requires the header computed as SHA-256 of the compact JSON array `[source,event_key]`. A bare header value equal to the event key does not pass that check.

## Swagger walkthroughs

Sign all payment requests below with the **intake CLI** and send them to the **backend**. Fault configurations go to the **receiver**. A displayed order confirmation means one row in `receiver.orders`, and a receipt means one row in `receiver.processed_events`. Use the SQL section to verify those counts.


### Test 1 — Normal successful payment

Show the full healthy flow from durable intake to one order confirmation.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "normal"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-001",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-001",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Reset first, then submit the payment. Open the drawer from the Events page.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-001`. Open the matching drawer. Expect intake **202**, then **DELIVERED** with `[200]`. There is one automatic attempt, no countdown and no manual retry. PostgreSQL has one event, one attempt, one order and one receipt. Pass if the receipt contains `CONFIRMED` and names the same order. **Interview:** acceptance and delivery happen at different times.


### Test 2 — Temporary HTTP 503 and automatic recovery

Show that a temporary outage can recover on the second attempt.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "unavailable",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-002",
  "retry_after": 25
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-002",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-002",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set this fault before submitting. The `25` gives you time to see the waiting state. As soon as the first `503` appears, execute the normal reset **before** the recorded retry is due. A late reset may produce another 503. Use a fresh identity if you need an exact two-attempt demonstration.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-002`. Open the matching drawer. Expect intake **202**, then `RETRY_SCHEDULED` and a countdown up to about 25 seconds, then **DELIVERED** with `[503, 200]`. Both attempts are automatic. Attempt 2 starts at or after attempt 1's stored `retry_not_before`. PostgreSQL has one event, two attempts, one order and one receipt. **Interview:** a transient failure plus persisted scheduling enables recovery even if the worker waits or restarts.


### Test 3 — Persistent HTTP 503 and the six-attempt cap

Observe exponential backoff, jitter and the automatic budget.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "unavailable",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-003"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-003",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-003",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set this fault, submit and leave it active until attempt 6 finishes. Give an idle worker about a minute. Reset only after the event is terminal. Leave the Manual retry button untouched for this test.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-003`. Open the matching drawer. Expect intake **202**, then **FAILED** with `[503, 503, 503, 503, 503, 503]`. Timeline records five scheduled waits, within 1–1.25, 2–2.5, 4–5, 8–10 and 16–20 seconds from completion to scheduled time. Actual pickup can be later. After attempt 6 there is no countdown and no seventh automatic attempt. One event, six attempts, zero orders and zero receipts. **Interview:** a bounded budget and jitter limit load during outages.


### Test 4 — Slow HTTP 200 responses and anomaly detection

Use the PowerShell block for a dependable demo. Swagger can show an individual slow success well. For six in one window, begin right after the start of a UTC minute, use an otherwise idle queue, and process each fault/body pair below in order:

1. In **Receiver Swagger → POST /demo/fault-mode**, click **Try it out**, paste the first configuration and click **Execute**.
2. Use the **signed intake CLI** with the matching payment JSON. Expect **202**. Open **EventGuard → Events**, filter source `placement-demo-1211-v1`, and search the matching key from `interview-pay-004-1` to `interview-pay-004-6`.
3. Verify that event became **DELIVERED** with one HTTP 200 attempt around two seconds. Only then replace the fault target and execute the next payment. The first five should be completed before the minute ends, and all six are preferable. If they span a boundary, use SQL to count attempts in each actual window. A sparse window cannot count as an ML detection failure.
4. Reset to normal after the sixth delivery and wait for the UTC minute to close. In **Metrics**, inspect the P95 chart at that minute. Then open **Anomaly Alerts** and check the card whose window start/end matches. Make sure the timezone selector matches the times you are comparing. Pass for delivery if six successful first attempts have six orders and six receipts and no retry countdown. Pass for the anomaly case if the controlled eligible window is classified anomalous and has an active matching alert. Record the actual result. A valid slow window classified normal is a false negative for this experiment.

#### Slow payment 1

Receiver fault body

```json
{
  "mode": "slow",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-1"
}
```

Intake body

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-1",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-004-1",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

#### Slow payment 2

Receiver fault body

```json
{
  "mode": "slow",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-2"
}
```

Intake body

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-2",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-004-2",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

#### Slow payment 3

Receiver fault body

```json
{
  "mode": "slow",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-3"
}
```

Intake body

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-3",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-004-3",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

#### Slow payment 4

Receiver fault body

```json
{
  "mode": "slow",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-4"
}
```

Intake body

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-4",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-004-4",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

#### Slow payment 5

Receiver fault body

```json
{
  "mode": "slow",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-5"
}
```

Intake body

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-5",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-004-5",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

#### Slow payment 6

Receiver fault body

```json
{
  "mode": "slow",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-6"
}
```

Intake body

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-004-6",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-004-6",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```


#### PowerShell alternative for the six-event batch

Run this from the project folder with all four local services active and no other test producer or outstanding retry for the same receiver. It generates fresh identities independently of the Swagger bodies. It reads your existing ignored login file without printing credentials and uses authenticated **reads** to observe attempts.

```powershell
$ErrorActionPreference = 'Stop'
$api = 'http://127.0.0.1:8000'
$receiver = 'http://127.0.0.1:8001'
$version = 'if-v2-d98e52d236ac428c'
$login = Get-Content -Raw '.env.auth-local/local-login.json' | ConvertFrom-Json
Invoke-RestMethod -Method Post -Uri "$api/api/auth/login" -Headers @{Origin=$api} -ContentType 'application/json' `
    -Body (@{username=$login.username;password=$login.password} | ConvertTo-Json -Compress) `
    -SessionVariable dashboard | Out-Null
$headers = @{ 'Origin' = $api }
$source = 'placement-slow-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
$reset = '{"mode":"normal"}'
$poll = @{ WebSession=$dashboard; Headers=$headers; TimeoutSec=5 }
$anchor = [DateTimeOffset]::UtcNow
$start = $anchor.AddTicks(-($anchor.Ticks % [TimeSpan]::TicksPerMinute)).AddMinutes(1)
$end = $start.AddMinutes(1)
$results = @()

try {
    Write-Host "Source: $source. Waiting for the UTC window $($start.ToString('o'))."
    while ([DateTimeOffset]::UtcNow -lt $start.AddSeconds(1)) { Start-Sleep -Milliseconds 200 }

    foreach ($index in 1..6) {
        if ([DateTimeOffset]::UtcNow -gt $end.AddSeconds(-8)) {
            throw 'Too little time left in this minute. Let the last event finish and run again in a fresh window.'
        }
        $key = "$source-$index"
        $fault = @{mode='slow';source=$source;event_key=$key} | ConvertTo-Json -Compress
        $payment = @{
            source=$source
            event_key=$key
            event_type='payment.succeeded'
            payload=@{order_id="ORD-$key";amount=1500;currency='INR';status='payment_success'}
        } | ConvertTo-Json -Depth 4 -Compress

        Invoke-RestMethod -Method Post -Uri "$receiver/demo/fault-mode" `
            -ContentType 'application/json' -Body $fault -TimeoutSec 5 | Out-Null
        $paymentFile = New-TemporaryFile
        try {
            [IO.File]::WriteAllText($paymentFile.FullName, $payment)
            $accepted = .\.venv\Scripts\python.exe -m source.payment --body-file $paymentFile.FullName
            if ($LASTEXITCODE -ne 0 -or $accepted -notmatch '^HTTP 202 ') { throw "Expected signed intake 202 for $key." }
            $id = ($accepted.Substring(9) | ConvertFrom-Json).event_id
        } finally {
            Remove-Item -LiteralPath $paymentFile.FullName
        }
        do {
            Start-Sleep -Milliseconds 200
            $event = Invoke-RestMethod -Uri "$api/events/$id" @poll
        } while ($event.status -notin 'DELIVERED','FAILED' -and [DateTimeOffset]::UtcNow -lt $end)
        $attempt = $event.attempts | Select-Object -First 1
        if ($event.status -ne 'DELIVERED' -or $event.attempt_count -ne 1 -or
            $attempt.http_status -ne 200 -or $attempt.duration_ms -lt 1900 -or
            [DateTimeOffset]$attempt.finished_at -lt $start -or [DateTimeOffset]$attempt.finished_at -ge $end) {
            throw "Invalid slow delivery or crossed the minute boundary: $key"
        }
        $results += [pscustomobject]@{event_key=$key; id=$id; status=$event.status
            http_status=$attempt.http_status; duration_ms=$attempt.duration_ms; finished_at=$attempt.finished_at}
    }
} finally {
    Invoke-RestMethod -Method Post -Uri "$receiver/demo/fault-mode" `
        -ContentType 'application/json' -Body $reset -TimeoutSec 5 | Out-Null
}

$results | Format-Table -AutoSize
$destination = [uri]::EscapeDataString("$receiver/demo/receive")
$from = [uri]::EscapeDataString($start.ToString('o'))
$to = [uri]::EscapeDataString($end.ToString('o'))
$metricsUrl = "$api/metrics?destination=$destination&start_at=$from&end_at=$to&model_version=$version"
$scoreWait = $end.AddSeconds(45)
do {
    Start-Sleep -Seconds 1
    $window = (Invoke-RestMethod -Uri $metricsUrl @poll).items | Select-Object -First 1
} until ($window.anomaly_score -or [DateTimeOffset]::UtcNow -ge $scoreWait)

if (-not $window) { throw 'No aggregated metric window is available yet. Inspect the worker logs and pgAdmin.' }
$window | ConvertTo-Json -Depth 6
if ($window.attempt_count -ne 6 -or $window.abandoned_count -ne 0 -or $window.error_rate -ne 0 -or
    $window.timeout_rate -ne 0 -or $window.retry_rate -ne 0 -or $window.p95_latency_ms -lt 1900) {
    throw 'This destination window included unrelated attempts or its metrics were incomplete. Verify membership in pgAdmin.'
}
if (-not $window.anomaly_score) { throw 'Eligible window exists but no current score was returned. Check worker model readiness.' }
$alert = (Invoke-RestMethod -Uri "$api/alerts?destination=$destination&model_version=$version&limit=100" @poll).items |
    Where-Object { $_.window_id -eq $window.id } | Select-Object -First 1
if ($window.anomaly_score.is_anomaly) {
    if (-not $alert.active) { throw 'Anomaly score exists without a matching active alert.' }
    $alert | Select-Object id, window_id, active, first_detected_at | Format-List
} else {
    Write-Warning 'The model classified this valid slow window as normal. Record the score as a false negative in this controlled experiment.'
}
```

**How the script works**

1. It signs in to obtain a local cookie. The local CLI signs `POST /events`. The script calls the loopback demo control separately. The `GET /events/{id}` request uses the cookie to observe the worker's actual result.
2. It computes the next whole UTC minute and waits until just after it starts. The time bounds are inclusive at the start and exclusive at the end. The script stops launching events near the end to avoid crossing it.
3. It creates one source and a unique event key and order ID per request. Since the receiver exposes only one target, it sets that exact target before submitting and waits for one slow HTTP 200 before advancing. The worker claims and delivers each event as usual.
4. It checks actual completion time and latency. It also checks aggregate counts, P95 and rates so that a mixed window is detectable. `finally` resets the receiver during cleanup from normal execution or a handled failure. After a forced interruption, use the Swagger reset.
5. It polls the closed window for the deployed model's score and matches the alert by window ID. It reports when the metrics are available but the score is still pending. No attempts, windows or alert rows are written by the script itself.

**How anomaly detection fits in**

- Attempts are grouped by destination and their `finished_at` in fixed 60-second UTC windows. There is no per-source metric window. Five observed attempts are the minimum, so one slow request is visible in Events but cannot on its own give a scorable window. Abandoned attempts are tracked separately.
- Five ordered numeric inputs are attempt count, error rate, timeout rate, P95 latency and retry rate. For six successes around two seconds, with no other destination traffic, you should see count 6, the three rates at 0 and P95 equal to the slowest duration by the nearest-rank rule. Slow HTTP 200 confirmations successfully satisfy the delivery contract and do not make the retry policy schedule another send.
- The worker checks telemetry approximately every five seconds. A completed eligible window may remain unscored briefly while the worker is busy, the model initializes, older windows are being scored or a newer window revision awaits scoring. Check **Metrics**, the SQL join and the worker logs before concluding there is a problem.
- The tooltip and alert drawer show the decision score, threshold and model version. With the current model `if-v2-d98e52d236ac428c`, a score **at or below** the stored cutoff `-0.018367479674222253` is anomalous. A score above it is normal. The metrics provide evidence of unusual behavior. The model cannot tell you the exact root cause.


### Test 5 — API timeout and automatic retry

Observe a timeout before the receiver confirms an order.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "timeout",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-005"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-005",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-005",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set this fault, submit, and keep the drawer open. The receiver sleeps six seconds before returning its simulated 503. The worker usually stops waiting around five seconds. For the deterministic demo, leave the fault on until all six timeouts are recorded, then reset. Allow up to two minutes on an idle setup. To demonstrate recovery instead, reset immediately after seeing the first timeout. Depending on polling and pickup timing, more than one timeout can precede the successful retry.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-005`. Open the matching drawer. Expect intake **202**. A timed-out attempt shows a blank HTTP status and `error_type = timeout`, followed by a countdown if another automatic slot is available. With the fault held, the event ends **FAILED** with six timeout attempts, zero orders and zero receipts. If you reset early enough, expect **DELIVERED** followed by one order and one receipt, with the last attempt showing 200. **Interview:** a client deadline is different from an HTTP error status.


### Test 6 — HTTP 429 and Retry-After

Verify that a valid Retry-After delays the next request.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "rate_limit",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-006",
  "retry_after": 25
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-006",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-006",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set the fault and submit. Observe HTTP 429 and the stored Retry-After time, then reset to normal **before** that time. Keep watching even after the reset. Compare the attempt timestamps in SQL.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-006`. Open the matching drawer. Expect intake **202**, then `RETRY_SCHEDULED`, then **DELIVERED** with `[429, 200]`. The second send starts at least 25 seconds after the first attempt finished. Both attempts are automatic, with one order and one receipt at the end. Pass if resetting the fault does not release the stored hold early. **Interview:** the worker schedules the later of its backoff and the receiver's minimum wait.


### Test 7 — Permanent HTTP 400

Show why a simulated bad request is terminal.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "bad_request",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-007"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-007",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-007",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set the fault, submit, wait for the recorded 400, then reset. Inspect the reason on the retry control.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-007`. Open the matching drawer. Expect intake **202**, **FAILED**, exactly one attempt `[400]`, no countdown and disabled manual retry. One event, one failed attempt, zero orders and zero receipts. Pass if waiting after reset creates no new attempt. **Interview:** retries cannot fix a permanent request error.


### Test 8 — HTTP 422 from receiver validation

Reproduce the reported missing field with a fresh event.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "normal"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-008",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-008",
    "amount": 1500,
    "currency": "INR"
  }
}
```

Reset, then submit the **deliberately incomplete** payment below. The intent is to omit only `payload.status` while keeping the envelope valid. Leave the receiver in normal mode.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-008`. Open the matching drawer. Expect intake **202**, **FAILED**, exactly one attempt `[422]`, `error_type = http_error` and `retryable = false`. No countdown, zero orders and zero receipts. Manual retry is disabled. **Interview:** an envelope can be valid even when its payload violates a downstream business schema.


### Test 9 — Post-commit timeout and receiver idempotency

Prove that the receiving application can commit even though the sender times out.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "post_commit_timeout",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-009"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-009",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-009",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set the fault, submit, and **leave the fault active through the second send**. The mode delays the response only when it creates a new confirmation. Open the Events drawer and then check pgAdmin. Reset after the event is delivered.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-009`. Open the matching drawer. Expect intake **202** and an initial timeout with no HTTP status, then a short retry countdown, then **DELIVERED** with `[timeout, 200]`. The receipt already exists when the first send times out. There are two automatic attempts, one order and one saved receipt. Pass if the receipt's `processed_at` is earlier than attempt 1's `finished_at` and remains the only receipt after attempt 2. **Interview:** the stable key and atomic receipt/order commit give duplicate-safe business processing; network delivery can occur more than once.


### Test 10 — Duplicate intake submission

Show that submitting the same `(source, event_key)` twice does not enqueue a second event.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "normal"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-010",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-010",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Reset, submit the exact body twice, and save both response IDs. You can do it after the first delivery. For an optional conflict check, submit the second complete body below after the original is accepted.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-010`. Open the matching drawer. Expect **202** twice with the **same** UUID and eventual **DELIVERED** with one HTTP 200 attempt. The second 202 may show the current status, including `DELIVERED`. The conflicting amount returns **409** and creates no new attempt. No countdown. Database totals for this identity are one event, one attempt, one order and one receipt. **Interview:** intake deduplication and receiver deduplication protect different boundaries.

Optional conflict body for **POST /events**. This reuses the same identity and changes only the amount.

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-010",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-010",
    "amount": 1501,
    "currency": "INR",
    "status": "payment_success"
  }
}
```


### Test 11 — Manual retry and successful recovery

Demonstrate the 30-second automatic delay cap and a controlled manual recovery.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "unavailable",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-011",
  "retry_after": 40
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-011",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-011",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Set the 40-second hold and submit. When the drawer shows **FAILED** after the first 503, reset the receiver to normal. Wait until the displayed hold has passed and refresh the drawer if needed. In the Manual retry section, click **Retry event**, then **Confirm retry**. You can instead use the optional backend Swagger retry request below.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-011`. Open the matching drawer. Expect intake **202**, one automatic 503 with `retry_not_before` about 40 seconds later and no automatic countdown. A retry submitted before that hold ends gets **409**. After the hold, a manual request is accepted with **202** and schedules work immediately. Final state **DELIVERED** with `[503 automatic, 200 manual]`, one order and one receipt. Pass if `manual_retry_count = 1` and attempt 2 has `is_manual = true`. **Interview:** a server-requested wait larger than the automatic cap defers action; it does not allow an early retry.

Optional **Backend Swagger → POST /events/{event_id}/retry → Try it out**. Paste the UUID returned by this test into the path field, then use this exact body. Use either this request or the dashboard button for the successful reservation.

```json
{
  "expected_attempt_count": 1
}
```


### Test 12 — Manual restrictions and the eight-attempt total limit

Verify the six automatic and two manual slots, and exercise ineligible requests.

**Receiver Swagger → POST /demo/fault-mode → Try it out → Execute**

```json
{
  "mode": "unavailable",
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-012"
}
```

**Signed intake CLI → save this JSON and send it**

```json
{
  "source": "placement-demo-1211-v1",
  "event_key": "interview-pay-012",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "EG-1211-V1-012",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

Keep the 503 fault active through all eight attempts. After automatic attempt 6 ends in **FAILED**, manually retry from the drawer. Wait for attempt 7 to end in **FAILED**, then manually retry again. After attempt 8, try the third authenticated Swagger retry body below. Also try the separate 400 test UUID with the one-attempt body if you want to verify permanent-error rejection. Reset only after your checks.

In **EventGuard → Events**, filter source `placement-demo-1211-v1` and search `interview-pay-012`. Open the matching drawer. Expect intake **202**, `[503 × 6 automatic, 503 × 2 manual]`, final **FAILED**, and one event, eight attempts, zero orders and zero receipts. The dashboard disables further retry and the third authenticated request returns **409**. A stale or already-running request also returns 409 to prevent a conflicting reservation. No automatic retry follows a failed manual attempt. A manual request on the terminal 400 also returns **409**. **Interview:** the expected count and PostgreSQL row lock stop conflicting reservations; extra slots are finite.

**Backend Swagger → POST /events/{event_id}/retry → Try it out**. Paste this test's returned UUID into the path field. These are the exact request bodies if you use Swagger in place of either dashboard click. Execute the first after attempt 6, the second after attempt 7, and the last after attempt 8.

```json
{
  "expected_attempt_count": 6
}
```

```json
{
  "expected_attempt_count": 7
}
```

```json
{
  "expected_attempt_count": 8
}
```

For the optional terminal-400 check, put Test 7's UUID in the path field and use:

```json
{
  "expected_attempt_count": 1
}
```


## Verify the records in pgAdmin

Open **Servers → PostgreSQL → Databases → eventguard_dev**, right-click and open **Query Tool**. Each block can run independently. The predicates include the guide's Swagger source, the automated verification sources, and the original event. If you change the sample source prefix for another run, update that filter. To display full timestamp offsets in UTC in the query session, run `SET TIME ZONE 'UTC';`. The dashboard's timezone selector applies independently.

### 1. Event records and saved payloads

```sql
SELECT id, source, event_key, event_type, payload, status,
       attempt_count, manual_retry_count, created_at, updated_at,
       next_attempt_at, retry_not_before, last_error
FROM public.events
WHERE source LIKE 'placement-demo-1211-%'
   OR source LIKE 'placement-verified-%'
   OR source LIKE 'placement-slow-%'
   OR id = '64e1ef93-d209-42b9-9cf3-8845c7b350c5'
ORDER BY created_at DESC;
```

The original row will still show the missing status, one attempt and `FAILED`. While a retry is pending, `next_attempt_at` is populated. With an above-cap Retry-After hold, `retry_not_before` can remain set while `next_attempt_at` is empty. A successful delivery clears both at the event level. Attempt history keeps the previous scheduling evidence.

### 2. Delivery attempts, delay and countdown evidence

```sql
SELECT e.source, e.event_key, a.attempt_no, a.is_manual, a.outcome,
       a.http_status, a.error_type, a.retryable, a.duration_ms,
       a.scheduled_at, a.started_at, a.finished_at, a.next_attempt_at,
       a.retry_not_before, a.metrics_recorded,
       ROUND(EXTRACT(EPOCH FROM (a.next_attempt_at - a.finished_at)), 3)
           AS planned_wait_seconds,
       ROUND(EXTRACT(EPOCH FROM (later.started_at - a.finished_at)), 3)
           AS actual_wait_seconds
FROM public.delivery_attempts AS a
JOIN public.events AS e ON e.id = a.event_id
LEFT JOIN public.delivery_attempts AS later
       ON later.event_id = a.event_id AND later.attempt_no = a.attempt_no + 1
WHERE e.source LIKE 'placement-demo-1211-%'
   OR e.source LIKE 'placement-verified-%'
   OR e.source LIKE 'placement-slow-%'
   OR e.id = '64e1ef93-d209-42b9-9cf3-8845c7b350c5'
ORDER BY e.source, e.event_key, a.attempt_no;
```

Compare each recorded planned wait with the relevant backoff or Retry-After. A retry uses the actual persisted schedule. A worker can start later than the planned time. Timeout is recorded in `error_type` even if `http_status` is NULL.

### 3. Confirmed orders

```sql
SELECT order_id, source, event_key, amount, currency, status
FROM receiver.orders
WHERE source LIKE 'placement-demo-1211-%'
   OR source LIKE 'placement-verified-%'
   OR source LIKE 'placement-slow-%'
   OR (source, event_key) = ('manual_test', 'test-normal-001')
ORDER BY source, event_key;
```

Expect one `CONFIRMED` row per successfully processed payment, even for post-commit timeout and duplicates. The original 422 has no matching order.

### 4. Receipt and saved confirmation

```sql
SELECT source, event_key, event_type, payload_hash, processed_at,
       business_result ->> 'order_id' AS confirmed_order_id,
       business_result ->> 'status' AS saved_status
FROM receiver.processed_events
WHERE source LIKE 'placement-demo-1211-%'
   OR source LIKE 'placement-verified-%'
   OR source LIKE 'placement-slow-%'
   OR (source, event_key) = ('manual_test', 'test-normal-001')
ORDER BY source, event_key;
```

Compare `processed_at` with the first attempt's `finished_at` in Test 9. The saved business response already exists before the worker records its timeout.

### 5. Duplicate prevention, counted separately per identity

```sql
SELECT e.source, e.event_key, e.id, e.status,
       (SELECT COUNT(*) FROM public.events AS intake
        WHERE (intake.source, intake.event_key) = (e.source, e.event_key)) AS intake_rows,
       (SELECT COUNT(*) FROM public.delivery_attempts AS a
        WHERE a.event_id = e.id) AS delivery_attempts,
       (SELECT COUNT(*) FROM receiver.orders AS o
        WHERE (o.source, o.event_key) = (e.source, e.event_key)) AS orders,
       (SELECT COUNT(*) FROM receiver.processed_events AS p
        WHERE (p.source, p.event_key) = (e.source, e.event_key)) AS receipts
FROM public.events AS e
WHERE e.source LIKE 'placement-demo-1211-%'
   OR e.source LIKE 'placement-verified-%'
   OR e.source LIKE 'placement-slow-%'
   OR e.id = '64e1ef93-d209-42b9-9cf3-8845c7b350c5'
ORDER BY e.source, e.event_key;
```

Test 9 should read `1 intake / 2 attempts / 1 order / 1 receipt`. Test 10 should read `1 / 1 / 1 / 1` even after two HTTP submissions. Inspect query 2 to distinguish automatic from manual attempts.

### 6. Metric windows touched by the slow scenario

```sql
SELECT w.id, w.destination, w.window_start, w.window_end, w.revision,
       w.attempt_count, w.error_rate, w.timeout_rate, w.p95_latency_ms,
       w.retry_rate, w.abandoned_count
FROM public.metric_windows AS w
WHERE EXISTS (
    SELECT 1
    FROM public.delivery_attempts AS a
    JOIN public.events AS e ON e.id = a.event_id
    WHERE a.destination = w.destination
      AND a.finished_at >= w.window_start AND a.finished_at < w.window_end
      AND (e.source LIKE 'placement-slow-%'
           OR (e.source LIKE 'placement-demo-1211-%'
               AND e.event_key LIKE 'interview-pay-004-%'))
)
ORDER BY w.window_start DESC;
```

If the six attempts spread across two rows, check whether either row actually reached five observed attempts. To check what else shared a window, run query 2 or use this exact SQL against the latest joined slow window:

```sql
WITH latest_slow AS (
    SELECT a.destination,
           date_trunc('minute', a.finished_at AT TIME ZONE 'UTC')
               AT TIME ZONE 'UTC' AS window_start
    FROM public.delivery_attempts AS a
    JOIN public.events AS e ON e.id = a.event_id
    WHERE a.finished_at IS NOT NULL
      AND (e.source LIKE 'placement-slow-%'
           OR (e.source LIKE 'placement-demo-1211-%'
               AND e.event_key LIKE 'interview-pay-004-%'))
    ORDER BY a.finished_at DESC
    LIMIT 1
)
SELECT e.source, e.event_key, a.outcome, a.attempt_no,
       a.http_status, a.error_type, a.duration_ms, a.finished_at
FROM latest_slow AS w
JOIN public.delivery_attempts AS a
  ON a.destination = w.destination
 AND a.finished_at >= w.window_start
 AND a.finished_at < w.window_start + INTERVAL '1 minute'
JOIN public.events AS e ON e.id = a.event_id
ORDER BY a.finished_at;
```

### 7. Model decisions and persistent alerts

```sql
SELECT w.id AS window_id, w.window_start, w.window_end,
       w.attempt_count, w.revision, s.id AS score_id, s.window_revision,
       s.model_version, s.score, s.threshold, s.is_anomaly, s.scored_at,
       s.evidence, alert.active, alert.first_detected_at, alert.updated_at
FROM public.metric_windows AS w
LEFT JOIN public.anomaly_scores AS s
       ON s.window_id = w.id AND s.window_revision = w.revision
      AND s.model_version = 'if-v2-d98e52d236ac428c'
LEFT JOIN public.anomaly_alerts AS alert ON alert.score_id = s.id
WHERE w.destination = 'http://127.0.0.1:8001/demo/receive'
ORDER BY w.window_start DESC
LIMIT 30;
```

An eligible window with a NULL current score may be waiting for scoring. An anomalous current score should have an active alert. A scored normal window has no active alert for that decision. An older alert may remain in history as inactive.


## Results verified against the actual services

| Check | Observed result |
| --- | --- |
| Original event, read-only inspection | `64e1ef93-d209-42b9-9cf3-8845c7b350c5`, `FAILED`, HTTP 422, 1281 ms, one automatic attempt, zero manual attempts, zero orders, zero receipts. Exact validation error for the persisted payload was missing `status`. |
| Direct live diagnostic | HTTP 422 with `Expected a valid paid order.` using a fresh identity and a correctly generated idempotency header. |
| Corrected intake and delivery | `c25a3521-d40c-4b94-a0e5-c3d5b67fc7b1`, source `placement-verified-2eaacee8d9`, key `valid-2eaacee8d9`, order `VERIFIED-2eaacee8d9`. Accepted with HTTP 202 and `PENDING`, then HTTP 200 and `DELIVERED`. One automatic attempt at 252 ms, zero manual attempts, one confirmed order and one receipt. |
| Slow-success batch | Source `placement-slow-a5efc37f3f24`. Six real HTTP 202 intake responses and six first-attempt HTTP 200 deliveries. Durations were 2098, 2040, 2028, 2030, 2035 and 2032 ms. |
| Slow-success metrics | Window `5ff59b98-8012-41dc-ad0f-97e2847baa56`, 11 Dec 2026 18:13–18:14 UTC (23:43–23:44 IST). Attempt count 6, abandoned count 0, P95 2098 ms, error rate 0%, timeout rate 0%, retry rate 0%. |
| Slow-success model and alert | Score `-0.09094238677658162` against threshold `-0.018367479674222253` on `if-v2-d98e52d236ac428c`. Classified **anomaly**. Active alert/score ID `68dab087-8099-4fc2-9b44-3802f683adf2`, detected 1.415 seconds after the window closed. |
| Cleanup | Receiver reset to normal. Re-read of the original failed event matched the initial snapshot. The fresh verification rows remain available for inspection. |

The 91 targeted Pytest cases passed in 120.07 seconds with one existing Starlette TestClient deprecation warning. The suites exercise intake, receiver faults, receiver idempotency, retry policy and monitoring/manual retry. The fixtures used eventguard_test. All 42 JSON blocks were checked against the application models, including the deliberately invalid payload in Test 8. All eight pgAdmin queries ran successfully in a read-only transaction against eventguard_dev. SQL confirmed one order and one receipt for each of the six slow payments. The remaining Swagger steps above are walkthroughs with expected results from the current implementation and automated tests.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_event_intake.py tests/test_fault_simulator.py tests/test_receiver_idempotency.py tests/test_retry_policy.py tests/test_monitoring_api.py
~~~

### Exact corrected body used in the verification

This identity has already been delivered. Replaying it demonstrates duplicate intake. Use the fresh body in Test 1 for a first-time delivery.

```json
{
  "source": "placement-verified-2eaacee8d9",
  "event_key": "valid-2eaacee8d9",
  "event_type": "payment.succeeded",
  "payload": {
    "order_id": "VERIFIED-2eaacee8d9",
    "amount": 1500,
    "currency": "INR",
    "status": "payment_success"
  }
}
```

## Troubleshooting

| What you see | What to check |
| --- | --- |
| Intake returns 422 immediately | Confirm the three envelope labels are strings and payload is an object. No event is queued for a rejected envelope. |
| Intake returns 202, then Events shows 422 | Inspect receiver payment fields. A missing status, wrong event type, and incorrect direct-delivery idempotency header are separate validation paths. For this incident the stored payload proves the missing status. |
| Fault endpoint missing from Swagger | Start the receiver with `EVENTGUARD_DEMO_FAULTS=1` on `127.0.0.1`. Reload its Swagger tab. |
| Targeted fault never occurs | Check the source and key in both bodies. Check that the worker uses receiver port 8001. Look for an existing event ID reused by intake, or a later fault request that replaced the target. |
| Event stays pending | Check that one worker is running against `eventguard_dev`; read the terminal for claim and database errors. Swagger 202 alone only proves intake. |
| Retry button disabled or retry API returns 409 | Check terminal status, latest failure's retryability, Retry-After hold, expected attempt count and remaining manual slots. Use the latest event drawer or GET before submitting. |
| Nothing appears on Metrics yet | Wait for the minute to close and telemetry to run. Match the stored UTC timestamps or switch the UI to UTC, verify the destination and check window membership. Score and alert evidence may appear a tick later. |
| Old event remains failed after correcting JSON | Submit the corrected body with a fresh event key. Intake preserves the original payload for that identity. |
| No alert for the slow batch | Confirm at least five completed observations share one destination minute. Check P95, the current window revision, the scored model version and the score before classifying the experiment. |

## Interview review

1. **What does HTTP 202 guarantee?** The event is durably accepted or the matching accepted identity already exists. The worker determines delivery separately.
2. **Why can a timeout and a successful order coexist?** The receiver can commit before the HTTP reply arrives. On retry the receiver returns its saved confirmation for the same identity.
3. **How do you prove a retry respected Retry-After?** Show attempt 2's `started_at` at or after the first attempt's `retry_not_before`, and inspect the persisted planned wait.
4. **Why can EventGuard flag a window where every request returned 200?** Latency is one of the model's inputs. Slow delivery can be unusual even when every operation succeeds. Classification does not control retry behavior.

Practice: Run Test 7 and Test 2, then show their timelines and SQL results side by side. Explain why the first has no scheduled attempt and use the timestamps to prove when the second was allowed to retry.

See [Milestone 15](milestone-15.md) for the live dashboard flow, [Milestone 16](milestone-16.md) for controlled reliability experiments, [Milestone 17](milestone-17.md) for Docker status and [the timezone guide](timezone.md) for display conversion. Docker runtime verification remains pending.

## Circuit Breaker verification

Open Overview to check the real destination circuit, then follow [Demo 14](interview-demos/14_circuit_breaker.md) and use its run source in the [pgAdmin SQL](milestone-17d-circuit-breaker.md#read-only-sql-for-pgadmin). Existing Retry-After and backoff timestamps remain visible in the event drawer when the circuit adds a delay. Keep the two-worker and abrupt restart exercises in isolated Docker projects.
