# Local dashboard without Nginx

FastAPI now serves the React build, signed webhook endpoint and live dashboard on one local port. The four delivery workers and PostgreSQL queue are unchanged. This removes one running container. The separate Northflank configuration still uses its existing public read-only and private operator paths. Do not publish this local entry point to the internet.

## Upgrade an existing Milestone 22 checkout

Use PowerShell in the project root. Back up the database and keep the secret files. Stop the old Compose stack before applying the patch so the old frontend releases port 8080. Leave the database volume in place.

```powershell
docker compose down
git apply --check From22.patch
# Continue only if the check succeeded.
git apply From22.patch
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
Invoke-RestMethod http://127.0.0.1:8080/api/health
```

If you already applied the patch while the previous frontend was running, stop only the old eventguard-local frontend container before rebuilding. Keep your usual Testing Lab and demo fault flags. Rebuilding the shared Python image now includes a Node build stage. Node is absent from the final runtime image.

Sign in at http://127.0.0.1:8080. A 404 on the home page may mean the Docker runtime uses a different host address from the default bridge. Check the Docker networking setup before relying on this configuration. The server rejects unknown peers and unsupported hostnames. Do not expose the service on all host interfaces. Native development through Vite and the original API remains available.

To roll back an unmodified upgrade, run docker compose down, reverse the same patch with git apply -R after checking it with git apply --check -R, then rebuild. This local web change has no new database migration.

## What changed

- docker/python.Dockerfile builds React. compose.yaml publishes only the backend on the host loopback address. The old local frontend image definition, configuration and startup script were removed.
- backend/app/local_web.py serves the built files and maps /api/events to /events inside the same process. Auth keeps its existing /api/auth paths. The API still checks webhook signatures, request size, upload time, login sessions and origin. Browser requests for live updates reach the existing stream handler directly.
- backend/app/auth.py recognises an internal flag set after the Docker bridge address is checked. No client header can set it. The local backend no longer mounts a proxy token.
- scripts/verify_docker.mjs checks schema version 0010. The SSE benchmark skips explicitly named ping frames, just like the browser.

## Decision

Removing the local proxy simplifies deployment. The earlier trials showed lower dashboard memory use with direct requests. Webhook acceptance speed varied across trials and the median favored Nginx. The comparison excluded serving React files and does not measure the speed of this combined build. A backend restart now also interrupts the page server.

## Interview practice

1. Why can the page and API share a port? They use different paths. The same application decides whether to return a file or run an API handler.
2. How are duplicates handled? The same signed event identity maps to one stored event. The receiver also protects order creation.

Practice on a disposable local stack. Open the dashboard, submit a signed example twice and check the number of orders.

## Local evidence

The built React dashboard ran under Chromium with native Uvicorn and a disposable PostgreSQL database. Two signed submissions of one synthetic payment produced one delivery attempt and one order. Four workers appeared and Pending changed to Delivered over a single HTTP 200 SSE connection without reloading.

The dashboard benchmark ran against the new web entry point using /api/dashboard/stream. Separate trials received 100/100, 500/500 and 1,000/1,000 updates using one authenticated login and view. Last-viewer delays were 0.603, 0.932 and 1.197 seconds. All shared feeds closed. Each trial simulated a database change. The 15,000 connection target remains untested.

The React build and 27 frontend tests passed. The initial backend run had 249 passes and three model failures. A focused run with the model's pinned NumPy and scikit-learn versions passed 23 checks including all five local web tests. The prior original-model version assertion still failed. Compose service wiring was checked from YAML. Docker was unavailable, so real Docker bridge routing and image startup remain unverified.
