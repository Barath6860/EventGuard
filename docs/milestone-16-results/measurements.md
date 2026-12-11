# Milestone 16 measurement tables

## Normal traffic and resource use

| Workload | Accepted | Delivered | Attempts | Intake median / P95 ms | HTTP median / P95 ms | Queue median / P95 ms | End-to-end median / P95 ms | Accept / complete per s | Worker per s | Peak sampled outstanding |
|---|---:|---:|---:|---|---|---|---|---|---:|---:|
| normal_low (01) | 6 | 6 | 6 | 5.32 / 17.55 | 16.50 / 26 | 69.52 / 137.75 | 94.30 / 158.55 | 96.88 / 31.50 | 35.20 | 4 |
| normal_medium (03) | 20 | 20 | 20 | 24.48 / 166.47 | 67.00 / 182 | 810.40 / 1463.75 | 887.38 / 1516.67 | 20.40 / 8.76 | 9.58 | 16 |
| normal_high (05) | 40 | 40 | 40 | 83.13 / 186.03 | 17.50 / 44 | 1225.82 / 1692.61 | 1265.53 / 1731.15 | 62.70 / 17.47 | 29.70 | 40 |
| normal_low (08) | 6 | 6 | 6 | 6.69 / 22.03 | 17.00 / 46 | 297.39 / 348.59 | 315.45 / 369.53 | 63.15 / 14.77 | 31.68 | 6 |
| normal_medium (10) | 20 | 20 | 20 | 36.85 / 425.55 | 65.00 / 268 | 1237.17 / 2183.39 | 1399.87 / 2221.87 | 24.68 / 7.40 | 8.22 | 18 |
| normal_high (12) | 40 | 40 | 40 | 78.38 / 158.84 | 19.00 / 26 | 1142.86 / 1494.13 | 1164.67 / 1518.04 | 62.61 / 18.38 | 29.81 | 40 |

CPU is process CPU time used over the sampling period. Working set is sampled physical memory, not peak allocation.
The PostgreSQL row describes the tracked listener process only.

| Process | Samples | CPU seconds Δ | Median working set MiB | Max sampled working set MiB |
|---|---:|---:|---:|---:|
| intake | 377 | 2.250 | 27.18 | 60.16 |
| postgres | 377 | Unavailable | 3.46 | 3.47 |
| receiver | 377 | 1.156 | 24.95 | 26.48 |
| vite | 377 | 0.578 | 16.57 | 55.85 |
| worker | 377 | 4.328 | 38.32 | 39.83 |

## Live metric windows (UTC)

| Scenario | Window UTC | Attempts | Error % | Timeout % | P95 ms | Retry % | Score | Threshold | Expected | Forest | Baseline | Active | Detected UTC | Close→alert s | Onset→alert s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---:|---:|
| normal_low | 15:36:00 | 6 | 0.00 | 0.00 | 26 | 0.00 | -0.005206 | -0.018367 | Normal | Normal | Normal | — | — | — | — |
| slow | 15:37:00 | 6 | 0.00 | 0.00 | 2132 | 0.00 | -0.094056 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:38:02.467 | 2.47 | 61.25 |
| normal_medium | 15:38:00 | 20 | 0.00 | 0.00 | 182 | 0.00 | 0.027988 | -0.018367 | Normal | Normal | Normal | — | — | — | — |
| timeout | 15:39:00 | 10 | 50.00 | 50.00 | 5197 | 50.00 | -0.325410 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:40:02.394 | 2.39 | 61.24 |
| normal_high | 15:40:00 | 40 | 0.00 | 0.00 | 44 | 0.00 | 0.061816 | -0.018367 | Normal | Normal | Normal | — | — | — | — |
| http400 | 15:41:00 | 7 | 100.00 | 0.00 | 36 | 0.00 | -0.163796 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:42:00.859 | 0.86 | 59.77 |
| combined | 15:42:00 | 8 | 50.00 | 25.00 | 5042 | 25.00 | -0.324537 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:43:02.688 | 2.69 | 61.49 |
| normal_low | 15:43:00 | 6 | 0.00 | 0.00 | 46 | 0.00 | -0.005206 | -0.018367 | Normal | Normal | Normal | — | — | — | — |
| slow | 15:44:00 | 6 | 0.00 | 0.00 | 2090 | 0.00 | -0.090942 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:45:02.021 | 2.02 | 60.70 |
| normal_medium | 15:45:00 | 20 | 0.00 | 0.00 | 268 | 0.00 | 0.038798 | -0.018367 | Normal | Normal | Normal | — | — | — | — |
| timeout | 15:46:00 | 10 | 50.00 | 50.00 | 5024 | 50.00 | -0.324537 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:47:02.152 | 2.15 | 60.89 |
| normal_high | 15:47:00 | 40 | 0.00 | 0.00 | 26 | 0.00 | 0.061816 | -0.018367 | Normal | Normal | Normal | — | — | — | — |
| http400 | 15:48:00 | 7 | 100.00 | 0.00 | 23 | 0.00 | -0.163796 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:49:04.254 | 4.25 | 63.05 |
| combined | 15:49:00 | 8 | 50.00 | 25.00 | 5079 | 25.00 | -0.324537 | -0.018367 | Anomaly | Anomaly | Anomaly | True | 15:50:02.558 | 2.56 | 61.35 |
| sparse_control | 15:50:00 | 3 | 0.00 | 0.00 | — | 0.00 | — | — | Normal | Unscored | Unscored | — | — | — | — |

## Detector performance

| Detector | TP | TN | FP | FN | Accuracy | Precision | Recall | F1 | FPR | Slow success detected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Isolation Forest | 8 | 6 | 0 | 0 | 100.00% | 100.00% | 100.00% | 100.00% | 0.00% | 2/2 |
| Fixed thresholds | 8 | 6 | 0 | 0 | 100.00% | 100.00% | 100.00% | 100.00% | 0.00% | 2/2 |

## Persistent HTTP 503 retry timing

| After attempt | Nominal s | Due interval s | Jitter plus storage offset s | Actual start interval s | Pickup lateness s |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 1.051 | 0.051 | 1.156 | 0.105 |
| 2 | 2 | 2.285 | 0.285 | 3.065 | 0.780 |
| 3 | 4 | 4.187 | 0.187 | 5.057 | 0.870 |
| 4 | 8 | 9.593 | 1.593 | 10.091 | 0.498 |
| 5 | 16 | 16.423 | 0.423 | 17.214 | 0.792 |

## HTTP client pooling

| Client mode | Requests | Clients created | Setup median ms | Cold median ms | Delivery median ms | P95 ms | Warm median ms | Serial requests/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fresh | 16 | 16 | 1220.44 | 1164.95 | 416.23 | 4480.36 | 353.34 | 0.76 |
| pooled | 16 | 2 | 1187.30 | 1241.86 | 36.16 | 1655.45 | 35.31 | 5.24 |
