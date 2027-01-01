"""Private dashboard streams. One producer per operator and visible query per API process."""
import asyncio
import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.orm import Session

from backend.app import auth, database, monitoring, testing_lab
from backend.app.monitoring import Filter, PageLimit, PageOffset
from backend.app.monitoring_schemas import EventStatus

async def require_local(request: Request):
    auth.require_local(request)


router = APIRouter(dependencies=[Depends(require_local)])
View = Literal["overview", "events", "alerts", "metrics", "detail", "run"]
MAX_VIEWS = 64
BROADCAST_BATCH = 48
BATCH = object()
MAX_WINDOWS = 3840
KEEPALIVE = b"event: ping\ndata: {}\n\n"


async def operator(request: Request):
    token = request.cookies.get(auth.session_cookie_name())
    if not token:
        raise auth.unauthorized()
    # Share only a pending file read. Verify every cookie and expiry independently.
    state = request.app.state
    task = state.account_read
    if task is None or task.done():
        async def load():
            try:
                return await asyncio.to_thread(auth.load_account)
            finally:
                state.account_read = None

        task = state.account_read = asyncio.create_task(load())
    settings = await asyncio.shield(task)
    account, started, active = auth.verify_session(token, auth.session_now(), settings)
    return account.username, min(started + auth.ABSOLUTE_SECONDS, active + auth.IDLE_SECONDS)


def database_view(view, params):
    # Return the connection before sleeping or waiting for a browser to read.
    with Session(database.engine) as session:
        if view == "detail":
            return monitoring.event_detail(params["id"], session)
        if view == "events":
            return monitoring.list_events(session, **params)
        if view == "alerts":
            return monitoring.list_alerts(session, **params)
        end = datetime.now(UTC).replace(second=0, microsecond=0)
        page = monitoring.list_metrics(session, destination=params["destination"],
                                          start_at=end - timedelta(hours=1), end_at=end,
                                          limit=MAX_WINDOWS if view == "overview_batch" else 60)
        if view == "overview_batch" and page.has_more:
            raise HTTPException(503, "Overview capacity exceeded.", headers={"Retry-After": "2"})
        windows = page.items
        if view == "metrics":
            return windows
        result = {
            "summary": monitoring.dashboard_summary(session),
            "events": monitoring.list_events(session, limit=5).items,
            "alerts": monitoring.list_alerts(session, active=True, limit=3).items,
            "windows": windows,
            "circuits": monitoring.list_circuits(session),
        }
        return encode_batch(result) if view == "overview_batch" else result


def encode_batch(data):
    # Only windows are filtered. Never store keys supplied by arbitrary viewers.
    rows = data.pop("windows")
    groups = defaultdict(list)
    for row in rows:
        if len(groups[row.destination]) < 60:
            groups[row.destination].append(row)
    groups[None] = rows[:60]
    groups[""] = []  # empty filter is invalid, so this represents any unknown destination
    common = jsonable_encoder(data)
    return {key: b"data: " + JSONResponse({**common, "windows": jsonable_encoder(items)}).body + b"\n\n"
            for key, items in groups.items()}


async def snapshot(app, username):
    cache = app.state.overview_cache
    clock = asyncio.get_running_loop().time
    if username in cache and clock() < cache[username][0]:
        return cache[username][1]
    frames = await shared_overview(app, username, BATCH)
    if len(cache) >= MAX_VIEWS:
        cache.pop(next(iter(cache)))
    cache[username] = (clock() + 1, frames)
    return frames


class Feed:
    """Slow clients keep only the newest snapshot, never a backlog."""
    def __init__(self):
        self.listeners = set()
        self.latest = None

    def publish(self, frame, listeners=None):
        for queue in self.listeners if listeners is None else listeners:
            if queue.full():
                if frame == KEEPALIVE:
                    continue
                queue.get_nowait()
            queue.put_nowait(frame)

    async def broadcast(self, frame):
        # Yield between groups so incoming webhook requests can run too.
        # New subscribers get self.latest directly while this snapshot drains.
        listeners = tuple(self.listeners)
        for start in range(0, len(listeners), BROADCAST_BATCH):
            if start:
                await asyncio.sleep(0.002)
            self.publish(frame, listeners[start:start + BROADCAST_BATCH])

    async def produce(self, app, view, params, username):
        last_sent = 0
        try:
            while True:
                if view == "run":
                    testing_lab.require_enabled()
                    run = getattr(app.state, "lab_run", None)
                    if run is None or run.id != params["id"]:
                        break
                    data = run.view()
                elif view == "overview":
                    frame = await snapshot(app, username)
                else:
                    data = await asyncio.to_thread(database_view, view, params)
                if view != "overview":
                    frame = b"data: " + JSONResponse(jsonable_encoder(data)).body + b"\n\n"
                now = asyncio.get_running_loop().time()
                if frame != self.latest:
                    self.latest = frame
                    await self.broadcast(frame)
                    last_sent = now
                elif now - last_sent >= 5:
                    await self.broadcast(KEEPALIVE)
                    last_sent = now
                await asyncio.sleep(0.5 if view in ("detail", "run") else 1)
        except HTTPException:
            pass  # The normal REST fallback reports missing runs and events.
        except Exception:
            logging.getLogger(__name__).exception("Dashboard feed failed for %s", view)
        finally:
            self.publish(None)


async def subscribe(app, username, expires, view, params):
    feeds = app.state.live_feeds
    key = (username, view, () if view == "overview" else tuple(sorted(params.items())))
    feed = feeds.get(key)
    if feed is None:
        if len(feeds) >= MAX_VIEWS:
            return
        feed = feeds[key] = Feed()
        feed.task = asyncio.create_task(feed.produce(app, view, params, username))
    queue = asyncio.Queue(maxsize=1)
    feed.listeners.add(queue)
    if feed.latest is not None:
        queue.put_nowait(feed.latest)
    try:
        while (remaining := expires - auth.session_now()) > 0:
            try:
                frame = await asyncio.wait_for(queue.get(), timeout=remaining)
            except TimeoutError:
                return
            if frame is None or auth.session_now() >= expires:
                return
            if isinstance(frame, dict):
                frame = frame.get(params["destination"], frame[""])
            yield frame
    finally:
        feed.listeners.discard(queue)
        if not feed.listeners:
            del feeds[key]
            feed.task.cancel()


@router.get("/dashboard/stream", response_class=StreamingResponse)
async def stream(request: Request, view: View, identity=Depends(operator),
                 item_id: UUID | None = None, destination: Filter = None,
                 status: EventStatus | None = None, source: Filter = None, event_type: Filter = None,
                 active: bool | None = None, model_version: Filter = None,
                 limit: PageLimit = 10, offset: PageOffset = 0):
    if view in ("detail", "run"):
        if item_id is None:
            raise HTTPException(422, "Choose an event or run.")
        if view == "run":
            testing_lab.require_enabled()
            testing_lab.find(request, item_id)
        params = dict(id=item_id)
    elif view == "events":
        params = dict(status=status, source=source, event_type=event_type, limit=limit, offset=offset)
    elif view == "alerts":
        params = dict(active=active, model_version=model_version, limit=limit, offset=offset)
    else:
        params = dict(destination=destination)
    return StreamingResponse(subscribe(request.app, *identity, view, params), media_type="text/event-stream",
                             headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"})


async def shared_overview(app, username, destination):
    # Only overlap work for the same private view. Keep no completed snapshots.
    reads = app.state.overview_reads
    key = (username, destination)
    task = reads.get(key)
    if task is None:
        async def load():
            try:
                if destination is BATCH:
                    return await asyncio.to_thread(database_view, "overview_batch", {"destination": None})
                return await asyncio.to_thread(database_view, "overview", {"destination": destination})
            finally:
                reads.pop(key, None)

        task = reads[key] = asyncio.create_task(load())
    # One browser closing its tab must not cancel the other readers.
    return await asyncio.shield(task)


@router.get("/dashboard/overview")
async def overview(request: Request, identity=Depends(operator), destination: Filter = None):
    username, expires = identity
    frames = await snapshot(request.app, username)
    if auth.session_now() >= expires:
        raise auth.unauthorized("Session expired.")
    return Response(frames.get(destination, frames[""])[6:-2], media_type="application/json",
                    headers={"Cache-Control": "private, no-store"})
