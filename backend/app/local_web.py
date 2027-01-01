"""One loopback-only HTTP entry point for the built dashboard and local API."""
from ipaddress import IPv4Address, ip_address
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse
from starlette.staticfiles import StaticFiles

from backend.app.limits import bounded_body
from backend.app.runtime import in_cloud, in_container

ROUTES = {"auth", "events", "metrics", "alerts", "dashboard", "health", "lab"}


def bridge_address():
    # Docker translates host loopback traffic to its bridge address. Never
    # trust arbitrary private IP ranges or forwarded headers from the client.
    if in_container() and not in_cloud():
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[1] == "00000000" and fields[2] != "00000000":
                return IPv4Address(bytes.fromhex(fields[2])[::-1])
    return None


class LocalWeb:
    def __init__(self, api, directory):
        self.api = api
        self.bridge = bridge_address()
        self.index = directory / "index.html"
        if not self.index.is_file():
            raise RuntimeError("Build the dashboard with npm --prefix frontend run build")
        self.static = StaticFiles(directory=directory, html=True)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.api(scope, receive, send)
        if scope["type"] != "http":
            return await send({"type": "websocket.close", "code": 1008})
        request = Request(scope, receive)
        try:
            peer = ip_address(request.client.host) if request.client else None
        except ValueError:
            peer = None
        if not peer or not (peer.is_loopback or peer == self.bridge):
            return await PlainTextResponse("Not found", 404)(scope, receive, send)
        if request.url.hostname not in ("127.0.0.1", "localhost", "::1"):
            return await PlainTextResponse("Invalid host", 421)(scope, receive, send)

        path = scope["path"]
        if path == "/api" or path.startswith("/api/"):
            route = path.removeprefix("/api/").partition("/")[0]
            if route not in ROUTES:
                return await PlainTextResponse("Not found", 404)(scope, receive, send)
            # Auth already includes /api. Strip the prefix for all other routes
            # before admission checks, so the exact same limits still apply.
            target = path if route == "auth" else path[4:]
            scope = {**scope, "path": target, "raw_path": target.encode(),
                     "eventguard.local_bridge": peer == self.bridge}
            if request.method in ("POST", "PUT", "PATCH") and target.rstrip("/") != "/events":
                try:
                    _, body = await bounded_body(request)
                except HTTPException as exc:
                    return await PlainTextResponse(exc.detail, exc.status_code)(scope, receive, send)

                original_receive = receive

                async def replay():
                    nonlocal body
                    if body is None:
                        return await original_receive()
                    chunk, body = body, None
                    return {"type": "http.request", "body": chunk, "more_body": False}

                receive = replay
            return await self.api(scope, receive, send)
        if path == "/health":
            return await self.api(scope, receive, send)
        if path == "/frontend-health":
            return await PlainTextResponse("ok")(scope, receive, send)
        if request.method not in ("GET", "HEAD"):
            return await PlainTextResponse("Method not allowed", 405)(scope, receive, send)
        try:
            await self.static(scope, receive, send)
        except HTTPException as exc:
            if exc.status_code == 404 and "." not in path and "text/html" in request.headers.get("accept", ""):
                return await FileResponse(self.index)(scope, receive, send)
            await PlainTextResponse(exc.detail, exc.status_code)(scope, receive, send)


def create_app():
    if in_cloud():
        raise RuntimeError("Local dashboard cannot run in cloud mode")
    from backend.app.main import app
    return LocalWeb(app, Path(__file__).resolve().parents[2] / "frontend/dist")
