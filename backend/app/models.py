from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, false, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


DEFAULT_DESTINATION = "order-confirmation"


class DestinationCircuit(Base):
    __tablename__ = "destination_circuits"
    __table_args__ = (
        CheckConstraint("state IN ('CLOSED', 'OPEN', 'HALF_OPEN')", name="ck_destination_circuit_state"),
    )

    destination_id: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[str] = mapped_column(Text, server_default="CLOSED")
    failure_count: Mapped[int] = mapped_column(Integer, server_default="0")
    generation: Mapped[int] = mapped_column(BigInteger, server_default="0")
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_probe_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    transitioned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    probe_token: Mapped[UUID | None] = mapped_column(Uuid)
    probe_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("source", "event_key", name="uq_events_source_key"),
        Index("ix_events_status_next_attempt_at", "status", "next_attempt_at"),
        Index("ix_events_status_lease_until", "status", "lease_until"),
        Index("ix_events_destination_status_next", "destination_id", "status", "next_attempt_at"),
        Index("ix_events_due_order", "destination_id", "next_attempt_at", "created_at", "id",
              postgresql_where=text("next_attempt_at IS NOT NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    source: Mapped[str] = mapped_column(Text)
    event_key: Mapped[str] = mapped_column(Text)
    event_type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB)
    payload_hash: Mapped[str] = mapped_column(String(64))
    destination_id: Mapped[str] = mapped_column(Text, server_default=DEFAULT_DESTINATION)
    status: Mapped[str] = mapped_column(Text, server_default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    attempt_count: Mapped[int] = mapped_column(Integer, server_default="0")
    manual_retry_count: Mapped[int] = mapped_column(Integer, server_default="0")
    lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    retry_not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeliveryAttempt(Base):
    __tablename__ = "delivery_attempts"
    __table_args__ = (
        UniqueConstraint("event_id", "attempt_no", name="uq_delivery_attempts_event_number"),
        Index("ix_delivery_attempts_destination_finished", "destination", "finished_at"),
        Index(
            "ix_delivery_attempts_unrecorded_metrics", "finished_at",
            postgresql_where=text("NOT metrics_recorded AND finished_at IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("events.id"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    http_status: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(Text)
    error_type: Mapped[str | None] = mapped_column(Text)
    destination: Mapped[str | None] = mapped_column(Text)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_manual: Mapped[bool] = mapped_column(Boolean, server_default=false())
    retryable: Mapped[bool | None] = mapped_column(Boolean)
    metrics_recorded: Mapped[bool] = mapped_column(Boolean, server_default=false())
    circuit_generation: Mapped[int | None] = mapped_column(BigInteger)
    is_circuit_probe: Mapped[bool] = mapped_column(Boolean, server_default=false())


class MetricWindow(Base):
    __tablename__ = "metric_windows"
    __table_args__ = (
        UniqueConstraint("destination", "window_start", "window_end", name="uq_metric_windows_destination_period"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    destination: Mapped[str] = mapped_column(Text)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer)
    error_rate: Mapped[float | None] = mapped_column(Float)
    timeout_rate: Mapped[float | None] = mapped_column(Float)
    p95_latency_ms: Mapped[int | None] = mapped_column(Integer)
    retry_rate: Mapped[float | None] = mapped_column(Float)
    abandoned_count: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, server_default="1")


class AnomalyScore(Base):
    __tablename__ = "anomaly_scores"
    __table_args__ = (UniqueConstraint("window_id", "model_version", name="uq_anomaly_scores_window_model"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    window_id: Mapped[UUID] = mapped_column(ForeignKey("metric_windows.id"))
    model_version: Mapped[str] = mapped_column(Text)
    window_revision: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    threshold: Mapped[float] = mapped_column(Float)
    is_anomaly: Mapped[bool] = mapped_column(Boolean)
    evidence: Mapped[dict] = mapped_column(JSONB)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AnomalyAlert(Base):
    __tablename__ = "anomaly_alerts"

    score_id: Mapped[UUID] = mapped_column(ForeignKey("anomaly_scores.id"), primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean)
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    group_id: Mapped[UUID] = mapped_column(Uuid)
    expected: Mapped[int] = mapped_column(Integer)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
