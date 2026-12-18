# Milestone 19 — Northflank deployment

**Project:** EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

**Status:** The operator reported the base Northflank recruiter dashboard live on 15 Dec 2026. The public Testing Lab enhancement has a separate local verification and release checkpoint below. No hosted enhancement rollout or current account charges were verified here.

## Architecture

```mermaid
flowchart LR
  Recruiter -->|Northflank HTTPS| Public["Nginx public port 8080"]
  Operator -->|Authenticated Northflank forwarding| Private["Nginx private port 8081"]
  Public -->|GET allowlist plus demo proxy proof| Demo["FastAPI read-only monitoring"]
  Private -->|Existing operator login and private API| API["FastAPI intake and administration"]
  API -->|Durable queue| DB[("Private PostgreSQL 18 with TLS")]
  Demo -->|Read-only transaction| DB
  Worker -->|Queue, metrics and scoring| DB
  Worker -->|Loopback HTTP| Receiver
  Receiver -->|Atomic receipt and order| DB
```

Nginx and the React build share one application slot. The API, receiver and worker share the second slot as separate supervised processes. Only Nginx port 8080 is public. The two gateways use distinct runtime proofs. The public proxy forwards only read routes and strips operator cookies and authorization headers. The separate backend router checks the demo proof, registers only existing monitoring reads, and opens a PostgreSQL read-only transaction with a query timeout. This cloud database is dedicated to synthetic data. Do not import local production-like data or accept real payment records into it.

The receiver listens on loopback port 8001. Existing manual retry, signed intake and all 14 Testing Lab groups remain on the private operator path. A migration job applies the schema before the core starts. Core startup checks the schema and supervises the three essential processes. Liveness checks the API, receiver and worker process. Readiness also requires the frozen model to have loaded. The model stays `if-v2-d98e52d236ac428c` at threshold `-0.018367479674222253`.

## Billing checkpoint

In the Northflank team, open **Billing → Plans** and **Billing → Usage → By project**. In the London project, open **Settings → Billing**. Confirm the two application plans are included and the complete resource selection has ₹0 payable. Include the addon, storage, builds, one-off job, and expected outbound usage. Leave autoscaling and paid add-ons unselected. A billing alert alone does not enforce the spending cap.

Northflank's published Sandbox allowance is up to $20/month. Using the published rates and a 31-day month, two 0.2 vCPU / 512 MB applications plus the same-size PostgreSQL addon and a 6 GiB disk have a nominal list value of about $17.44. This estimate excludes builds, job runtime, egress, and other usage. It is separate from the payable amount shown in the team's account. [Sandbox and list rates](https://northflank.com/pricing) · [Billing and usage views](https://northflank.com/docs/v1/application/billing/monitor-spending)

The operator confirmed Free Developer Sandbox in Europe-West (London), two service slots, two job slots and one database slot. The existing PostgreSQL 18 addon uses 0.2 vCPU, 512 MB RAM and 6 GB of storage with TLS and private networking. The combined-service preview exposed `nf-compute-20` at one replica and disabled higher plans. It was left unsubmitted, and project billing showed no accrued costs.

The confirmed deployment sizes fit the Sandbox quota. The 31-day list-price estimate leaves about $2.56 of the published $20 allowance before variable usage. `nf-compute-20` is the deployment plan. Before release, confirm the included builder and one-off job settings and how the team handles any storage, logs or egress beyond its allowance. Require ₹0 payable for the full plan. If the dashboard cannot establish that, ask Northflank to confirm the hard limit before provisioning. [Build and deployment plan distinction](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas)

## Dashboard configuration after the billing and Git release gates

Use the existing London project and the exact verified release commit on GitHub. Keep automatic build and deploy triggers off. Review the Sandbox billing checkpoint before creating services. Use one included `nf-compute-20` instance (0.2 vCPU / 512 MiB) for the core and one included `nf-compute-10` instance (0.1 vCPU / 256 MiB) for the web service, subject to Sandbox availability and the billing gate. The larger web plan is a tested fallback with its own budget estimate.

1. On **Addons → eventguard-postgres → Network → Settings**, keep **Deploy with TLS** on and public access off. In **Secret groups**, create a **runtime** group, **Show addons → eventguard-postgres → Configure**, link the private PostgreSQL URI, and alias it to `EVENTGUARD_CLOUD_DB_URI`. Restrict this group to the core and migration job. PostgreSQL uses `verify-full` with the Debian trust store. If the addon uses an alternate trusted CA, mount that CA as a runtime file and set `EVENTGUARD_CLOUD_DB_CA` to its path. Keep hostname verification enabled.
2. Generate separate cloud credentials outside the repository with `python -m scripts.setup_docker --directory <private-directory> --display-name EventGuard`. Generate a distinct demo token using the same 32-byte random format. Enter the files directly into Northflank **Environment → Secret files**. The paths are absolute. Never send the credential contents in chat or use them as build arguments.
3. Create a **Manual Job** named `eventguard-migrate` from the approved Git ref. Choose Dockerfile `/docker/northflank-core.Dockerfile` and build context `/`. Set **CMD override → Custom command** to `python -m alembic upgrade head`. Link only its DB credentials and CA, select the included resource plan, and keep automatic triggers off. Run once. Proceed after it exits successfully.
4. Under **Create new → Combined service**, name the first service `eventguard-core`. Choose the approved Git ref, Dockerfile `/docker/northflank-core.Dockerfile`, context `/`, and one included instance. Keep the default entrypoint. Under **Configure → Networking** add HTTP **8000**, **Private**. Under **Health checks**, add a CMD startup check and readiness check using `bash /app/docker/northflank-health.sh ready`, and a CMD liveness check using `bash /app/docker/northflank-health.sh`. Start with a 10-second interval, five-second timeout and twenty-four startup failures allowed. Wait for readiness.
5. Create `eventguard-web` as the second combined service, Dockerfile `/docker/northflank-web.Dockerfile`, context `/`, and one included `nf-compute-10` instance. Set HTTP **8080 Public** and HTTP **8081 Private** under **Configure → Networking**. Use HTTP readiness and liveness checks for `/frontend-health` on port 8080. The private listener by design accepts a localhost origin over the authenticated forwarding tunnel. Copy the generated public HTTPS hostname only after reviewing both port visibility settings.

| Workload | Runtime files and settings |
| --- | --- |
| Core | `/run/secrets/auth_config`, `/run/secrets/proxy_token`, `/run/secrets/demo_proxy_token`, `/run/secrets/webhook_signing_key`, and `/run/secrets/lab_token`. Set `EVENTGUARD_AUTH_CONFIG`, `EVENTGUARD_PROXY_TOKEN_FILE`, `EVENTGUARD_DEMO_PROXY_TOKEN_FILE`, `EVENTGUARD_WEBHOOK_KEY_FILE`, and `EVENTGUARD_LAB_TOKEN_FILE` to the matching paths. Set `EVENTGUARD_TESTING_LAB=1` and `EVENTGUARD_DEMO_FAULTS=1` only for this isolated synthetic deployment. |
| Web | Only `/run/secrets/proxy_token` and `/run/secrets/demo_proxy_token`. Match the corresponding core files. |
| Migration | Private database URI and its CA when necessary. |

### First hosted migration failure and recovery

On 14 Dec 2026 at 22:49 IST, `eventguard-migrate` failed on release `e4e3827`, build `immense-branch-5685`, after 14 seconds. The runtime traceback reached `0002_receiver_orders.py` and PostgreSQL returned `psycopg.errors.InsufficientPrivilege: permission denied for database eventguard_cloud` at `CREATE SCHEMA receiver`. This confirms the command ran, the runtime URI was accepted, and the connection authenticated with `verify-full`. The role could connect but lacked the database-level `CREATE` privilege required to create a schema. The migration files, Docker image, and local development paths require no changes. [PostgreSQL CREATE SCHEMA](https://www.postgresql.org/docs/18/sql-createschema.html)

1. In the addon's **Network → Connection details**, identify the PostgreSQL role in the private URI currently linked to `EVENTGUARD_CLOUD_DB_URI`. In the addon's **Overview → Local access**, use the authenticated Northflank CLI addon-forwarding command. For an unprivileged tunnel, append `--skipHostnames`. Keep the PostgreSQL addon private. [Northflank forwarding](https://northflank.com/docs/v1/api/forwarding)
2. Connect to `eventguard_cloud` using the existing database owner or an administrator with the grant option. With `--skipHostnames`, use the tunnel address and port for transport and the addon's original private DNS name for TLS validation. In `psql`, use `-W` to enter the password interactively. Obtain the trusted issuer CA bundle outside the repository. [PostgreSQL connection parameters](https://www.postgresql.org/docs/18/libpq-connect.html)

   ```powershell
   psql -X -W 'host=<private-addon-DNS> hostaddr=<forwarded-address> port=<forwarded-port> dbname=eventguard_cloud user=<database-owner-role> sslmode=verify-full sslrootcert=''C:/path/to/trusted-ca.pem'''
   ```

3. Check `SELECT current_database();` before running the SQL below. Replace `actual_migration_role` with the existing job role, keeping the SQL quotes. Confirm the first query returns `false`, run the grant, and rerun the query to confirm `true`. This grant applies to one database and keeps the job role as owner of the objects it creates.

   ```sql
   SELECT has_database_privilege('actual_migration_role', 'eventguard_cloud', 'CREATE');
   GRANT CREATE ON DATABASE eventguard_cloud TO "actual_migration_role";
   ```

4. In **eventguard-migrate → Runs**, use the existing selected build and command `python -m alembic upgrade head`. Keep CI/CD off, retain the included `nf-compute-20` configuration, and use **Run** once after confirming ₹0 payable for the job. Alembic uses transactional PostgreSQL DDL. The failed upgrade does not call for manual schema creation, stamping, or database resets.
5. Confirm the run succeeded and verify `SELECT version_num FROM public.alembic_version;` returns `0008_destination_circuits`. Check that `to_regclass('receiver.processed_events')` and `to_regclass('receiver.orders')` resolve. If the `CREATE` grant was added for this incident, revoke it with `REVOKE CREATE ON DATABASE eventguard_cloud FROM "actual_migration_role";`. Revoking database-level `CREATE` leaves ownership of the existing schema and tables with the role that created them.

**Verification status:** The hosted traceback and migration source confirm the permission failure. The cloud grant and successful rerun are pending operator verification. No new build, migration run, or database change was made during diagnosis.

**Interview point:** Authentication proves who connected. Authorization controls what that role can do after connecting. Here TLS and login succeeded, and PostgreSQL refused one schema-changing SQL statement.

### Generate the runtime files on Windows

```powershell
$nfSecrets = Join-Path $env:LOCALAPPDATA 'EventGuard/Northflank'
.\.venv\Scripts\python.exe -m scripts.setup_docker --directory $nfSecrets --display-name EventGuard
.\.venv\Scripts\python.exe -c "from pathlib import Path; from secrets import token_hex; import sys; f=Path(sys.argv[1])/'demo-proxy-token'; f.open('x',encoding='ascii').write(token_hex(32))" $nfSecrets
```

The second command creates the demo proxy token only if absent and never prints it. Use the new private directory's `proxy-token`, `demo-proxy-token`, `local-auth.json`, `lab-token` and `webhook-signing-key` for the matching runtime files. The managed PostgreSQL addon supplies its own database URI, so its password does not come from this directory. Keep the password you chose in your password manager.

### Seed evidence and verify on Northflank

Use the authenticated core container shell to run `python -m source.northflank_demo` when the Testing Lab is idle. The seed signs real intake requests, drives receiver faults under a bounded local owner, waits for the worker and metric windows, and restores normal mode. It contains no insertions into metric or alert tables. The public charts anchor to the latest observed demo window, so recorded data remains visible when there is no recent traffic.

On Windows use the authenticated Northflank CLI and the private port shown in the web service's **Local access** section:

```powershell
northflank forward service --projectId <london-project-id> --serviceId eventguard-web --skipHostnames
```

Open the loopback URL printed for **port 8081**. Keep the CLI tunnel open while using the admin dashboard. Put the managed HTTPS URL for **port 8080** on the resume only after external verification. The recruiter page does not issue an operator cookie.

Verify the public certificate and DNS from a separate network, browse events, attempt details, metrics, alerts and circuit state, and verify public requests to login, retry, sign, or run the operator Lab fail. Record Northflank resource graphs during cold start and seed activity. Verify an actual core restart, stored records after restart, and the account's payable amount. Check logs and storage growth through project monitoring. Use bounded retention options only if included. Keep both services on the previous known-good build during investigation of a failed upgrade.

For updates, review the Git diff and cost impact, build the approved ref, apply Alembic via the manual job, and deploy the matching image. Verify readiness and records before exposing the release. Never reset the addon or delete its storage as a rollback step.

### Local reproduction

```powershell
docker build -f docker/northflank-core.Dockerfile -t eventguard-northflank-core:check .
docker build -f docker/northflank-web.Dockerfile -t eventguard-northflank-web:check .
.\.venv\Scripts\python.exe -m scripts.verify_northflank_local --openssl openssl --output docs/milestone-19-local-check.json
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

The smoke runner uses a separate test network, new test credentials, and a new named audit volume. On Windows pass Git for Windows' OpenSSL path if it is unavailable in PATH. Local resource measurements are evidence for the proposed architecture. Northflank limits, TLS edge behaviour, and the public URL need separate verification.

### Interview preparation

- **Why combine the Python processes?** One supervised container fits the two-service quota while keeping the worker and receiver separate processes. A process failure restarts the whole core, so leases and durable storage remain important.
- **Why protect the API if the UI hides controls?** Any visitor can send HTTP requests directly. The proxy allowlist and backend read-only transaction enforce the boundary independently of React.
- **Why verify the database hostname?** TLS encryption protects transport. Hostname and CA validation also prove the client connected to the intended database.
- **Practice.** In the local audit stack, send a POST to the public Events route and a GET to the same route. Explain why the public view can list real delivery records without creating an event.

## Verified local results

- **Backend** 201 passing tests with one existing Starlette TestClient deprecation warning. **Frontend** 16 passing tests and a successful Vite build. Both cloud images built as Linux AMD64 using the pinned Python and ML dependencies.
- The capped preview used 0.2 vCPU and 512 MiB per container. The first tests reached healthy HTTP services but hit the 120-second cold-start deadline before the ML model finished. The successful retry used a lighter probe and longer startup allowance. The cgroup reported CPU throttling. This is a latency risk on the hosted plan.
- Chrome clicked Explore Demo, opened a real event timeline, and verified that operator actions were absent. Direct HTTP rejected public writes. Private login and Testing Lab access worked. PostgreSQL migration and certificate-verified TLS succeeded.
- The seed produced 15 deliveries, one terminal failure, observed metric windows and active anomaly evidence. Docker restarted the supervised core when its worker was killed. The public read endpoint returned the same **16 event IDs** afterward.

| Container | Peak audit memory | CPU throttled scheduling periods / total periods |
| --- | ---: | ---: |
| Core at first readiness | 280.38 MiB | 1252/1291 |
| Core through seeding | 329.65 MiB | 1625/2830 |
| PostgreSQL | 95.69 MiB | 270/1481 |
| Nginx | 7.35 MiB | 22/52 |

One normal synthetic window was also flagged during this audit. It had six observed attempts and a 917 ms P95. The intentional fault window had 13 attempts and a 2,097 ms P95 and was flagged too. This local run preserves the normal-window false positive. CPU throttling was observed, but the run did not isolate a cause for the classification. No model or threshold change was made.

At the time of the first local rehearsal, Northflank billing, external HTTPS, private forwarding, and hosted resource use were pending. These measurements apply to the isolated local stack. [Raw capped preview results](milestone-19-local-check.json).

## Extended Sandbox audit

Run the extended rehearsal with the existing local images and an isolated TLS PostgreSQL database. It checks rejection of an incorrect database hostname and an untrusted certificate. Three concurrent clients browse the public read-only endpoints while the signed synthetic seed runs. The audit captures response status and latency, cgroup usage, and event identity after a worker-triggered restart.

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_northflank_local --extended --openssl openssl --output docs/milestone-19-extended-check.json
```

An offline check found no broken Python package requirements. The Linux AMD64 image reported Python 3.13.14, NumPy 2.5.5, scikit-learn 1.9.1 and Psycopg 3.3.10. It verified the frozen model `if-v2-d98e52d236ac428c` at threshold `-0.018367479674222253`. The web image reported Nginx 1.28.2. Local Docker Compose configuration validation passed.

### Extended results

- All **587 recruiter requests** across 3 concurrent clients returned **HTTP 200** while the signed seed was running. Across this 130.00-second sample, P95 was **386.12 ms** and the maximum was **986.19 ms**.
- The capped core peaked at **331.34 MiB** out of 512 MiB with zero out-of-memory kills. PostgreSQL peaked at **96.55 MiB** and Nginx at **7.30 MiB**. The core was throttled during 1169 of 2239 measured cgroup scheduling periods through seeding, including startup. This is a small-audience compatibility test under Docker limits. Hosted performance remains unmeasured.
- PostgreSQL accepted the trusted certificate for the correct hostname and rejected both an incorrect hostname and an untrusted certificate. The public gateway rejected operator routes even with local-proxy-like headers. All **16 synthetic event IDs** remained after the repeat worker-triggered restart.
- The Sandbox plan selection is confirmed. Actual billable build, job and variable usage and the final team payable amount still require verification before provisioning. The preview remains unsubmitted.

[Extended local audit data](milestone-19-extended-check.json).

## Public Recruiter Testing Lab

The operator reported the existing Northflank public dashboard working. This enhancement has a separate release and verification checkpoint. The public hostname opens **Overview** directly. Recruiters can select **Testing Lab** in the sidebar or open `/#lab` directly. It requires no account or local software.

- **Recorded EventGuard run.** All 49 cases in the 14 operator groups have interactive replay from previously captured synthetic operator runs. Play or pause, move one checkpoint at a time, or jump to the final evidence. The run profile distinguishes default breaker and isolated higher-threshold or telemetry rehearsals. The exporter retains observations and stored scores, aliases record identities and stable keys, and removes request/response bodies and internal addresses. The documentation still holds the original source evidence.
- **Live calculation.** Selected cases call the existing Python retry-policy, metric aggregation or HMAC code with fixed examples. The calculator draws no operational data, does not launch a receiver or worker, and uses a fresh throwaway HMAC key. Metric eligibility here does not perform Isolation Forest inference. Actual model scores and warnings are available in recorded eligible windows.
- **Browser simulation.** Retry-After cases expose an independent virtual clock. Advancing it changes only React state. Replay, reset and navigation affect the current tab; reload discards transient state.

The public Nginx listener forwards a separate exact-shaped GET path, `/api/lab-calculation/<case>`, strips operator credentials and supplies the existing dedicated recruiter proxy proof. The recruiter sub-app accepts only known fixed case IDs and rejects query parameters. Nginx allows two requests per second globally with burst four; the backend accepts at most two simultaneous calculations and rejects excess work. No database session, outgoing call or background task is created. The bounded request releases its slot on completion, including errors. Nginx logs rate-limit notices below the configured warning level to avoid one log entry for every rejected request. The shared limiter is global and does not depend on a client-supplied forwarding header. Heavy concurrent use can briefly return HTTP 429. The browser still offers the recordings in that case.

### Reproduce on Windows

```powershell
.\.venv\Scripts\python.exe -m scripts.export_recruiter_lab
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
docker build -f docker/northflank-core.Dockerfile -t eventguard-northflank-core:recruiter-lab .
docker build -f docker/northflank-web.Dockerfile -t eventguard-northflank-web:recruiter-lab .
$env:EVENTGUARD_PLAYWRIGHT = '<absolute path to the existing playwright/index.mjs>'
.\.venv\Scripts\python.exe -m scripts.verify_northflank_local --recruiter-lab --extended --openssl 'C:\Program Files\Git\usr\bin\openssl.exe' --output "$env:TEMP\eventguard-recruiter-lab-audit.json"
```

### Redeploy the enhancement after release approval

1. Confirm the existing project's build and usage allowance remains ₹0 payable. After explicit Git approval, commit and push the reviewed changes; use that exact commit in both existing service builds. Keep CI/CD off and select only the existing included builder and single replica per service.
2. On **eventguard-core → Environment**, preserve the existing runtime secrets and TLS settings. Add the non-secret runtime variable `EVENTGUARD_RECRUITER_CALCULATIONS=1` to enable the calculator. Under **Build options**, use `/docker/northflank-core.Dockerfile` with context `/`. Build and select the release, then verify existing readiness checks on private port 8000. There is no new migration and no database addon change.
3. On **eventguard-web → Build options**, use `/docker/northflank-web.Dockerfile` with context `/`. Build and select the matching release. Keep public HTTPS port 8080, private port 8081, and `/frontend-health`. Keep core on `nf-compute-20` and web on `nf-compute-10`.
4. From a separate browser or network, open the existing public HTTPS URL and verify the Lab link, a recording, a browser simulation and a live calculation. Confirm `/api/lab`, `/api/auth/session`, and protected writes remain blocked publicly. Through the existing authenticated CLI forwarding path, verify the operator Lab still opens and the receiver is normal. Check hosted resource graphs and **Billing → Usage** before recording the live rollout as verified.
5. To disable only live calculations, remove `EVENTGUARD_RECRUITER_CALCULATIONS` or set it to `0` in the core. Interactive replays and the virtual clock remain available. To roll back the full feature, reselect the previous web build and previous core build. The schema and seed data need no rollback.

### Verified local results for the public Lab

- Backend **204 passing tests** with the existing Starlette TestClient deprecation warning. Frontend **20 passing tests**. Vite, both cloud Docker builds, local Compose configuration validation, and Git whitespace checks passed.
- Chrome replayed all **49 scenarios in 14 groups**. It exercised desktop navigation, the mobile drawer and direct hash link, single-step playback, automatic playback, replay, reset on refresh, a live calculation and a separate tab with independent state.
- The capped gateway returned **4 HTTP 200** and **20 HTTP 429** in a 24-request burst. It accepted a new request after the limiter recovered. Largest successful calculation response was **247 bytes** and the slowest burst request was **50.97 ms**. A separate test of the final web image returned **5 HTTP 200** and **15 HTTP 429** from 20 requests and emitted no per-request rejection notices.
- Before and after the public tests, event, attempt, order and receipt counts, circuit state and generation, and receiver fault state were unchanged. The private Lab responded after operator login, and public operator endpoints remained blocked.
- Core peak **326.62 MiB / 512 MiB**, web peak **7.88 MiB / 256 MiB**, and PostgreSQL peak **113.65 MiB / 512 MiB** with zero OOM kills. The capped core was throttled in **1891 of 2955 cgroup scheduling periods**. During the signed seed, **530 public monitoring reads** returned HTTP 200 with **561.92 ms P95**. Local startup and timing vary with CPU contention.
- The disposable TLS database rejected an untrusted CA and a wrong hostname. The worker-triggered restart preserved **16 synthetic event IDs**. Capped local measurements do not establish hosted latency or the current payable amount.

The enhancement has not been rolled out to Northflank. [Capped local audit](milestone-19-recruiter-lab-check.json).

## Pre-deployment billing review

Northflank advertises the free Sandbox with up to $20 per month of managed resources. Its published billing alerts notify an account at a threshold. Its billing-threshold documentation describes an invoice and possible automatic payment if money is owed. The terms allow automatic collection of outstanding charges. None of those sources verifies that this Sandbox account stops all metered activity before it can incur an automatic charge. Resource-size and service-count enforcement in the dashboard verifies the configuration quota only. [Sandbox pricing](https://northflank.com/pricing) · [Spending alerts](https://northflank.com/docs/v1/application/billing/monitor-spending) · [Billing thresholds](https://northflank.com/docs/v1/application/billing/billing-thresholds) · [Terms](https://northflank.com/legal/terms)

| Item | Confirmed | Release check still required |
| --- | --- | --- |
| Runtime | Sandbox, two service slots, one replica, and `nf-compute-20` visible in the London project. `nf-compute-10` is documented as a deployment plan at 0.1 vCPU / 256 MiB. | Confirm the smaller plan is selectable in the web preview if using it. |
| Builds | The plans for running containers and building images are separate. Northflank documents metered build minutes and build storage in its billing views. | Confirm the allowance and chosen builder for both GitHub Dockerfile builds and the migration image build. Keep automatic build/deploy triggers and paid builders off. |
| Migrations | Sandbox allows two jobs and one active run per free job. The proposed migration uses one manual job and one run per release. | Confirm the job's runtime plan and runtime allowance in its preview. A job slot alone provides no numeric runtime budget. |
| Storage | The existing private PostgreSQL addon uses 6 GB and the project showed ₹0 accrued. The published price list calls ephemeral storage free and lists separate persistent disk and backup/build storage categories. | Keep the existing disk allocation. Confirm included PostgreSQL disk, backup, image and build-cache usage for this Sandbox. Add no persistent web/core storage or paid backups. |
| Networking | Northflank lists free ingress and an egress list rate of $0.06/GB. The recruiter UI uses its generated HTTPS hostname. | Confirm this team's included or capped egress, including public traffic and any charged usage categories. Leave dedicated IPs and BYOC disabled. |

[Compute plans and job quotas](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas) · [Metering categories](https://northflank.com/features/platform) · [Full price list](https://northflank.com/pricing)

With the core and database at 0.2 vCPU / 512 MiB, a 0.1 vCPU / 256 MiB web service, and a 6 GiB persistent disk, the published unit rates give about **$14.65 for 744 hours**, or **$5.35** below the advertised $20 allowance before variable usage. With both services at 0.2 vCPU / 512 MiB the estimate is about **$17.44**. These are list-price comparisons. Neither figure proves a ₹0 payable invoice or a hard stop.

Before committing to a cloud deployment, leave the previews unsubmitted and confirm the applicable terms in **Team → Billing → Plans / Usage**. If the UI gives no explicit guarantee, the question for Northflank is:

> For this Free Developer Sandbox team in Europe West (London), can Northflank automatically charge the card without an explicit Paid upgrade when the $20 included resource allowance is exhausted? Please state what happens to deployment runtime, both Docker builds and image retention, one manual migration job, the existing private 6 GB PostgreSQL addon and its backups, and public site egress. Is there an enforced ₹0 maximum that stops or rejects excess usage across these categories?

A notification or invoice threshold is insufficient evidence. Leave provisioning pending until an enforced zero-charge policy is verified and the release actions have explicit approval.

### Smaller web service result

The isolated rehearsal kept the core and database at 0.2 vCPU / 512 MiB each and limited Nginx to **0.1 vCPU / 256 MiB**. Nginx peaked at **7.80 MiB**, and the core peaked at **326.32 MiB**. No container recorded an out-of-memory kill. Three concurrent recruiter clients made **490** successful API reads while the signed seed ran. P95 was **705.78 ms**. Three independent cold asset loads each fetched the HTML, mode script, JavaScript and CSS. The slowest complete asset load took **607.60 ms**. The database rejected incorrect TLS identities and the same 16 synthetic event IDs survived the worker-triggered restart.

The earlier 512 MiB web profile measured 386.12 ms API P95, compared with 705.78 ms here. These end-to-end samples took place in separate runs with concurrent seeding, so they do not isolate the effect of changing the web plan. This supports selecting the smaller web plan for the tested audience. Its availability in the Northflank preview and the enforced ₹0 cap remain release gates. No resource had been provisioned at the time of this rehearsal. The measurements apply to the local run.

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_northflank_local --extended --small-web --openssl openssl --output docs/milestone-19-small-web-check.json
```

[Small-web rehearsal evidence](milestone-19-small-web-check.json) · [Cold asset timings](milestone-19-small-web-assets.json).

## Final rollout preflight — stopped on billing (15 December 2026)

The approved release `5efb9671f966e579e633933efa4e1063dc935e21` was confirmed on GitHub `main`. Both deployed services remained pinned to `e4e38270a042259dd5ef81a33c89cdb803ef361d` with CI disabled. No build, variable change, deployment, restart, seeding, migration, or rollback was started. This preflight used read-only provider queries and a bounded live check.

| Item | Observed |
| --- | --- |
| Core | One `nf-compute-20` instance, private port 8000. Startup, readiness and liveness passed. Northflank sample at 17:01:01 IST showed 32.34% CPU and 70.58% memory. |
| Web | One `nf-compute-10` instance, public port 8080, private port 8081. Readiness and liveness passed. Sample at 17:01:06 IST showed 0.70% CPU and 5.64% memory. |
| PostgreSQL | Existing `eventguard-postgres`, version 18, running and active, one `nf-compute-20` replica, 6 GiB NVMe, TLS enabled, public access off. |
| Build configuration | Both builders are `nf-compute-400-16`. Core uses `/docker/northflank-core.Dockerfile` and Web uses `/docker/northflank-web.Dockerfile`, both at context `/`. The old successful rollback builds are `spiky-surprise-4498` (Core) and `bustling-scale-9875` (Web). |
| Release settings | The Core calculation flag is absent on the live release. The code and pinned runbook require `EVENTGUARD_RECRUITER_CALCULATIONS=1`. Mounted operator proofs match across the two services, recruiter proofs match across the two services, and the two kinds are distinct. No values were displayed. |
| Public check | `/frontend-health` returned HTTP 200. The new calculation route returned 404 on the old release. The new dashboard flow, 14 Testing Lab groups, and all 49 scenarios remain unverified on the hosted release. [Live site](https://p01--eventguard-web--yj6px6vgv576.code.run/) |

### Billing audit

The operator previously confirmed the Developer Sandbox plan in the dashboard. The team endpoint was unavailable to the current CLI context, so the active subscription and remaining allowance could not be independently refreshed. The public Sandbox allowance is advertised as up to $20 monthly. The credit API returned $0 customer balance and $0 pending **credits**. Pending or unbilled payable amounts, provider/card deductions, and a hard account-level zero-payable cap were not verified. The invoice API returned zero **finalized invoices**. Northflank documents hourly usage refreshes and automatic collection under its general billing-threshold rules. Those rules do not establish how this account behaves when Sandbox allowance runs out. [Pricing](https://northflank.com/pricing) · [Billing API](https://northflank.com/docs/v1/api/billing-api) · [Usage freshness](https://northflank.com/docs/v1/application/billing/monitor-spending) · [Billing thresholds](https://northflank.com/docs/v1/application/billing/billing-thresholds)

| Operation | Time (IST) | Usage before | Usage after | Remaining allowance | Estimated added resource consumption | Pending payable | Actual deductions | Evidence and freshness | Safety |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Initial account snapshot | 15 Dec, 17:00:11 | Unavailable before snapshot | $0.00 metered, 119 build seconds | Unavailable | Read-only query | Unverified | Unverified | Authenticated usage and credit APIs, hourly meter | PASS for reading |
| Service, invoice and live preflight | 15 Dec, 17:00–17:02 | $0.00 metered, 119 build seconds | $0.00 metered, 119 build seconds | Unavailable | Read-only inspections and two bounded HTTPS GETs | Unverified | Unverified | Authenticated services, metrics and invoices API, zero finalized invoices | PASS for reading |
| Core and Web builds, deploy and seed | Stopped in preflight | Latest $0.00 metered | None run. Final meter snapshot at 17:01:51 showed $0.00 | Unavailable | Builder is 4 vCPU / 16 GiB per build. Duration, account-specific payable amount and overage behaviour are unverified. | Unverified | Unverified | Public list rates, configured builder and hourly API data | STOP |

The final meter reported 8.97 vCPU-hours, 21.57 GiB-hours of memory, 151.66 GiB-hours of storage and 181,125 aggregate runtime seconds for the month to date. At the current allocations, a full 31-day baseline is about 372 vCPU-hours, 930 GiB-hours of memory and 4,464 GiB-hours of database storage. At published list rates that is approximately $14.65 for baseline compute and disk, excluding builds, traffic, and other variable usage. For scale, two one-minute builds on the 4 vCPU / 16 GiB builder would add 0.133 vCPU-hours and 0.533 GiB-hours of memory, about $0.007 at public compute list rates. The one-minute duration is illustrative. Neither number is an account quote or proof of remaining free headroom.

The rollout stays on hold until Northflank confirms both builds and the requested rollout are included for this account, and that allowance exhaustion cannot trigger a charge without an explicit plan upgrade.

## Verified cloud configuration and Web-only rollout (15–16 December 2026 IST)

> [!NOTE]
> The earlier preflight note above (`e4e3827`) was superseded when both `eventguard-core` and `eventguard-web` were subsequently updated to `5efb9671f966e579e633933efa4e1063dc935e21` with `EVENTGUARD_RECRUITER_CALCULATIONS=1` and the cloud database seeded (`16` events, `2` active anomaly alerts).

With explicit operator approval, a minimal-cost **Web-only** rollout updated `eventguard-web` to `85c5f27597ff5c41fa0437fae0636fee964ed9b6` while leaving `eventguard-core` (`5efb967`), PostgreSQL (`eventguard-postgres`), secrets, ports, compute plans, and `disabledCI: true` untouched.

| Item | Verified live state |
| --- | --- |
| `eventguard-core` | Commit `5efb9671f966e579e633933efa4e1063dc935e21`, build `futuristic-fact-8262` (rollback `spiky-surprise-4498` preserved), `nf-compute-20` (1 instance), private port `8000`, `EVENTGUARD_RECRUITER_CALCULATIONS=1`, `startup`/`readiness`/`liveness` probes passing (`restartCount: 0`), `41.86%` CPU, `72.03%` memory. |
| `eventguard-web` | Commit `85c5f27597ff5c41fa0437fae0636fee964ed9b6`, build `heroic-airport-1380` (18s build; rollbacks `quack-peace-354` and `bustling-scale-9875` preserved), deployment `6b218f6e39fac2921c7423d3`, `nf-compute-10` (1 instance), public port `8080`, private port `8081` (`public: false`), `readiness` and `liveness` HTTP 200 on `/frontend-health` (`restartCount: 0`), `0.86%` CPU, `7.86%` memory. |
| PostgreSQL (`eventguard-postgres`) | Running, `16` synthetic events (`15` delivered, `1` failed), `2` metric windows, `2` active anomaly alerts, `1` destination circuit (`CLOSED`). Unchanged after all live browser tests. |
| Public & Testing Lab checks | [Live site](https://p01--eventguard-web--yj6px6vgv576.code.run/) · [Testing Lab](https://p01--eventguard-web--yj6px6vgv576.code.run/#lab). Playwright passed all `14` groups and `49` scenarios on desktop and `390x844` mobile, confirmed removal of the `Recorded EventGuard run` panel, direct final evidence display, dynamic synchronization across Overview, Events, Metrics, and Anomaly Alerts, `Reset session demo`, tab isolation, reload reset, virtual clock, and live calculations (`window-eligible`, `retry-above-cap`, `signature-valid` returned HTTP 200). |
| Security checks | Public `GET /api/lab`, spoofed `X-EventGuard-Local-Proxy`, `GET /api/auth/session`, `POST /api/auth/login`, `POST /api/lab/runs`, and `POST /api/events/<uuid>/retry` returned `404`; `POST /api/events` returned `405`. |
| Billing & usage snapshot | Before and after Web rollout: credit balance `$0` (`available: 0`, `pending: 0`), finalized invoices `[]`, monthly metered usage `$0.00` (`13.57` vCPU-hours, `32.68` GiB-hours memory, `205.66` GiB-hours storage, `205` pre-rollout build seconds; the 18s `heroic-airport-1380` build is subject to Northflank's hourly meter refresh lag). |
| Known edge case | In `85c5f27`, `docker/northflank-nginx.conf.template` used `[a-z-]{1,32}`, so `temporary-503` and `permanent-400` returned Nginx `404` on the hosted release. Updated locally to `[a-z0-9-]{1,32}` and verified all 10 live calculation cases (`200`), invalid cases (`404`), and security checks in Docker; Web redeployment awaits operator approval. |

## Optional public visitor analytics

EventGuard can send public recruiter page visits to the free hosted [GoatCounter](https://www.goatcounter.com/) service. The integration is disabled unless a valid public GoatCounter site code is provided. It does not require an extra Northflank service, database or plan change.

1. Create a free GoatCounter account and verify the account email. Choose a site code you control (the part before `.goatcounter.com`). Keep the analytics dashboard private. The site code is publicly observable and is not a password or API token.
2. In the existing `eventguard-web` service, set the runtime environment variable `EVENTGUARD_GOATCOUNTER_SITE` to that site code, without a URL or path. Leave Core and its configuration unchanged.
3. Build and deploy only the Web image from the approved Git commit using `/docker/northflank-web.Dockerfile` with build context `/`. Keep `nf-compute-10`, one instance, port 8080 public, 8081 private, and CI/CD disabled. Check the existing zero-payable billing gate before triggering a cloud build. Store the prior working build for rollback.
4. Open the public HTTPS URL and check that the mode script reports the configured site code. In browser developer tools, confirm that the public page loads `https://gc.zgo.at/count.js` asynchronously and sends a counting request to the chosen GoatCounter site. Check the private forwarded operator page and verify neither request occurs. Confirm the site still loads if the analytics script is blocked.
5. Sign in to the GoatCounter dashboard to view visits, countries, referrals, and devices. Count estimates begin at activation. GoatCounter groups repeated visits to the same path into eight-hour sessions; it cannot determine the exact number of distinct people over the life of the site. Network blocks and browser privacy controls can also reduce recorded visits. Historical Nginx access logging was disabled, so historical unique visitor counts cannot be recovered reliably. See [sessions and visitors](https://www.goatcounter.com/help/sessions) and [privacy](https://www.goatcounter.com/help/privacy).
6. To disable tracking, remove or clear `EVENTGUARD_GOATCOUNTER_SITE` and restart the Web service. No database cleanup is needed. If rollback is required, deploy the previous Web build.

**Local verification:** 25 frontend tests passed, Vite and the production Web Docker image built successfully. Docker gateway smoke tests using synthetic credentials verified configured, unset and unsafe site values at the 0.1 vCPU / 256 MiB Web profile. All three health checks returned 200 and the private mode script never included the analytics site code. No hosted analytics account or cloud deployment was verified yet.

### Hosted analytics activation — 18 December 2026

- Public site code `barath` was configured on `eventguard-web`. The approved analytics release `9c98c8619962164b4f94a9e251a2461778b07c04` was built once (`bold-geese-124`, successful) and deployed on the existing `nf-compute-10` service. The previous build `heroic-airport-1380` remains the rollback build. The Core release `5efb967`, database, secret files, compute plans and ports were preserved; CI remained disabled.
- Manual build command (combined service requires SHA only): `northflank start service build --projectId default --serviceId eventguard-web --input '{"sha":"9c98c8619962164b4f94a9e251a2461778b07c04"}'`. Deployment selection used `northflank update service deployment --projectId default --serviceId eventguard-web --input '{"internal":{"buildId":"bold-geese-124"}}'`. Earlier CLI requests with incompatible identifier combinations were rejected with HTTP 400 before creating a build or changing deployment.
- Actual browser verification: the public dashboard rendered, the GoatCounter script returned HTTP 200, and the counting endpoint returned HTTP 200. The private listener's mode script contained no GoatCounter configuration. Public health and dashboard summary returned 200, operator Lab and authentication session routes returned 404. The analytics owner dashboard count itself was not inspected; the test visit may appear or be filtered by the provider.
- Northflank usage checks before, during and after rollout were USD 0.00 metered; the final read at 13:04:06 UTC reported 229 recorded build seconds, which had not yet reflected the newly completed build. The published Sandbox allowance and existing allocation supported the projected zero-payable rollout; delayed billing or future deductions cannot be ruled out by the meter alone.
- [Private analytics dashboard](https://barath.goatcounter.com/) · [EventGuard public site](https://p01--eventguard-web--yj6px6vgv576.code.run/).

### Replacement with Cloudflare Web Analytics — local verification

The operator reported that the GoatCounter dashboard still showed zero visits after manual browsing and preferred a different analytics interface. GoatCounter's HTTP 200 counting response did not prove that the visit was recorded. The original activation above is retained as historical evidence.

The replacement uses free [Cloudflare Web Analytics](https://developers.cloudflare.com/web-analytics/get-started/) with the existing Northflank hostname. No DNS or CDN changes are required. After adding the hostname in Cloudflare Web Analytics, copy the public beacon site token (not a Cloudflare API token or account credential) and configure `EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN` on the existing Web service. Remove `EVENTGUARD_GOATCOUNTER_SITE` when applying the replacement. The frontend checks HTTPS and recruiter mode, loads only the Cloudflare beacon and tracks full page entries with SPA measurement disabled. Cloudflare measures visits in accordance with its metric definition; the total is not a verified count of distinct people. See [metric definitions](https://developers.cloudflare.com/web-analytics/data-metrics/high-level-metrics/).

Verified 25 frontend tests and both the isolated Vite and production Docker Web builds. Docker gateway smoke checks passed with configured, empty and invalid tokens; public configuration was as expected and private analytics remained disabled. The release was tested using an isolated copy of committed application code plus the analytics changes, excluding an unrelated unfinished Metrics page edit in the developer working tree. Live activation is pending the site's public token and the usual billing review.
