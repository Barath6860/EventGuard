from dataclasses import asdict
from datetime import datetime

from sqlalchemy import Engine, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.app.models import DeliveryAttempt, MetricWindow
from backend.ml.metrics import AttemptObservation, WINDOW_LENGTH, summarize_window, window_start


LEGACY_DESTINATION = "legacy-unknown"
MAX_WINDOWS_PER_TICK = 10


def due_windows(session: Session, closed_before: datetime) -> list[tuple[datetime, str]]:
    latest = dict(
        session.execute(
            select(MetricWindow.destination, func.max(MetricWindow.window_end))
            .group_by(MetricWindow.destination)
        ).all()
    )
    destination = func.coalesce(DeliveryAttempt.destination, LEGACY_DESTINATION)
    unrecorded = session.execute(
        select(destination, func.min(DeliveryAttempt.finished_at))
        .where(
            ~DeliveryAttempt.metrics_recorded,
            DeliveryAttempt.finished_at < closed_before,
        )
        .group_by(destination)
    ).all()

    candidates = set()
    for name, start in latest.items():
        for _ in range(MAX_WINDOWS_PER_TICK):
            if start >= closed_before:
                break
            candidates.add((start, name))
            start += WINDOW_LENGTH

    # Late arrivals refresh their original window without skipping any empty minutes.
    for name, earliest in unrecorded:
        start = window_start(earliest)
        if name not in latest or start < latest[name]:
            candidates.add((start, name))

    return sorted(candidates)[:MAX_WINDOWS_PER_TICK]


def store_window(session: Session, start: datetime, end: datetime, destination: str) -> None:
    route = DeliveryAttempt.destination
    destination_match = route.is_(None) if destination == LEGACY_DESTINATION else route == destination
    attempts = session.scalars(
        select(DeliveryAttempt).where(
            destination_match, DeliveryAttempt.finished_at >= start, DeliveryAttempt.finished_at < end
        )
    ).all()

    values = asdict(summarize_window(
        AttemptObservation(
            attempt.attempt_no, attempt.outcome, attempt.duration_ms, attempt.http_status, attempt.error_type
        )
        for attempt in attempts
    ))
    statement = insert(MetricWindow).values(
        destination=destination, window_start=start, window_end=end, **values
    )
    session.execute(statement.on_conflict_do_update(
        index_elements=[MetricWindow.destination, MetricWindow.window_start, MetricWindow.window_end],
        set_={**values, "revision": MetricWindow.revision + 1},
        where=or_(*(getattr(MetricWindow, name).is_distinct_from(value) for name, value in values.items())),
    ))

    pending_ids = [attempt.id for attempt in attempts if not attempt.metrics_recorded]
    if pending_ids:
        # Mark only rows actually included in this calculation.
        session.execute(
            update(DeliveryAttempt).where(DeliveryAttempt.id.in_(pending_ids)).values(metrics_recorded=True)
        )


def aggregate_closed_windows(database_engine: Engine, *, now: datetime | None = None) -> int:
    with Session(database_engine) as session, session.begin():
        acquired = session.scalar(select(func.pg_try_advisory_xact_lock(
            func.hashtext("eventguard-metric-aggregation")
        )))
        if not acquired:
            return 0

        closed_before = window_start(now if now is not None else session.scalar(select(func.now())))
        windows = due_windows(session, closed_before)
        for start, destination in windows:
            store_window(session, start, start + WINDOW_LENGTH, destination)
        return len(windows)
