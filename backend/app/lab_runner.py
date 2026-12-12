import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID, uuid4

import httpx

from backend.app.lab_evidence import evidence, summarize
from backend.app.lab_settings import MAX_RUN_SECONDS, RunOptions, destination, payment_for, token_headers
from source.webhook import signed_json


logger = logging.getLogger(__name__)
TERMINAL = ("PASSED", "FAILED", "INCOMPLETE", "CANCELLED")
EVENT_TERMINAL = ("DELIVERED", "FAILED")


class Incomplete(Exception):
    pass


class StopRun(Exception):
    pass


@dataclass
class LabRun:
    options: RunOptions
    id: UUID = field(default_factory=uuid4)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    deadline: float = field(default_factory=lambda: monotonic() + MAX_RUN_SECONDS)
    status: str = "RUNNING"
    stage: str = "Preparing experiment"
    finished_at: datetime | None = None
    stop: bool = False
    action_busy: bool = False
    action: str | None = None
    probe: list = field(default_factory=list)
    submissions: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    events: list = field(default_factory=list)
    windows: list = field(default_factory=list)
    snapshots: dict = field(default_factory=dict)
    fault: dict | None = None
    renew_at: float = 0
    sequence: int = 0
    cleanup: str = "No lab fault set"

    @property
    def source(self):
        return f"testing-lab-{self.id.hex}"

    def view(self):
        return {
            "id": self.id, "source": self.source, "options": self.options,
            "started_at": self.started_at, "finished_at": self.finished_at,
            "status": self.status, "stage": self.stage, "action": self.action,
            "events": self.events, "summary": summarize(self.events, self.submissions),
            "submissions": self.submissions, "probe": self.probe, "checks": self.checks,
            "windows": self.windows, "snapshots": self.snapshots, "cleanup": self.cleanup,
        }

    def check(self, label, passed, observed):
        self.checks.append({"expected": label, "passed": bool(passed), "observed": observed})

    async def refresh(self):
        self.events = await asyncio.to_thread(evidence, self.source)

    async def tick(self, delay=.22):
        if self.stop:
            raise StopRun()
        if monotonic() >= self.deadline:
            raise Incomplete("The demonstration reached its time limit. Review the recorded evidence.")
        if self.fault and monotonic() >= self.renew_at:
            await self.set_fault(self.fault)
        await asyncio.sleep(delay)

    async def until(self, condition, stage, state="WAITING_WORKER"):
        self.status, self.stage = state, stage
        while True:
            await self.tick()
            await self.refresh()
            result = condition()
            if result:
                return result

    async def set_fault(self, fault):
        # Track a set before sending it, so a lost response still triggers owned cleanup.
        if fault["mode"] != "normal":
            self.fault = fault
            self.cleanup = "Lab fault active"
        try:
            async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
                response = await client.post(
                    destination().removesuffix("/demo/receive") + "/demo/lab-fault",
                    json={"owner": str(self.id),
                          "fault": {"mode": "normal"} if fault.get("wide") else fault,
                          "wide_mode": fault["mode"] if fault.get("wide") else None},
                    headers=token_headers(),
                )
                if response.status_code == 409:
                    raise Incomplete("The receiver fault belongs to another operation.")
                response.raise_for_status()
        except (httpx.HTTPError, OSError, ValueError) as error:
            raise Incomplete("The private receiver control is unavailable. Check the receiver and demo configuration.") from error
        self.renew_at = monotonic() + 10
        if fault["mode"] == "normal":
            self.fault = None
            self.cleanup = "Receiver restored to normal"

    async def release(self):
        if self.fault:
            await self.set_fault({"mode": "normal"})

    async def submit(self, client, body, *, wire=None):
        if self.stop:
            raise StopRun()
        self.status, self.stage = "RUNNING", "Submitting payment through the intake API"
        response = await client.post("/events", **(signed_json(body) if wire is None else wire))
        self.submissions.append({"request": body, "status": response.status_code, "response": response.json()})
        return response

    async def generate(self, client, mode="normal", *, retry_after=None, order=None, invalid=False):
        self.sequence += 1
        body = payment_for(self.source, self.sequence, order=order, invalid=invalid)
        if mode != "normal":
            fault = {"mode": mode, "source": self.source, "event_key": body["event_key"]}
            if retry_after is not None:
                fault["retry_after"] = retry_after
            await self.set_fault(fault)
        response = await self.submit(client, body)
        if response.status_code != 202:
            self.check("Intake HTTP 202", False, response.status_code)
            raise Incomplete("Payment could not be accepted.")
        return response.json()["event_id"]

    def event(self, event_id=None):
        return next((e for e in self.events if e["id"] == event_id), None) if event_id else (
            self.events[-1] if self.events else None
        )

    async def wait_event(self, event_id, condition, stage, state="WAITING_WORKER"):
        def check():
            event = self.event(event_id)
            return event if event and condition(event) else None
        return await self.until(check, stage, state)

    async def first(self, event_id):
        return await self.wait_event(event_id, lambda e: e["attempts"] and e["attempts"][0]["finished_at"],
                                     "Waiting for the first completed delivery attempt")

    async def terminal(self, event_id, minimum=1, state="WAITING_WORKER", stage="Waiting for worker"):
        return await self.wait_event(
            event_id, lambda e: e["status"] in EVENT_TERMINAL and len(e["attempts"]) >= minimum,
            stage, state,
        )


async def execute(run, app):
    from backend.app.lab_scenarios import demonstrate

    final = "INCOMPLETE"
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
        ) as client:
            await demonstrate(run, client)
        final = "PASSED" if run.checks and all(check["passed"] for check in run.checks) else "FAILED"
        run.stage = "Verification completed"
    except StopRun:
        final = "CANCELLED"
        run.stage = "Cancelled. Already accepted payments can still be delivered."
    except Incomplete as error:
        run.stage = str(error)
    except Exception:
        logger.exception("Testing Lab run %s failed", run.id)
        run.stage = "Experiment stopped because an application dependency failed. Check the backend log."
    finally:
        run.action = None
        try:
            await run.release()
        except Incomplete:
            run.cleanup = "Owned fault could not be cleared. Its short receiver lease expires automatically."
            if final == "PASSED":
                final = "INCOMPLETE"
        try:
            await run.refresh()
        except Exception:
            logger.warning("Could not refresh final evidence for Testing Lab run %s", run.id)
        run.finished_at = datetime.now(UTC)
        run.status = final
