# Milestone 17 — Local Docker setup

Project: **EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**.

## Baseline and scope

Milestone 16 was audited and committed locally as 2d44674. Its raw evidence and earlier experiments remain under the existing documentation. This milestone adds a local Linux-container option. The native Windows workflow is still documented in [Milestone 15](milestone-15.md).

## Docker fundamentals

| Concept | EventGuard example |
| --- | --- |
| Docker and Docker Engine | Docker packages and runs the application. The Engine is the background service that builds images and starts containers. |
| Docker Desktop | On Windows it provides Docker Engine, CLI and Compose, using WSL 2 to run Linux containers. |
| Image | The packaged filesystem, dependencies and startup metadata. EventGuard has a shared Python image and a separate frontend image. |
| Container | A running instance of an image. The worker and receiver run different Python modules from the same image. |
| Dockerfile and base image | A Dockerfile lists the build instructions. The Python Dockerfile starts from an image that already has Python and Debian. |
| Layers and build | File and package changes contribute layers. Docker can reuse the dependency layer when only application source changes. A build assembles or updates an image from the recipe. |
| Compose | The YAML configuration gives each service its command, private network, secret files, startup dependencies and restart behavior. |
| Network and port mapping | Docker DNS resolves services by name. The worker connects to receiver:8001. A port mapping makes the frontend container's internal 8080 reachable through host port 8080. |
| Named volume and bind mount | The PostgreSQL volume belongs to the Compose project and survives container replacement. A bind mount points at a particular host file or directory, such as a generated local secret. |
| Environment variable | A runtime setting such as the receiver's demo switch. File-backed secrets hold the actual password and signing material. |
| Health check | A periodic readiness or liveness probe. PostgreSQL passes pg_isready before the migration job is allowed to run. |
| Multi-stage build | Node runs npm ci and builds React. The final Nginx image contains the compiled files and the proxy config. |
| Container registry | A place Docker downloads base images from, such as Docker Hub. EventGuard builds its own images locally. |
| Container versus virtual machine | A VM has a guest operating system kernel. Linux containers share the Linux kernel provided by WSL 2 on this host. |
| Docker versus cloud deployment | Docker runs EventGuard on this machine. Hosting it on an internet-accessible service is a separate deployment decision. |

Separate containers let you restart one service, observe its logs, and use a different process start command without coupling all lifecycles. With docker compose up --build, Compose reads the settings, pulls any needed base images, builds the two application images, creates the named volume and networks, starts PostgreSQL, waits for readiness and Alembic, then starts the APIs, worker and frontend. Stopping the stack does not reset the volume.

## Windows prerequisites and installation

Local inspection found Windows 11 Home x64 build 26200, WSL 2.6.3, a working Ubuntu WSL 2 distribution on kernel 6.6.87.2, an active Windows hypervisor, around 15.4 GiB RAM, and about 326 GiB free on C. Some CIM CPU virtualization fields reported False while the Windows hypervisor was active and Ubuntu booted in WSL 2. That discrepancy does not establish that firmware virtualization is off. Docker Desktop was absent from its standard install path. PowerShell and Ubuntu had no Docker CLI, and Ubuntu had no Docker daemon socket. The container/image inventory and Docker server could therefore not be confirmed. Windows PostgreSQL 18.3 was using 5432, and the native frontend and APIs used 5173, 8000 and 8001. The default 8080 was free.

1. Download the x86-64 Windows installer from the [official Docker Desktop installation guide](https://docs.docker.com/desktop/setup/install/windows-install/).
2. Start the installer yourself and select the WSL 2 backend with Linux containers. Use the per-user option if offered and suitable. If Windows requests UAC or component changes, approve them only if you want to install Docker. Restart only if the installer requests it.
3. Open Docker Desktop and wait for the engine to start. If it reports WSL or virtualization problems, check Task Manager → Performance → CPU and follow the official installation guide. Update WSL with wsl --update if Docker reports that the installed WSL is too old.
4. Open a new PowerShell window and check that Docker shows a Linux Server, along with the CLI and Compose version.

~~~powershell
docker --version
docker compose version
docker version
docker info
wsl --status
wsl --version
docker ps -a
docker images
~~~

The host's Docker Desktop installation, Windows features, firmware, services and WSL package configuration were left untouched.

## Architecture and configuration

~~~mermaid
flowchart LR
  Browser["Browser and synthetic payment source"]
  Edge["Nginx / React · 8080"]
  API["FastAPI · 8000"]
  Worker["Delivery worker and Isolation Forest"]
  Receiver["Receiver · 8001"]
  Migrate["One-time Alembic job"]
  DB[("PostgreSQL · 5432")]
  Volume["Named postgres_data volume"]
  Browser -->|"127.0.0.1:8080"| Edge
  Edge -->|"private Docker network"| API
  API --> DB
  Worker --> DB
  Worker -->|"HTTP webhook"| Receiver
  Receiver --> DB
  Migrate --> DB
  DB --- Volume
~~~

Only Nginx publishes a host port. The others use an internal Compose network. Their internal port numbers can match the native Windows ports because each container has its own namespace and the services are not published. The receiver's container identity is http://receiver:8001/demo/receive. The worker stores that exact destination, and the React build queries its metric windows. The native Vite build and worker still default to http://127.0.0.1:8001/demo/receive.

| Service | Purpose |
| --- | --- |
| postgres | PostgreSQL 18 in eventguard_docker. Its named volume mounts the official PostgreSQL 18 parent data directory /var/lib/postgresql. |
| migrate | Runs the existing alembic upgrade head once. A nonzero exit blocks the application services. |
| backend | Handles machine intake, dashboard auth, protected monitoring and manual retry. |
| receiver | Confirms payments and commits the receipt and business effect together. Its fault control is optional and remains private. |
| worker | Claims due events, delivers via its reusable HTTP client, aggregates windows and loads the approved detector. SIGINT lets the existing worker shutdown path close the HTTP pool. |
| frontend | Serves the production React assets and proxies same-origin API calls. |

The common Python image uses Python 3.13.14, Debian Bookworm, pinned runtime dependencies and an unprivileged user. The frontend image uses Node 24.13.0 in the build stage and upstream unprivileged Nginx in the runtime stage. Health checks gate startup. The worker probe checks liveness of the expected process. Check the model-ready log separately to confirm Isolation Forest initialization. PostgreSQL gates the migration job on TCP readiness to avoid racing its initialization, and successful Alembic exit gates backend, receiver and worker.

The worker uses the existing frozen configuration and deterministic training inputs from the repository. It reconstructs the selected estimator on startup the same way as the native workflow. The pinned scikit-learn and NumPy versions match the artifact metadata and the loader verifies the frozen configuration and training fingerprint. No replacement model is downloaded, and no threshold or training inputs were changed. The expected metadata is if-v2-d98e52d236ac428c, 1,000 windows, 128 trees, 256 samples per tree, five features and -0.018367479674222253. The existing 60-second windows, roughly five-second telemetry checks and five-attempt eligibility rule still apply.

## Secrets, auth and ports

From the repository root, create separate Docker credentials. The script uses Python's standard library and creates a private host directory. It preserves existing secret files.

~~~powershell
python -m scripts.setup_docker --display-name Barath
~~~

For the automated demo, choose --generate on the first run. This creates a private local-login.json for the test runner. The username is operator. The password digest, salt and signing key live in local-auth.json. The other two files are the PostgreSQL password and random gateway proof. Keep these files in the ignored directory or outside the repository. Dockerfile build contexts exclude them, the Windows pgpass file and native credentials. Compose mounts only the secrets needed by each service. The user-readable file mode inside the container allows the unprivileged processes to read them. Protect the containing directory and its files on the host.

| Setting | Purpose |
| --- | --- |
| EVENTGUARD_WEB_PORT | Optional host port, defaults to 8080. It always binds to 127.0.0.1. |
| EVENTGUARD_DOCKER_SECRETS_DIR | Optional host directory, defaults to ./.env.docker-local. If setting it in .env, pass the same path to the setup script with --directory. |
| EVENTGUARD_DEMO_FAULTS | Disabled by default. Set to 1 only for the local fault verification. |
| EVENTGUARD_CONTAINER_MODE | Set by Compose for the Python services. It selects the isolated database, receiver identity, and Docker auth behavior. |
| EVENTGUARD_DB_PASSWORD_FILE | Points to the mounted database password. SQLAlchemy assembles its URL for eventguard@postgres:5432/eventguard_docker. In native mode it uses localhost and the existing PostgreSQL password file mechanism. |
| EVENTGUARD_AUTH_CONFIG and EVENTGUARD_PROXY_TOKEN_FILE | Backend paths to the operator config and proof file. Only Nginx and the backend receive the gateway proof. |
| VITE_EVENTGUARD_RECEIVER_URL | The Dockerfile sets the build-time metrics destination to the worker's actual Docker receiver identity. |

The Nginx gateway leaves /api/auth paths intact and removes /api from events, metrics, alerts, dashboard and health requests. It forwards the original loopback host and replaces any supplied gateway proof. FastAPI verifies the file-backed proof on routed requests alongside the existing host, session and origin checks. Direct forwarded headers do not grant access. Machine POST /api/events still works independently from dashboard sign-in. The Docker session has its own cookie name, which keeps it separate from the Windows dev cookie on the same host. JWT expiry and origin enforcement remain in place. HttpOnly and SameSite=Strict apply. The Secure flag is used for HTTPS. The documented local route is HTTP, with loopback-only exposure. The configuration is for a local portfolio demo.

## Start, stop, inspect and back up

~~~powershell
python -m scripts.setup_docker
docker compose config
docker compose up --build
~~~

Alternatively run docker compose up -d --build and use the same local browser URL. The first startup on a fresh named volume normally has no dashboard records.

| Command | Use |
| --- | --- |
| docker --version and docker compose version | Check the client and Compose versions. |
| docker images and docker ps | Inspect cached images and running containers. Add -a to docker ps for stopped containers. |
| docker compose build | Build the application images without starting the stack. |
| docker compose up --build | Build and start the stack in the foreground. |
| docker compose up -d | Start or reconcile the stack in the background. |
| docker compose ps -a | Inspect service state, including the completed migration job. |
| docker compose logs -f | Follow logs. Add worker or another service name to narrow the output. |
| docker compose restart worker | Restart just the worker. PostgreSQL retains queued events and attempt history. |
| docker compose stop | Stop the existing containers while retaining them and their volume. |
| docker compose down | Stop and remove this project's containers and networks. Retain its named database volume. |
| docker volume ls | List volumes. This project normally uses eventguard-local_postgres_data. |
| docker stats | Sample resource use of the running containers. Use --no-stream for a snapshot. |
| docker compose exec | Run a command inside a service, such as PostgreSQL's psql. |

~~~powershell
docker compose exec postgres psql -U eventguard -d eventguard_docker
docker compose exec -T postgres psql -U eventguard -d eventguard_docker -c "SELECT version_num FROM alembic_version;"
docker compose logs worker
docker compose exec -T postgres pg_dump -U eventguard -d eventguard_docker --format=custom --file=/tmp/eventguard.dump
docker compose cp postgres:/tmp/eventguard.dump ./eventguard-docker.dump
~~~

Back up before attempting a volume operation. Keep the dump private and restore only into an explicitly selected separate Docker database after reviewing the restore scope. Removing a container removes its writable layer. Removing an image removes the reusable package. Removing a named volume can delete the stored database. **docker compose down -v deletes the project's named database volume and its data.** Ordinary stop, restart and down commands retain it.

For a port conflict, set EVENTGUARD_WEB_PORT to an unused localhost port. For an auth 503, verify secret file existence and permissions while keeping their contents private. For a startup failure, inspect postgres and migrate logs first. For an empty Metrics page, check the receiver destination, worker model log, closed UTC windows, and minimum five observed attempts. For a model metadata mismatch, check the pinned dependencies and frozen artifact. Keep the native PostgreSQL ports and databases out of container migration commands.

## Real demo and verification

Enable the receiver simulator only for the verification run:

~~~powershell
$env:EVENTGUARD_DEMO_FAULTS = '1'
python -m scripts.setup_docker --generate
docker compose up -d --build
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_docker.mjs
~~~

Use EVENTGUARD_LOGIN_FILE for an existing secure fixture login if the initial passwords were entered manually. For a different frontend port, set EVENTGUARD_DASHBOARD_URL to the loopback URL. The runner first confirms eventguard_docker, the Docker-specific frontend health route and Alembic head. It uses unique synthetic payment IDs, real Chrome, FastAPI, the receiver and PostgreSQL. It tests login, renewal, authorization, delivery, automatic retry and countdown, duplicate intake, held manual retry, worker restart, real slow-success anomaly, actual backend outage and mobile layout. It recreates the Compose stack without deleting its volume and checks that exact event, attempt, order, receipt, window and alert identities remain. The receiver is reset to normal. It writes captures, service status, image sizes and sampled resource data into docs/milestone-17-evidence on successful execution.

For a small manual payment:

~~~powershell
$key = 'docker-demo-' + [guid]::NewGuid().ToString('N')
$payment = @{
  source = 'docker-manual'; event_key = $key; event_type = 'payment.succeeded'
  payload = @{ order_id = $key; amount = 2000; currency = 'INR'; status = 'payment_success' }
} | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:8080/api/events -Method POST -ContentType 'application/json' -Body $payment
~~~

Repeat with the same payload to verify the same event ID. Open Events to check the attempts. To collect a Docker Desktop screenshot, open its Containers view after the engine is running and expand eventguard-local. Capture the status and persistence evidence from the runner alongside that UI screenshot.

## Placement interview questions

- **Why Docker for EventGuard?** A developer can build and run the same dependency versions and startup sequence in an isolated local environment.
- **What is an image?** A packaged app and filesystem that can be reused to start containers.
- **What is a container?** An isolated process started from an image.
- **Why Compose?** One configuration defines the six coordinated services and their lifecycle dependencies.
- **Why separate services?** They run independently and can be restarted or inspected by responsibility.
- **How do containers talk?** They use a shared private network and service DNS names.
- **What does localhost mean in a container?** It means the same container. The worker reaches receiver by Compose name.
- **Where is the database stored?** In a dedicated Docker-managed named volume.
- **What happens on a crash?** Compose's policy can restart the process. PostgreSQL queues and leases remain durable, so the worker can reconcile expired attempts.
- **Why health checks?** A process can start before its dependency is ready to accept work.
- **How are secrets managed?** Generated files are excluded from Git and builds and mounted only into the services that need them.
- **Why a multi-stage build?** Node compiles the UI, and Nginx serves only the result.
- **How do migrations run?** One job waits for PostgreSQL readiness and exits successfully before application reads and writes begin.
- **Is this cloud deployment?** This runs on the local Docker Engine with a loopback port.
- **Does Docker improve performance or model accuracy?** Those claims would require measurements. This milestone targets reproducible local setup.
- **How can another developer run it?** Start Docker Desktop, generate credentials, then run docker compose up --build.

Practice by sketching the route from the browser to PostgreSQL and explaining which of the hops use internal DNS. Then predict what stays after docker compose down and verify that prediction once Docker is available.

## Historical pre-installation checkpoint

The official standalone Compose v2.40.3 executable was verified by SHA-256 in a temporary directory. It accepted the Compose configuration and resolved the six services, two networks, migration dependencies and loopback frontend port. Both Compose build and inventory failed when they tried to open the missing Docker Engine pipe. The standalone environment also reported that Buildx was unavailable. That utility validates Compose configuration independently from the Engine. No Docker-managed PostgreSQL was created, and Docker image sizes, runtime health, container model loading, Chrome scenarios through Nginx, volume recreation and container CPU/memory remain unmeasured.

All four base tags were checked against Docker Hub. The full Python pin set resolved to compatible Linux x86-64 Python 3.13 wheels in a dry run. The Linux shell checked the Nginx boot script and Node checked the Docker browser runner. Native Pytest passed 149 tests with one existing Starlette TestClient deprecation warning. All ten frontend tests and both Vite build variants passed. Chrome verified the updated native workflow, with a clearly labeled [native overview screenshot](milestone-17-evidence/windows-native-overview.png). Both native databases still match Alembic 0007_manual_retry head. No Windows or WSL system installation or settings change was performed.

[Environmental checks and evidence](milestone-17-evidence/environment-and-validation.txt). Install and start Docker Desktop before collecting the requested container screenshots and running the Docker browser verifier.

### Files added and changed

- Packaging and settings use compose.yaml, docker/python.Dockerfile, docker/frontend.Dockerfile, docker/requirements.txt, docker/nginx.conf.template, docker/start-nginx.sh, docker/healthcheck.py, .env.example, .dockerignore, .gitattributes and .gitignore.
- Container-aware application settings are in backend/app/runtime.py, database.py, auth.py, passwords.py and manual_retry.py, backend/worker/delivery.py and worker.py, migrations/env.py, receiver/faults.py, and frontend/src/data/api.js. Those changes select a separate database, keep the receiver destination consistent, preserve local-only fault configuration and maintain same-origin auth through Nginx.
- scripts/setup_docker.py prepares separate secrets, scripts/verify_docker.mjs holds the Linux-container acceptance checks, and tests/test_container_runtime.py covers the new configuration behavior on the host. README.md, this guide, ROADMAP.md and milestone-17-evidence preserve the setup and actual verification.

## Testing Lab extension

Milestone 17B adds the same-origin lab API proxy and a separate private token file mounted to the backend and receiver. Run the existing setup command again before the next Compose launch to generate the lab token while retaining the previous credentials. Enable both EVENTGUARD_TESTING_LAB and EVENTGUARD_DEMO_FAULTS only for the local demonstration. The database name, volume, internal network and loopback publication stay as configured. See [Testing Lab](testing-lab.md) for the native demonstration and Docker-specific settings. Docker runtime verification was pending at the end of Milestone 17B. The completed runtime audit is recorded below.

## Windows Docker runtime audit — 12 December 2026

### First use and everyday commands

First-time setup requires Docker Desktop with its Linux-container Engine, the project checkout, and the project’s secret setup command `python -m scripts.setup_docker`. Running setup again preserves existing secret files and creates a missing lab token. The operator reported that the initial Nginx image download timed out and succeeded on retry. The later audit rebuild successfully built the frontend and used the available Nginx base layer. If a pull times out, check that Docker Desktop and the network are available, then retry the build.

For everyday use, start Docker Desktop and run these commands in PowerShell:

~~~powershell
cd "C:\Users\Barath\Downloads\Desktop\EventGuard"

$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"

docker compose up -d
~~~

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) and sign in as **operator** using your local password. The two environment variables opt in to the lab and the receiver simulator for this PowerShell session. `up -d` starts existing images in the background and reconciles the Compose project.

~~~powershell
docker compose down
docker compose up -d --build
docker compose ps -a
docker compose logs -f
~~~

Use `down` to stop the stack and remove its containers and networks while retaining the named database volume. Use `up -d --build` after code changes to rebuild and start the changed services. Use `ps -a` to check health and successful migration exit, and `logs -f` to watch service logs. Ctrl+C exits log-following. **`docker compose down -v` can delete the persistent database volume.**

### Owner’s run, independently reconciled

The running `desktop-linux` context reported Docker Desktop 4.102.0, Engine 29.10.1, Compose v5.8.1 and linux/amd64. The public dashboard port was `127.0.0.1:8080`. All five long-running services were healthy. The migration service exited with code 0, and PostgreSQL reported `eventguard_docker` at `0007_manual_retry`. The worker log showed the frozen `if-v2-d98e52d236ac428c` model. See the [read-only Docker evidence](milestone-17-evidence/docker-operator-history.txt).

| Run | Independently matched stored evidence |
| --- | --- |
| Normal payment | `a10199a3-446c-4410-aeef-4914cf230929`, HTTP 200, DELIVERED, one order and receipt |
| Automatic retry | `de02a93f-2451-4443-b268-63f25307e105`, HTTP 503 in 67 ms then HTTP 200 in 84 ms, two automatic and zero manual attempts, DELIVERED |
| Post-commit timeout | `972e9c03-19a2-4333-9ffb-e70730c70073`, transport timeout in 5016 ms then HTTP 200 in 84 ms, DELIVERED, one confirmed order and one receipt |
| Slow-success alert | `3e3302e1-ba1e-451b-a253-f5bd3c92d7ed`, 02:10–02:11 IST on 12 December 2026, six HTTP 200 observations, zero error/timeout/retry rates and no outside attempts, P95 2028 ms. Score −0.09094238677658162, threshold −0.018367479674222253, active anomaly, 1291.869 ms after closure. |

The owner’s earlier before/after totals were 9 accepted, 9 delivered, 0 failed and one active alert. The audit found those exact historical events and alert in `eventguard-local_postgres_data` after the owner’s recreation. The subsequent audit snapshot contained 16 events, 14 delivered and two failed, after additional owner demonstrations. The count of historical events is tracked separately from the live application total.

The reported unique image sizes were 734 MB Python, 82 MB frontend and 650 MB PostgreSQL, totaling 1466 MB at the reported rounding. Backend, receiver, worker and migration share the Python image. Docker Compose listed the same sizes in the audit. The frontend uses the existing Node build stage and unprivileged Nginx runtime. Its gateway proxies the authenticated API, while PostgreSQL, FastAPI, receiver and worker communicate on the private services network.

| Service | Owner CPU snapshot | Owner RAM snapshot |
| --- | ---: | ---: |
| Frontend | 0.00% | 2.461 MiB |
| Worker | 0.30% | 144.3 MiB |
| Backend | 0.23% | 70.83 MiB |
| Receiver | 0.24% | 58.88 MiB |
| PostgreSQL | 0.07% | 39.34 MiB |
| Combined | 0.84% | 315.81 MiB |

These are idle or light-traffic measurements of the project containers. The saved evidence also includes a separate audit snapshot. Neither measures peak throughput or the total footprint of Docker Desktop.

### Why Testing Lab may say Interrupted after a restart

The runner keeps the current experiment, progress steps and summary in backend RAM. This supports a bounded demo without an extra table or coordinator. Docker recreation clears that RAM and the browser can still remember the previous run ID for the tab. The browser therefore warns that the run is unavailable and that its accepted events are in Events. The same warning can appear after a completed experiment, since the new process lacks the old run’s final state. Starting a new experiment replaces the remembered run and clears the warning.

PostgreSQL preserves committed events, attempts, orders, receipts, metric windows, scores and alerts through container recreation on the named volume. Optional persistent experiment metadata could distinguish completed runs from interrupted runs and restore summaries in a future version. This audit adds no database migration.

### Interview checks

- **Why is the migration service shown as Exited (0)?** It has one job. It applies Alembic revisions and exits successfully so application services can start.
- **Why do two attempt records show one order after a timeout?** The receiver committed before the acknowledgement was lost. The repeated request uses the same identity and returns the saved confirmation.
- **Why does down/up preserve PostgreSQL?** Compose replaces containers. The named volume holds the database files across replacements.
- **Why can a slow HTTP 200 raise an alert without retrying?** Retries respond to delivery outcomes. Isolation Forest scores the aggregate latency and other window metrics independently.


### Refresh investigation

Chrome on the baseline Docker image saw HTTP 200 after a click on both Overview and Testing Lab. Both last-success timestamps advanced. The browser stayed on the same route. The baseline had no outcome notification, and the Lab used its own fetch path without the topbar loading state.

The Lab now uses the shared request lifecycle for availability, while its separate active-run progress reads retain their existing cadence. An explicit refresh sends a new request when idle. The poller schedules the next automatic request after the current read settles. The control reports loading, then a success or failure notification. A failed read retains the last successful timestamp and existing data. Automated Chrome checks covered one fresh API read per click, an observed busy state, both page timestamps, a failed Lab refresh and recovery. Switching IST to UTC changed the displayed label and preserved the original instant. [Refresh evidence and worker recovery](milestone-17-evidence/docker-replay/refresh-and-recovery.json).

### Independent container replay

The owner’s stack used port 8080 and its existing volume. Automated runs used the same local Linux Docker Engine with isolated Compose projects on ports 8089 and 8090, independent volumes and generated private audit credentials. The owner’s password was never required. Only the owner’s frontend was replaced to load the verified UI bundle. The database, worker, receiver and application containers stayed in place.

The existing Docker runner verified unauthorized access, a Docker-specific HttpOnly SameSite=Strict cookie, renewal, normal and duplicate intake, automatic retry, scheduled retry through worker restart, manual hold and recovery, a scored slow window, browser navigation and responsive layout. It physically stopped the isolated backend, observed stale dashboard data, restarted it and observed recovery. It also performed down/up on the isolated stack and matched exact event, attempt, order, receipt, window, model and alert values before and after. [Replay result](milestone-17-evidence/docker-replay/result.json) · [Backend outage](milestone-17-evidence/docker-replay/backend-outage.png) · [Alert evidence](milestone-17-evidence/docker-replay/anomaly.png).

The crash exercise explicitly interrupted only the isolated replay worker after observing a committed receiver receipt with an unfinished attempt. A replacement recorded ABANDONED with lease_expired and then DELIVERED with HTTP 200, leaving one order and one receipt. [Worker recovery capture](milestone-17-evidence/docker-replay/worker-recovery.png).

The first native regression run had 157 passes and two failures. The two tests counted a preserved eligible test-db window in addition to their own scoring fixtures. Their new fixture uses a unique temporary schema for each scoring test and cleans up only that schema. The repeated complete regression passed 159 tests with one existing Starlette TestClient deprecation warning. All 16 frontend tests and the native production build passed, and the Docker frontend built via the existing multi-stage image. Native Chrome also checked 401 protection, dashboard Refresh and Testing Lab. [Native evidence](milestone-17-evidence/native-final-check.json).

Git checks confirmed that local auth, secrets and standard backup files are ignored and untracked. An actual BuildKit build-context mount verified that the separate local secret directories and credential file patterns were excluded. No database migration, worker change, model change or password reset was made during the audit.

### Final Docker Testing Lab results

Actual Chrome on the local Docker Engine verified all 12 groups and passed all 30 subtests. The receiver and worker performed real deliveries. The browser used isolation credentials for automation and confirmed 401 unauthenticated and 403 cross-origin responses. Chrome reported no unexpected page errors in the Lab run.

| Group | Passed | Actual cases |
| --- | ---: | --- |
| Receiver modes | 8/8 | normal passed, unavailable passed, slow passed, timeout passed, rate limit passed, bad request passed, post commit passed, invalid passed |
| Intake and receiver idempotency | 2/2 | duplicate intake passed, duplicate receiver passed |
| Changed-content conflict | 1/1 | changed content passed |
| Automatic retries | 3/3 | unavailable passed, timeout passed, rate limit passed |
| Attempt budgets and manual recovery | 2/2 | exhaust passed, manual recovery passed |
| Retry-After | 2/2 | within cap passed, above cap passed |
| Transaction rollback | 1/1 | same order passed |
| Anomaly detection | 4/4 | slow passed, errors passed, timeouts passed, combined passed |
| Worker crash recovery | 1/1 | external restart passed |
| Concurrent reservations | 1/1 | retry race passed |
| Healthy traffic during retry waiting | 1/1 | scheduled wait passed |
| ML window eligibility | 4/4 | empty passed, sparse passed, normal passed, abnormal passed |

| Scenario | Observations | Error rate | Timeout rate | P95 milliseconds | Retry rate | Score | Classification | Active alert ID |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| anomaly slow | 6 | 0 | 0 | 2037 | 0 | -0.09094238677658162 | Anomaly | be979952-5474-4380-bf1e-7c6fae9786b3 |
| anomaly errors | 6 | 1 | 0 | 49 | 0 | -0.16379605996497326 | Anomaly | 29276a48-b6ba-4496-a0fd-8a5c3300bca1 |
| anomaly timeouts | 10 | 0.5 | 0.5 | 5063 | 0.5 | -0.32453736766106456 | Anomaly | 4fcff836-197b-4ecd-bc8d-583b0f139d9e |
| anomaly combined | 8 | 0.5 | 0.25 | 5014 | 0.25 | -0.32453736766106456 | Anomaly | 8c17b870-c08b-48b5-8a15-4feab5a97f17 |
| eligibility empty | 0 | — | — | — | — | — | Unscored | — |
| eligibility sparse | 3 | 0 | 0 | — | 0 | — | Unscored | — |
| eligibility normal | 6 | 0 | 0 | 136 | 0 | -0.005206217937085089 | Normal | — |
| eligibility abnormal | 6 | 0 | 0 | 2316 | 0 | -0.09679263329644261 | Anomaly | 00303d80-bb6e-43ee-a591-39a654af4dcd |

The frozen stored threshold was −0.018367479674222253. Empty and sparse windows were unscored. Each scored window and measured outcome is saved in the [actual Lab run data](milestone-17-evidence/docker-lab/chrome-results.json).

The down/up replay kept the same 10 event IDs, 13 attempt IDs, 10 order identities, 10 receipt identities, stored metric window and anomaly alert. The five pages passed on phone in the follow-up. Desktop, tablet and phone responsive captures are in the [Docker replay evidence](milestone-17-evidence/docker-replay).

Chrome reproduced the Interrupted warning after restarting a backend that had already finished the previous run. The historic payment still returned DELIVERED and a new run cleared the warning. [Observed state](milestone-17-evidence/docker-replay/completed-run-warning.json) · [Screenshot](milestone-17-evidence/docker-replay/completed-run-warning.png).

Milestone 17 runtime verification is complete. Docker remains a local deployment. Persistent experiment metadata remains a future improvement. Milestone 18 awaits approval.

The initial native regression created two unlinked audit-only fixture scores before the fixture change. The two exact new test-version rows were cleaned up. Existing database records and Docker volumes were preserved. Both isolated Compose projects were stopped with their volumes retained. The owner’s stack stayed healthy and its receiver reported normal mode.


## Milestone 17C signed intake setup

Run `.\.venv\Scripts\python.exe -m scripts.setup_docker` again before starting the HMAC-enabled images. It adds the missing `webhook-signing-key` and preserves the existing operator credentials, other secrets and volume. Run `docker compose up -d --build` with the existing demo flags if you use Testing Lab. The backend mounts the file at `/run/secrets/webhook_signing_key`. The gateway forwards the provider's headers with the raw body. Use `python -m source.payment --docker EVENT-KEY` or the signed JSON-file sender for new requests. Review the exact signature and native/Docker commands in [Milestone 17C](milestone-17c-hmac.md).

## Circuit Breaker deployment

Milestone 17D introduces the additive Alembic revision `0008_destination_circuits`. Use the [17D Docker commands](milestone-17d-circuit-breaker.md#docker-startup) with the existing secret directory and named PostgreSQL volume. Configure both worker and backend consistently using the Compose values. Default breaker settings are three failures and 30 seconds. Keep the higher-threshold compatibility profile on a separate testing project.
