# Phase 13A — Isolation Forest experiment and interview notes

## What changed

The worker loads one frozen Isolation Forest version in a background thread. It fits the trees from seeded normal windows, then uses a cutoff selected earlier on labeled validation windows. The calibration file holds the feature order, input digests, random seed, model parameters, library versions and cutoff. Matching the file and training digest protects reproducibility. The original generator, model and evaluation still run through the Milestone 12 commands.

At the existing five-second telemetry check, the worker aggregates completed attempts into UTC minutes and scores up to ten eligible windows. Each score stores the features that produced it. PostgreSQL uses the (window ID, model version) pair to prevent duplicate scores, and one alert can reference a given score. A late change to a metric window updates the evidence for that model version and can resolve its alert. Scores and alerts from older versions retain their history. No schema migration is needed.

## Data and calibration

The old split contained 72 normal training windows, 180 validation windows and 180 test windows. On its original test set the forest achieved 82.08% F1 (17 false positives and 21 misses). It flagged 6 of 27 slow successes. The original baseline achieved 99.54% F1 (1 false positive and 0 misses). Maximum offline delays were 300 and 60 seconds respectively.

In the original training data, P95 latency had a median of 244 ms and a maximum of 5073 ms. Twenty-seven windows had zero errors and zero retries. The missed slow successes had zero errors and zero retries and all slow-success windows had P95 from 2716 to 3091 ms. Latency was the most frequently split feature in the original forest (905 splits). Holding the count at 30 and the rates at zero, a P95 probe across 180, 300, 800, 1200, 2500 and 5000 ms never crossed the original cutoff. The baseline's 300 ms cutoff flagged all 27 slow successes. The probe verifies weak sensitivity for that feature combination. The training tail, common zero rates and limited sample are plausible contributors. Split frequency alone cannot establish which factor caused a particular miss.

The new generator draws independent traffic runs with distinct IDs and dates. It uses the worker's aggregation function, a simulated sequential delivery time budget, correlated retries, high-volume healthy traffic, occasional healthy failures and timeouts, and stronger and subtler fault cases. Retries are approximated rather than simulated with a real queue. Validation and test each contain 32 independent runs and 384 windows. Each has 192 normal windows and 48 of each of four anomaly categories. Fault runs start with four normal windows. The fixed seed is 20261211.

Candidates used 250, 500 or 1000 normal windows. The four layouts were 64 trees / 128 samples / all features, 128 / 256 / all, 128 / 128 / 80%, and 192 / 256 / 80%. The actual per-tree sample count is bounded by training size. Identity and log1p on P95 were tested with seeds 42, 101 and 211 for 72 total fits. For each seed the validation cutoff maximized F1, using fewer false positives to break ties. Families were ranked by mean validation F1, then fewer false positives, fewer trees and fewer training windows. Deployment seed 42 was fixed in advance.

Best mean validation F1 for identity was 91.108%, 92.671% and 92.953% for the three sizes. Best for log1p was 88.959%, 90.198% and 90.971%. The chosen family used 1000 windows, 128 trees, 256 samples per tree, all five eligible features at every tree and identity preprocessing. The three seed F1 values were 92.68%, 93.56% and 92.61%, a 0.95 percentage-point spread. The seed 42 cutoff moved from -0.03911712719232241 to -0.018367479674222253. Calibrating the baseline on that same validation split selected P95 ≥ 650 ms, error rate ≥ 10%, or timeout rate ≥ 30%. The historical thresholds were 300 ms, 30% and 30%.

To reproduce using the existing virtual environment, run:

~~~powershell
.\.venv\Scripts\python.exe -m backend.ml.optimization select --selection datasets/generated/optimization/reproduction.json
.\.venv\Scripts\python.exe -m backend.ml.optimization evaluate --selection datasets/generated/optimization/reproduction.json
~~~

The commands write validation.json and held_out.json under datasets/generated/optimization. A new selection uses a new path. Keep the tracked frozen values for the current deployment. Older evaluations remain reproducible under backend.ml.evaluate.

## Trees, score and classification

A tree chooses a random feature and a split value between the current node's minimum and maximum. A window follows branches based on its five values. Unusual windows often reach small leaves in fewer splits. If a leaf holds several training observations, the corrected path length includes the expected additional search length for that leaf size. Averaging over trees reduces dependence on one random split. The original anomaly score is s(x,n) = 2^(-E[h(x)]/c(n)), where E[h(x)] is mean corrected path length, and c(n) = 2H(n-1) - 2(n-1)/n for n > 2, with c(2) = 1 and c(1) = 0. H(k) is the k-th harmonic number. Shorter paths yield larger original scores. [Liu, Ting and Zhou paper](https://feitonyliu.wordpress.com/wp-content/uploads/2009/07/liu-iforest.pdf)

Scikit-learn reports the opposite direction for score_samples and subtracts offset_ to return decision_function. The auto offset is -0.5. EventGuard classifies a window as abnormal when decision_function is at or below its version's validation cutoff. Changing training data or model parameters changes tree paths and can move the useful cutoff. [Scikit-learn IsolationForest reference](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)

The five features are ordered as observed count, failed / observed, timed out / observed, nearest-rank P95 of observed durations, and attempts numbered 2 or higher / observed. A timeout is both a failure and a timeout. With 30 attempts, six failures including three timeouts, and three retry attempts, the rates are 20%, 10% and 10%. P95 is the 29th value after sorting the 30 durations. An abandoned attempt has no observed result and is counted separately. Windows with fewer than five observed attempts are skipped. See the roadmap for the measured live score example.

## Manual exercise with local demo services

Use three PowerShell terminals from the EventGuard folder. The web apps and worker use the existing development database.

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
~~~

~~~powershell
$env:EVENTGUARD_DEMO_FAULTS = '1'
.\.venv\Scripts\python.exe -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001
~~~

~~~powershell
.\.venv\Scripts\python.exe -m backend.worker.worker
~~~

Send four batches in separate UTC minutes. Start just after a minute boundary. Each batch should have at least five completed attempts. For each event, configure its targeted fault, submit it, and leave that setting active until the intended first attempt occurs (or until the receiver confirms it in slow mode). Use unique payment and order identities.

| Case | Fault mode | Expected evidence |
| --- | --- | --- |
| Normal | normal | Five or more successes with low latency and zero failures and timeouts. |
| Slow success | slow | Successful responses around two seconds, elevated P95 and no failed responses. |
| Failure spike | bad_request | HTTP 400 and a higher error rate. No retry for those attempts. |
| Timeout spike | timeout | The worker records a client timeout, which raises error and timeout rates. Retries can change the following minute. |
| Combined | Mix slow successes with bad_request or timeout for other keys in the same minute | Several metrics move together. |

In Swagger, use http://127.0.0.1:8001/docs for POST /demo/fault-mode and http://127.0.0.1:8000/docs for POST /events. In Postman, use the same two POST paths as raw JSON requests with Content-Type application/json. The receiver fault applies only to the provided payment source and event key. For normal mode send only {"mode":"normal"}. For a targeted fault send {"mode":"slow","source":"payment-demo","event_key":"m13a-slow-01"} and an event matching the source and key. Intake responds with HTTP 202 and an event ID. The order payload uses order_id, amount, currency and status. For example, in PowerShell:

~~~powershell
$headers = @{ ContentType = 'application/json' }
$key = 'm13a-' + [guid]::NewGuid().ToString('N')
$fault = @{ mode = 'slow'; source = 'payment-demo'; event_key = $key }
$event = @{
  source = 'payment-demo'; event_key = $key; event_type = 'payment.succeeded'
  payload = @{ order_id = $key; amount = 2000; currency = 'INR'; status = 'payment_success' }
}
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8001/demo/fault-mode -ContentType $headers.ContentType -Body ($fault | ConvertTo-Json)
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/events -ContentType $headers.ContentType -Body ($event | ConvertTo-Json)
~~~

After a minute closes and telemetry runs, inspect pgAdmin's Query Tool on eventguard_dev. A classification depends on the complete minute and may differ between otherwise similar batches. Restart the worker and repeat the SELECT to check row identity and first detection time. Reset the fault to normal after the last intended attempt.

~~~sql
SELECT w.window_start AT TIME ZONE 'UTC' AS utc_minute,
       w.attempt_count, w.error_rate, w.timeout_rate, w.p95_latency_ms, w.retry_rate,
       w.abandoned_count, w.revision, s.id AS score_id, s.model_version,
       s.score, s.threshold, s.is_anomaly, s.evidence, a.active, a.first_detected_at
FROM public.metric_windows w
LEFT JOIN public.anomaly_scores s
  ON s.window_id = w.id AND s.window_revision = w.revision
LEFT JOIN public.anomaly_alerts a ON a.score_id = s.id
WHERE w.destination = 'http://127.0.0.1:8001/demo/receive'
ORDER BY w.window_start DESC, s.model_version
LIMIT 30;
~~~

## Interview check

- **Why was fitting unsupervised when calibration used labels?** The trees only saw normal features. Validation labels selected how to turn a continuous score into an alert.
- **Why did we evaluate the baseline twice?** Historical cutoffs make prior results reproducible. Recalibrating fixed rules on the same fresh validation data gives both methods a comparable opportunity to adapt.
- **Why can two models score the same window differently?** Different training data and random splits produce different path lengths. The model version identifies which cutoff and trees produced each result.
- **What does a delayed detection measure?** The gap from the first abnormal minute's start to the first flagged abnormal minute's close. A detector that flags the first minute has a 60-second offline delay. Live polling and backlog add time. Missed runs are counted separately.
- **Does a high P95 prove that the server is broken?** It indicates slow observations in that minute. Root-cause analysis requires other evidence.

Practice by inspecting one normal window and one flagged slow window. From their recorded SQL evidence, explain the numerator and denominator for each rate, calculate the P95 rank, and compare each score with its own version's cutoff. Restart the worker and check that the score ID and first detection timestamp stay stable.
