from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Engine, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.app.models import AnomalyAlert, AnomalyScore, MetricWindow
from backend.ml.metrics import FEATURE_COLUMNS, MIN_ATTEMPTS

if TYPE_CHECKING:
    from backend.ml.anomaly_model import AnomalyModel


MAX_SCORES_PER_TICK = 10


def store_score(session: Session, window: MetricWindow, model: AnomalyModel, score: float, scored_at) -> None:
    evidence = {feature: getattr(window, feature) for feature in FEATURE_COLUMNS}
    evidence["abandoned_count"] = window.abandoned_count
    values = {
        "window_revision": window.revision,
        "score": score,
        "threshold": model.threshold,
        "is_anomaly": score <= model.threshold,
        "evidence": evidence,
        "scored_at": scored_at,
    }
    statement = insert(AnomalyScore).values(window_id=window.id, model_version=model.version, **values)
    score_id = session.scalar(statement.on_conflict_do_update(
        index_elements=[AnomalyScore.window_id, AnomalyScore.model_version],
        set_=values,
    ).returning(AnomalyScore.id))

    if values["is_anomaly"]:
        alert = insert(AnomalyAlert).values(
            score_id=score_id, active=True, first_detected_at=scored_at, updated_at=scored_at
        )
        session.execute(alert.on_conflict_do_update(
            index_elements=[AnomalyAlert.score_id], set_={"active": True, "updated_at": scored_at}
        ))
    else:
        session.execute(update(AnomalyAlert).where(
            AnomalyAlert.score_id == score_id, AnomalyAlert.active.is_(True)
        ).values(active=False, updated_at=scored_at))


def score_completed_windows(database_engine: Engine, model: AnomalyModel) -> int:
    with Session(database_engine) as session, session.begin():
        locked = session.scalar(select(func.pg_try_advisory_xact_lock(
            func.hashtext("eventguard-anomaly-scoring")
        )))
        if not locked:
            return 0

        windows = session.scalars(
            select(MetricWindow)
            .outerjoin(AnomalyScore, and_(
                AnomalyScore.window_id == MetricWindow.id, AnomalyScore.model_version == model.version
            ))
            .where(
                MetricWindow.window_end <= func.now(),
                MetricWindow.attempt_count >= MIN_ATTEMPTS,
                *(getattr(MetricWindow, name).is_not(None) for name in FEATURE_COLUMNS),
                or_(AnomalyScore.id.is_(None), AnomalyScore.window_revision != MetricWindow.revision),
            )
            .order_by(MetricWindow.window_end, MetricWindow.destination)
            .limit(MAX_SCORES_PER_TICK)
            .with_for_update(read=True, of=MetricWindow, skip_locked=True)
        ).all()
        if not windows:
            return 0

        values = [[getattr(window, feature) for feature in FEATURE_COLUMNS] for window in windows]
        scores = model.score(values)
        scored_at = session.scalar(select(func.clock_timestamp()))
        for window, score in zip(windows, scores, strict=True):
            store_score(session, window, model, float(score), scored_at)
        return len(windows)
