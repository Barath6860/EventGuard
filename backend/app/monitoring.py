from datetime import datetime
from math import ceil
from typing import Annotated, get_args
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, true
from sqlalchemy.orm import Session, aliased

from backend.app.auth import require_dashboard_session, require_local
from backend.app.database import get_session
from backend.app.models import AnomalyAlert, AnomalyScore, DeliveryAttempt, DestinationCircuit, Event, MetricWindow
from backend.app.monitoring_schemas import (
    AlertView, CircuitView, DashboardSummary, EventDetail, EventStatus, EventSummary, MetricWindowView, Page,
    WindowScore, WorkerHealth,
)
from backend.app.runtime import in_cloud
from backend.ml.metrics import FEATURE_COLUMNS, MIN_ATTEMPTS
from backend.worker.circuit import circuit_policy, permits_claim
from backend.worker.heartbeat import worker_counts
from backend.worker.queue import eligible_events


router = APIRouter(tags=["monitoring"], dependencies=[Depends(require_local), Depends(require_dashboard_session)])
DatabaseSession = Annotated[Session, Depends(get_session)]
PageLimit = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=100_000)]
Filter = Annotated[str | None, Query(min_length=1, max_length=128, pattern=r"^[^\x00]+$")]
NOT_FOUND = {404: {"description": "Event ID was not found."}}


@router.get("/dashboard/summary", response_model_exclude_none=True)
def dashboard_summary(session: DatabaseSession) -> DashboardSummary:
    statuses = get_args(EventStatus)
    active_alerts = select(func.count()).select_from(AnomalyAlert).where(AnomalyAlert.active).scalar_subquery()
    counts = [func.count().filter(Event.status == status) for status in statuses]
    row = session.execute(select(*counts, active_alerts).select_from(Event)).one()
    totals = dict(zip(statuses, row[:-1], strict=True))
    summary = DashboardSummary(totals=totals, total_events=sum(totals.values()), active_alerts=row[-1])
    if not in_cloud() and not session.info.get("recruiter"):
        active, expected = worker_counts(session)
        warnings = []
        if not active:
            warnings.append("No recent worker heartbeat. Check the worker service.")
        elif active < expected:
            warnings.append(f"Only {active} of {expected} workers have checked in recently.")
        if totals["FAILED"]:
            warnings.append(f'Failed deliveries to review in Events: {totals["FAILED"]}.')
        summary.workers = WorkerHealth(active=active, expected=expected, warnings=warnings)
    return summary


def circuit_view(session: Session, circuit: DestinationCircuit, now: datetime) -> CircuitView:
    policy = circuit_policy()
    deferred = 0
    if not permits_claim(circuit, now):
        deferred = session.scalar(select(func.count()).select_from(Event).where(
            Event.destination_id == circuit.destination_id, *eligible_events(now)
        ))
    remaining = max(0, ceil((circuit.next_probe_at - now).total_seconds())) if circuit.next_probe_at else 0
    return CircuitView(
        destination_id=circuit.destination_id, state=circuit.state, failure_count=circuit.failure_count,
        failure_threshold=policy.threshold, cooldown_seconds=policy.cooldown_seconds,
        cooldown_remaining_seconds=remaining, opened_at=circuit.opened_at,
        next_probe_at=circuit.next_probe_at, transitioned_at=circuit.transitioned_at,
        probe_until=circuit.probe_until, generation=circuit.generation, deferred_events=deferred,
    )


@router.get("/dashboard/circuits")
def list_circuits(session: DatabaseSession) -> list[CircuitView]:
    now = session.scalar(select(func.clock_timestamp()))
    rows = session.scalars(select(DestinationCircuit).order_by(DestinationCircuit.destination_id))
    return [circuit_view(session, circuit, now) for circuit in rows]


def event_wait_reason(event: Event, circuit: DestinationCircuit | None, now: datetime):
    if event.status not in ("PENDING", "RETRY_SCHEDULED"):
        return None
    if event.retry_not_before and event.retry_not_before > now:
        return "retry_after"
    if event.next_attempt_at and event.next_attempt_at > now:
        return "backoff"
    if circuit is not None and not permits_claim(circuit, now):
        return "circuit"
    return "pickup"


@router.get("/events")
def list_events(
    session: DatabaseSession,
    status: EventStatus | None = None,
    source: Filter = None,
    event_type: Filter = None,
    limit: PageLimit = 25,
    offset: PageOffset = 0,
) -> Page[EventSummary]:
    query = select(Event)
    for column, value in ((Event.status, status), (Event.source, source), (Event.event_type, event_type)):
        if value is not None:
            query = query.where(column == value)

    rows = session.scalars(
        query.order_by(Event.created_at.desc(), Event.id.desc()).offset(offset).limit(limit + 1)
    ).all()
    return Page[EventSummary](items=rows[:limit], limit=limit, offset=offset, has_more=len(rows) > limit)


@router.get("/events/{event_id}", responses=NOT_FOUND)
def event_detail(event_id: UUID, session: DatabaseSession) -> EventDetail:
    # Read the event and its attempts in one statement so worker commits cannot split the snapshot.
    rows = session.execute(
        select(Event, DeliveryAttempt, DestinationCircuit, func.statement_timestamp())
        .outerjoin(DeliveryAttempt, DeliveryAttempt.event_id == Event.id)
        .outerjoin(DestinationCircuit, DestinationCircuit.destination_id == Event.destination_id)
        .where(Event.id == event_id)
        .order_by(DeliveryAttempt.attempt_no)
    ).all()
    if not rows:
        raise HTTPException(404, "Event ID was not found.")
    event, _, circuit, now = rows[0]
    return EventDetail(
        **EventSummary.model_validate(event).model_dump(),
        updated_at=event.updated_at,
        retry_not_before=event.retry_not_before,
        attempts=[attempt for _, attempt, _, _ in rows if attempt is not None],
        destination_id=event.destination_id,
        wait_reason=event_wait_reason(event, circuit, now),
    )


@router.get("/metrics")
def list_metrics(
    session: DatabaseSession,
    destination: Filter = None,
    model_version: Filter = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: PageLimit = 25,
    offset: PageOffset = 0,
) -> Page[MetricWindowView]:
    # Choose a current score per window; stale evidence stays available through the alerts API.
    current_scores = select(AnomalyScore).where(
        AnomalyScore.window_id == MetricWindow.id,
        AnomalyScore.window_revision == MetricWindow.revision,
    ).correlate(MetricWindow)
    if model_version is not None:
        current_scores = current_scores.where(AnomalyScore.model_version == model_version)
    current_score = aliased(AnomalyScore, current_scores.order_by(
        AnomalyScore.scored_at.desc(), AnomalyScore.model_version
    ).limit(1).lateral())

    query = select(MetricWindow, current_score).outerjoin(current_score, true()).where(
        MetricWindow.window_end <= func.now()
    )
    if destination is not None:
        query = query.where(MetricWindow.destination == destination)
    if session.info.get("recruiter"):
        query = query.where(MetricWindow.attempt_count > 0)
    if start_at is not None:
        query = query.where(MetricWindow.window_start >= start_at)
    if end_at is not None:
        query = query.where(MetricWindow.window_end <= end_at)
    rows = session.execute(query.order_by(
        MetricWindow.window_start.desc(), MetricWindow.id.desc()
    ).offset(offset).limit(limit + 1)).all()

    windows = [
        MetricWindowView(
            **{name: getattr(window, name) for name in FEATURE_COLUMNS},
            id=window.id, destination=window.destination, window_start=window.window_start,
            window_end=window.window_end, revision=window.revision, abandoned_count=window.abandoned_count,
            eligible=window.attempt_count >= MIN_ATTEMPTS
            and all(getattr(window, name) is not None for name in FEATURE_COLUMNS),
            anomaly_score=score,
        )
        for window, score in rows[:limit]
    ]
    return Page[MetricWindowView](items=windows, limit=limit, offset=offset, has_more=len(rows) > limit)


@router.get("/alerts")
def list_alerts(
    session: DatabaseSession,
    destination: Filter = None,
    model_version: Filter = None,
    active: bool | None = None,
    limit: PageLimit = 25,
    offset: PageOffset = 0,
) -> Page[AlertView]:
    query = (
        select(AnomalyAlert, AnomalyScore, MetricWindow)
        .join(AnomalyScore, AnomalyScore.id == AnomalyAlert.score_id)
        .join(MetricWindow, MetricWindow.id == AnomalyScore.window_id)
    )
    for column, value in (
        (MetricWindow.destination, destination), (AnomalyScore.model_version, model_version),
        (AnomalyAlert.active, active),
    ):
        if value is not None:
            query = query.where(column == value)

    rows = session.execute(query.order_by(
        AnomalyAlert.first_detected_at.desc(), AnomalyAlert.score_id.desc()
    ).offset(offset).limit(limit + 1)).all()
    alerts = [
        AlertView(
            **WindowScore.model_validate(score).model_dump(),
            window_id=window.id, destination=window.destination,
            window_start=window.window_start, window_end=window.window_end,
            active=alert.active, first_detected_at=alert.first_detected_at,
            updated_at=alert.updated_at, evidence=score.evidence,
        )
        for alert, score, window in rows[:limit]
    ]
    return Page[AlertView](items=alerts, limit=limit, offset=offset, has_more=len(rows) > limit)
