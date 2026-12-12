import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request

from backend.app.auth import require_dashboard_session, require_local, require_same_origin
from backend.app.lab_runner import LabRun, TERMINAL, execute
from backend.app.lab_settings import RunOptions, destination, token_headers


router = APIRouter(prefix="/lab", tags=["testing lab"],
                   dependencies=[Depends(require_local), Depends(require_dashboard_session)])


def require_enabled():
    if os.getenv("EVENTGUARD_TESTING_LAB") != "1":
        raise HTTPException(404, "Testing Lab is disabled.")


mutations = [Depends(require_enabled), Depends(require_same_origin)]


def current(request):
    return getattr(request.app.state, "lab_run", None)


def find(request, run_id):
    run = current(request)
    if run is None or run.id != run_id:
        raise HTTPException(404, "Run state is unavailable. If the backend restarted, the run was interrupted. "
                            "Accepted payments remain in Events.")
    return run


async def receiver_state():
    try:
        address = destination()
        async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
            reply = await client.get(address.removesuffix("/demo/receive") + "/demo/lab-fault", headers=token_headers())
            reply.raise_for_status()
            return reply.json()
    except (httpx.HTTPError, OSError, ValueError):
        return {"available": False, "mode": None, "owned": False}


@router.get("")
async def availability(request: Request):
    enabled = os.getenv("EVENTGUARD_TESTING_LAB") == "1"
    run = current(request)
    return {
        "enabled": enabled,
        "destination": destination() if enabled else None,
        "receiver": await receiver_state() if enabled else None,
        "run": run.view() if enabled and run else None,
    }


@router.post("/runs", status_code=202, dependencies=mutations)
async def start(options: RunOptions, request: Request):
    if current(request) and current(request).status not in TERMINAL:
        raise HTTPException(409, "A demonstration is already running.")
    receiver = await receiver_state()
    if not receiver["available"]:
        raise HTTPException(503, "Receiver demo control is unavailable.")
    if receiver["mode"] != "normal":
        raise HTTPException(409, "The receiver already has an active fault. Reset its owner or wait for expiry.")
    if current(request) and current(request).status not in TERMINAL:
        raise HTTPException(409, "A demonstration is already running.")
    run = LabRun(options)
    request.app.state.lab_run = run
    request.app.state.lab_task = asyncio.create_task(execute(run, request.app))
    return run.view()


@router.get("/runs/{run_id}", dependencies=[Depends(require_enabled)])
async def progress(run_id: UUID, request: Request):
    return find(request, run_id).view()


@router.post("/runs/{run_id}/cancel", dependencies=mutations)
async def cancel(run_id: UUID, request: Request):
    run = find(request, run_id)
    if run.status not in TERMINAL:
        run.stop = True
    return run.view()


@router.post("/reset", dependencies=mutations)
async def reset(request: Request):
    # Let the active task perform cleanup after its current operation settles.
    run = current(request)
    if run and run.status not in TERMINAL:
        run.stop = True
        return {"message": "Stopping the demonstration and releasing its owned fault."}
    if run and run.fault:
        from backend.app.lab_runner import Incomplete
        try:
            await run.release()
        except Incomplete as error:
            raise HTTPException(409, str(error)) from error
    state = await receiver_state()
    if not state["available"]:
        raise HTTPException(503, "Could not verify receiver mode.")
    if state["mode"] != "normal":
        raise HTTPException(409, "The fault belongs to another operation.")
    return {"message": "Receiver is in normal mode."}


@router.post("/runs/{run_id}/verify", dependencies=mutations)
async def verify(run_id: UUID, request: Request):
    """Invoke the actual authenticated reservation route for the selected evidence check."""
    run = find(request, run_id)
    if not run.action or run.probe or run.stop or run.action_busy or run.status in TERMINAL:
        raise HTTPException(409, "This run has no pending verification action.")
    run.action_busy = True
    try:
        event = run.event()
        if not event:
            raise HTTPException(409, "The payment is not ready for verification.")
        attempt_count = event["attempt_count"]
        action = run.action
        if action == "budget_probe" and (attempt_count != 8 or event["manual_retry_count"] != 2):
            raise HTTPException(409, "The budget demonstration has not reached its final state.")
        if action == "hold_probe":
            hold = event["retry_not_before"]
            if not hold or datetime.fromisoformat(hold) <= datetime.now(UTC) + timedelta(seconds=3):
                raise HTTPException(409, "The early-retry window expired. Use a fresh demonstration.")
        origin = str(request.base_url).rstrip("/")
        headers = {"origin": origin, "cookie": request.headers.get("cookie", "")}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=request.app), base_url=origin, headers=headers,
        ) as client:
            async def send(label, count):
                body = {"expected_attempt_count": count}
                response = await client.post(f"/events/{event['id']}/retry", json=body)
                return {"label": label, "request": body, "status": response.status_code, "response": response.json()}
            if action == "race":
                stale = await send("Stale request", attempt_count - 1)
                first, second = await asyncio.gather(send("Request A", attempt_count), send("Request B", attempt_count))
                run.probe[:] = [first, second, stale]
            else:
                run.probe[:] = [await send("Attempt nine" if action == "budget_probe" else "Early retry", attempt_count)]
        return run.view()
    finally:
        run.action_busy = False
