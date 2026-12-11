# Phase 13B Part 1 — Live Isolation Forest calibration

This experiment follows the completed [Phase 13A live verification](milestone-13a-live.md). In that run all four healthy demo windows were flagged even though each payment delivered without retries. The guarded change in this part is confined to the anomaly model.

## Measure the delivery path

From EventGuard PowerShell, with its usual local services already running:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.profile_local_delivery
~~~

The probe uses a previously confirmed demo payment and its stable key for duplicate HTTP reads. Eight probes per group measured a fresh asynchronous HTTPX client and a replay POST, a reused-client replay POST, and loopback TCP connect. Eight additional warm database probes ran the first-confirmation statements using unique synthetic values and rolled back each transaction. These probes produce no delivery history or training windows. The database measurement covers statement execution and rollback. It does not measure a durable commit.

| Segment | Median |
| --- | ---: |
| Fresh HTTPX client construction | 336.947 ms |
| Replay POST after fresh client construction | 21.546 ms |
| Replay POST with reused client | 14.849 ms |
| Loopback TCP connect | 0.743 ms |
| Warm first-confirmation SQL and rollback | 5.100 ms |

Creating the HTTP client per delivery is a substantial, avoidable part of the measured path. The observed SQL and loopback connection measurements are far smaller in this probe. The probe cannot attribute every millisecond of worker-path P95 or establish cold commit cost. For 29 new high-volume successes, the median worker-observed time was 731.0 ms, the median from attempt start to the receiver transaction start was 718.4 ms, and the median from that transaction start to the recorded finish was 22.5 ms. These intervals have different boundaries from the worker timer, and their medians are not additive. The worker reports end-to-end delivery observation time, so it includes the client cost. The lab normal label admits successfully recovered low error-rate windows and a P95 up to 1.5 seconds for this existing workflow. Intentional two-second receiver delays are evaluated as slow-success anomalies. The label is a local experiment rule and an independent check on scripted controls. It does not become a rule in the live Isolation Forest. A production service budget would require different evidence.

## Collect and isolate data

~~~powershell
.\.venv\Scripts\python.exe -m scripts.collect_live_calibration --directory datasets/generated/live-calibration/run-01 --splits train validation test
.\.venv\Scripts\python.exe -m backend.ml.live_calibration select --directory datasets/generated/live-calibration/run-01
.\.venv\Scripts\python.exe -m backend.ml.live_calibration evaluate --directory datasets/generated/live-calibration/run-01
~~~

Use a new directory for a repeat. Run selection after train.json and validation.json finish. Holdout evaluation is a separate command and refuses to overwrite a previous report. The selection function only reads training and validation. The collector writes test.json separately. Each run uses a new payment source with new event keys and order IDs, an idle 60-second UTC window, local HTTP, the real delivery worker and aggregate rows written by EventGuard. No previous false-positive window enters the selected model or either holdout. The acceptance checks require at least five observed attempts, no traffic from another run in that window, and the expected first-attempt fault for each targeted event. Live training windows have only controlled normal scenarios. One recovered HTTP 503 in a medium or high traffic window exercises acceptable transient errors and retries. See the [Phase 13A live guide](milestone-13a-live.md) for request bodies and pgAdmin queries reused by the collector.

The live-only fit and three synthetic-plus-live mixes use a bounded search over training size, tree count, samples per tree and raw versus log-transformed latency. Repeating a live feature row is a way to give local data weight in a mixed training matrix. It does not create an extra independent observation. All candidates use the five established metrics. Thresholds are selected with separate live and synthetic validation groups, equally weighted by domain. The selection prioritizes retaining live fault and slow-success recall, permits at most one fewer detected synthetic slow-success window, and allows up to four percentage points of synthetic validation F1 loss. Among qualifying cutoffs it maximizes average F1 and breaks ties with fewer live false positives. Fixed rules are independently calibrated on both validation groups with the same domain weights.

Deployment requires the frozen winner to improve live F1 and reduce live false positives, retain Phase 13A live recall and slow-success detection, stay within two F1 points of Phase 13A on a fresh synthetic holdout, and lose at most one synthetic slow-success detection. The synthetic holdout uses independent seeded run names that the earlier experiments and threshold calibration never open.

## Interview prompts

- **Why did HTTP 200 alone fail as a normal label?** It proves the receiver accepted the operation. The response can still be too slow. The experiment uses a controlled receiver mode, latency evidence, and attempt history.
- **What is distribution shift?** Real inputs can occupy different ranges or combinations from training inputs. Here low attempt counts and client-influenced latency were both underrepresented by synthetic normal traffic.
- **Why put live runs in three groups?** Training builds trees, validation chooses a threshold, and the holdout measures the chosen policy on independent traffic. If one run appears in multiple groups, the metric can exaggerate generalization.
- **Why is the fixed-rule comparison still useful?** It can show whether training a forest improves practical detection relative to a simpler policy under the same conditions.

## Frozen candidate and validation diagnostics

The six live training windows had 6, 15, 29, 9, 19 and 35 observed attempts. P95 values were 794, 795, 762, 776, 793 and 780 ms. The 19- and 35-attempt windows included one HTTP 503 and a successful retry each. All training events were eventually delivered and no training attempt timed out.

| Best member of each training family | Training rows | Live validation F1 | Synthetic validation F1 | Synthetic slow successes detected |
| --- | ---: | ---: | ---: | ---: |
| Live only | 6 | 72.73% | 66.67% | 48/48 |
| 250 synthetic + six live ×12 | 322 | 85.71% | 84.37% | 0/48 |
| 500 synthetic + six live ×24 | 644 | 85.71% | 84.71% | 0/48 |
| 1,000 synthetic + six live ×24 | 1,144 | 100.00% | 83.87% | 0/48 |

None of the 22 unique validation fits passed all selection guards. The exploratory comparison candidate uses 64 trees, 64 samples per tree, all five features, raw latency and seed 42. Its cutoff is -0.07979554929737498 and its version is if-v3-bc765b03f68bd9db. The cutoff retained every live validation fault and cleared all three live validation normal alerts. The Phase 13A version had 72.73% live validation F1 and 92.68% synthetic validation F1, with 46/48 synthetic slow successes detected. The candidate cutoff and feature matrix are archived in [the frozen candidate](milestone-13b-candidate.json).

As a separate sensitivity check, this same frozen candidate would need a cutoff of +0.011892184176951204 to detect 45 synthetic slow-success validation windows. At that cutoff it again flags all three normal live validation runs and creates 77 synthetic false positives. The synthetic slow-success validation P95 spans 586–3,006 ms and attempt counts span 27–118. Their low-latency end overlaps the healthy live measurements. Both the population shift and the threshold trade-off are measurable. This analysis used validation only and did not change the frozen candidate or its cutoff.

## Final independent results

Twenty live runs submitted 280 payments and recorded 297 attempts. Training was six runs (111 payments, 113 attempts). There were seven validation runs (78 payments, 85 attempts) and seven held-out runs (91 payments, 99 attempts). Each normal volume and anomaly category had a distinct live validation run and a distinct held-out run. The original false-positive demo rows were kept as historical evidence and excluded from these datasets.

The four methods shared each holdout. Historical Isolation Forest thresholds were -0.03911712719232241 (if-3eed57f24e1005ca) and -0.018367479674222253 (if-v2-d98e52d236ac428c). The recalibrated baseline independently chose P95 ≥ 1000 ms, error rate ≥ 10% or timeout rate ≥ 5%. It is an evaluation mechanism.

| Holdout / method | Accuracy | Precision | Recall | F1 | FPR | Confusion matrix [[TN,FP],[FN,TP]] | Slow success | Delay median / max | Fit / score (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- | --- |
| Live / original | 100% | 100% | 100% | 100% | 0% | [[3,0],[0,4]] | 1/1 | 60 / 60 s | 305.72 / 15.82 |
| Live / Phase 13A | 57.14% | 57.14% | 100% | 72.73% | 100% | [[0,3],[0,4]] | 1/1 | 60 / 60 s | 597.52 / 20.07 |
| Live / candidate | 85.71% | 100% | 75.00% | 85.71% | 0% | [[3,0],[1,3]] | 0/1 | 60 / 60 s | 412.73 / 9.61 |
| Live / recalibrated rules | 100% | 100% | 100% | 100% | 0% | [[3,0],[0,4]] | 1/1 | 60 / 60 s | 0 / 0.111 |
| Synthetic / original | 75.52% | 76.06% | 74.48% | 75.26% | 23.44% | [[147,45],[49,143]] | 0/48 | 60 / 120 s | 305.72 / 20.90 |
| Synthetic / Phase 13A | 94.01% | 89.67% | 99.48% | 94.32% | 11.46% | [[170,22],[1,191]] | 47/48 | 60 / 60 s | 597.52 / 27.48 |
| Synthetic / candidate | 85.42% | 96.58% | 73.44% | 83.43% | 2.60% | [[187,5],[51,141]] | 0/48 | 60 / 120 s | 412.73 / 11.64 |
| Synthetic / recalibrated rules | 95.05% | 96.76% | 93.23% | 94.96% | 3.12% | [[186,6],[13,179]] | 40/48 | 60 / 120 s | 0 / 0.089 |

Fit time includes rebuilding the frozen feature matrix and fitting once. Rule calibration is separate from inference, and the rules require no fit. Offline delay covers detected runs and ends at the first flagged closed window. Candidate live missed one of four fault runs. On synthetic data the original and candidate missed six of 24 fault runs each. Phase 13A and recalibrated rules detected all 24 runs, which can coexist with missed individual windows. The actual stored Phase 13A score for a detected live fault appeared a median 59.46 seconds after its first intake request, with a maximum of 61.77 seconds.

### Live verification at window level

The Phase 13A column is the actual persisted decision and alert for the window. Every row had an active Phase 13A alert. The candidate column is scored offline against locally produced real-API metrics. It writes no alerts. All windows used the same respective thresholds above. The dates are 10 December UTC and 11 December IST.

| Split and UTC | Scenario | Attempts | Error / timeout | P95 ms | Retry | Expected | Phase 13A score and result | Candidate score and result |
| --- | --- | ---: | --- | ---: | ---: | --- | --- | --- |
| Validation 20:26 | Normal low | 7 | 0% / 0% | 745 | 0% | Normal | −0.074362 FP | −0.045115 TN |
| Validation 20:27 | Normal medium, recovered 503 | 17 | 5.88% / 0% | 742 | 5.88% | Normal | −0.100115 FP | −0.065459 TN |
| Validation 20:28 | Normal high | 32 | 0% / 0% | 811 | 0% | Normal | −0.027975 FP | −0.001191 TN |
| Validation 20:29 | Slow successful | 6 | 0% / 0% | 2771 | 0% | Anomaly | −0.109334 TP | −0.079796 TP |
| Validation 20:30 | HTTP 400 | 7 | 100% / 0% | 755 | 0% | Anomaly | −0.172148 TP | −0.148295 TP |
| Validation 20:31 | Timeout | 8 | 50% / 50% | 5754 | 50% | Anomaly | −0.326719 TP | −0.259071 TP |
| Validation 20:32 | Combined | 8 | 50% / 25% | 5724 | 25% | Anomaly | −0.326719 TP | −0.259071 TP |
| Holdout 20:33 | Normal medium | 20 | 0% / 0% | 816 | 0% | Normal | −0.074362 FP | −0.018100 TN |
| Holdout 20:34 | Slow successful | 7 | 0% / 0% | 2748 | 0% | Anomaly | −0.108368 TP | −0.078956 FN |
| Holdout 20:35 | Normal low | 8 | 0% / 0% | 786 | 0% | Normal | −0.074362 FP | −0.045052 TN |
| Holdout 20:36 | Timeout | 10 | 50% / 50% | 5730 | 50% | Anomaly | −0.326719 TP | −0.257744 TP |
| Holdout 20:37 | Normal high, recovered 503 | 38 | 2.63% / 0% | 761 | 2.63% | Normal | −0.033735 FP | −0.004404 TN |
| Holdout 20:38 | HTTP 400 | 8 | 100% / 0% | 756 | 0% | Anomaly | −0.172148 TP | −0.136807 TP |
| Holdout 20:39 | Combined | 8 | 50% / 25% | 5750 | 25% | Anomaly | −0.326719 TP | −0.259071 TP |

On the fresh live holdout, the candidate eliminated three false positives and raised F1 by 12.99 points versus Phase 13A. Recall fell by 25 points. It missed the genuinely slow seven-attempt window by 0.000840 decision-score units. Both slow runs delivered entirely over HTTP 200, and the model has a real sensitivity limit around the frozen threshold. A small score gap is no basis for recalibrating on the holdout. On the new synthetic holdout the candidate lost 10.89 F1 points and all 47 slow successes that Phase 13A detected. It trailed recalibrated rules by 14.29 F1 points live and 11.53 points synthetic, outside the two-point band in both domains. The original model also scored 100% on seven live windows, but its synthetic recall was 74.48% and it detected no synthetic slow successes, so this small live result does not justify switching to it.

**Deployment decision.** Keep Phase 13A in the worker. The live false-positive limitation remains in the deployed model. The experiment shows that this calibration can separate the sampled normal traffic, including low-volume normal traffic, while still missing healthy-looking slow responses. A useful future experiment would expand representative normal and subtle slow cases under more than one local load condition and measure the client lifecycle overhead separately. The current feature contract, telemetry cadence, retry behavior and existing database history were preserved. No schema migration was required.

The raw local run directory is datasets/generated/live-calibration/run-01. It includes train.json, validation.json, test.json, selection.json, validation_experiment.json and evaluation.json. The JSON traces preserve HTTP request bodies, receiver modes, timestamps and attempt histories. The receiver was reset by the collector after the run. For a practice task, find the slow holdout window at 20:34 UTC in pgAdmin, compare its actual persisted score with its candidate score above, and explain why the validation threshold remains fixed after a false negative.

## Regression and persistence check

The complete command .venv/Scripts/python.exe -m pytest -q passed 135 tests in 124.12 seconds. Pytest reported one Starlette test-client deprecation warning. The development schema stayed at 0007_manual_retry. Of 280 new payments, 261 delivered with 261 receiver receipts and 261 confirmed orders. PostgreSQL contained 20 scores for the 20 new windows under Phase 13A. Worker startup resolves to Phase 13A with its original threshold. The candidate has no stored scores or alerts.
