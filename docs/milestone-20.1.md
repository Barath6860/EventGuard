# EventGuard Milestone 20.1 • Local automatic workers

Automatic mode starts one worker and adds or retires helpers as demand changes. Use it when traffic varies. Fixed workers avoid startup delays for predictable bursts.

## Optional mode (four fixed workers are the local default)

Apply Milestone 20 first and use its local database migration. In PowerShell, replace the normal worker command with the following command in the project environment. Start only one supervisor for this queue.

```powershell
python -m backend.worker.worker --autoscale --max-workers 4
```

Choose a maximum between 1 and 4. For an existing local Compose setup use the following from the project root.

```powershell
$env:EVENTGUARD_WORKERS = "1"
$env:EVENTGUARD_AUTOSCALE = "1"
docker compose up -d --build worker
docker compose logs -f worker
```

Set EVENTGUARD_AUTOSCALE to 0, set EVENTGUARD_WORKERS to 4 and recreate the worker to return to fixed mode. The existing manual setting allows 1–8 workers. Automatic scaling is opt-in and disabled in cloud mode. This release adds no paid service and does not change the hosting plan.

## Decisions

The parent checks roughly once a second between deliveries. It samples the first 201 eligible events in PostgreSQL. Future retries and work already claimed are excluded. These are initial tuning values.

| Ready now | Target |
|---|---:|
| 0–50 | 1 |
| 51–100 | 2 |
| 101–200 | 3 |
| 201 or more | 4 |

- When at least two are ready and the oldest is at least two seconds overdue, target at least two within the chosen cap.
- Add one process per check. After 30 seconds of lower demand, ask extra workers to finish their current delivery and exit. Wait five seconds before growing again. Count retiring processes against the cap until they exit.
- At CPU usage of 80% or RAM usage of 85%, or below 256 MiB available, request a return to one worker. Unknown resource readings also block growth. These are sampled triggers. They cannot enforce a hard CPU or memory quota.
- Each local worker uses up to two PostgreSQL connections. Check for at least seven spare slots before growing. Leave room for the receiver and backend. Database errors or limited capacity trigger a return to one worker. The check is a snapshot, not a reservation.
- Pause growth and retire helpers on a struggling circuit or recent HTTP 429, 500, 502, 503 or 504. Keep one worker for the existing retry and circuit recovery logic. Automatic workers space loop starts by at least 40 ms per process. This limits local attempts but cannot guarantee a remote service's quota.
- Wait ten seconds after the last pressure signal before growing again. If a worker fails to start, delay another start for 30 seconds. The parent remains responsible for ML scoring. Normal scale-down is cooperative. An unexpected child exit still stops the group with an error as in fixed mode.

## Local measurements

| Signed webhooks | Workers | Total seconds | Mean queue wait in seconds |
|---:|---|---:|---:|
| 1,000 | Fixed 2 | 27.80 | 10.77 |
| 1,000 | Fixed 4 | 15.29 | 4.35 |
| 1,000 | Fixed 6 | 10.92 | 2.00 |
| 1,000 | Fixed 8 | 10.47 | 1.22 |
| 1,000 | Automatic 1–4 | 18.01 | 6.12 |
| 5,000 | Automatic 1–4 | 76.48 | 22.81 |

Each row recorded one attempt and one matching order per submitted webhook. Five spaced events kept just one worker. The 1,000-event automatic run reached four and returned to one. The extra 35-second idle observation is excluded from the delivery time. See [results and transitions](milestone-20.1-results.json).

The runs used Python 3.12 and PostgreSQL 16.2 on Linux. Each batch used eight local HTTP senders, a real signed intake route and the local receiver. Some tests overlapped on shared hardware. These single runs measure batch completion, not guaranteed capacity or measured RAM savings. Windows, Docker and Northflank were not tested. Pressure thresholds were tested with synthetic readings, without exhausting host resources.

## Repeating tests

Use an isolated, fresh eventguard_test database per command as described in [Milestone 20](milestone-20.md). Keep other workers off that database.

```powershell
python -m pytest -q tests/test_autoscale.py tests/test_worker.py tests/test_queue_wakeup.py tests/test_circuit.py
python -m scripts.benchmark_m20 --count 1000 --workers 4
python -m scripts.benchmark_m20 --count 1000 --autoscale --observe-idle
python -m scripts.benchmark_m20 --count 5000 --autoscale
```

For practice, lower the maximum to two in the local worker command and watch the startup logs. Why exclude future retries? Why wait before retiring workers?

## Test status

All 49 focused tests passed. The full Python suite recorded 226 passes and one failure. The original ML version test expects if-3eed57f24e1005ca and gets if-9ba91a8f84e3b47a, as documented in Milestone 20. No ML code or assertions were changed.
