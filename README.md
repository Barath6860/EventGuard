# EventGuard

EventGuard accepts synthetic payment events, delivers webhooks with durable retries, prevents duplicate receiver business effects, and shows delivery and anomaly evidence in a React dashboard.

## Local Docker setup

For the first run, install Docker Desktop with Linux containers and start it. From PowerShell in the project root, verify that `docker version` lists a Server. Create the private local secrets and build the images:

~~~powershell
python -m scripts.setup_docker
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d --build
~~~

For everyday startup, start Docker Desktop, open PowerShell in the same project root and run:

~~~powershell
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d
~~~

Open [EventGuard](http://127.0.0.1:8080) and sign in as **operator** with the password you created. The demo flags enable the local Testing Lab and receiver fault simulator in that PowerShell session.

| Command | Purpose |
| --- | --- |
| `docker compose down` | Stop and remove the project's containers and networks. It retains the database volume. |
| `docker compose up -d --build` | Rebuild changed application images and start in the background. |
| `docker compose ps -a` | Show active containers and the exited migration job. |
| `docker compose logs -f` | Follow the service logs. Press Ctrl+C to stop following. |

**Avoid `docker compose down -v` for routine shutdown. It can delete the persistent database volume.**

The Docker database is `eventguard_docker`. Windows development and test databases use the separate native workflow. [Docker walkthrough and verification evidence](docs/milestone-17.md).

Signed intake and the synthetic payment sender are covered in the [HMAC guide](docs/milestone-17c-hmac.md).

## Native Windows setup

The existing [Milestone 15 instructions](docs/milestone-15.md#run-locally-in-powershell) cover running FastAPI, the worker, the receiver, and Vite directly on Windows.

## Experiment evidence

The [Milestone 16 report](docs/milestone-16.md) links the raw reliability results, performance graphs, and placement interview practice. [Testing Lab walkthroughs](docs/interview-demos/00_README.md).
