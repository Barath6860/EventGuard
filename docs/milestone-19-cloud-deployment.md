# Milestone 19 — Northflank deployment

**Project:** EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

**Status:** Cloud configuration prepared. Northflank service plan, full payable amount, and an external HTTPS deployment still require verification. The repository's local Compose and native database paths remain available.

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

Verify the public certificate and DNS from a separate network, browse events, attempt details, metrics, alerts and circuit state, and verify public requests to login, retry, sign, or run the Lab fail. Record Northflank resource graphs during cold start and seed activity. Verify an actual core restart, stored records after restart, and the account's payable amount. Check logs and storage growth through project monitoring. Use bounded retention options only if included. Keep both services on the previous known-good build during investigation of a failed upgrade.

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

The local measurements support the combined Python core for the first Northflank deployment. Actual Northflank billing, external HTTPS, Northflank private forwarding, and hosted runtime resource use remain unverified. There is no public URL yet. [Raw capped preview results](milestone-19-local-check.json).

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

The earlier 512 MiB web profile measured 386.12 ms API P95, compared with 705.78 ms here. These end-to-end samples took place in separate runs with concurrent seeding, so they do not isolate the effect of changing the web plan. This supports selecting the smaller web plan for the tested audience. Its availability in the Northflank preview and the enforced ₹0 cap remain release gates. No resource has been provisioned and no cloud price or performance claim is inferred from the local run.

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_northflank_local --extended --small-web --openssl openssl --output docs/milestone-19-small-web-check.json
```

[Small-web rehearsal evidence](milestone-19-small-web-check.json) · [Cold asset timings](milestone-19-small-web-assets.json).
