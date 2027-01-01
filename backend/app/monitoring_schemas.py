from datetime import UTC, datetime
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UtcTime = Annotated[datetime, AfterValidator(as_utc)]
EventStatus = Literal["PENDING", "IN_PROGRESS", "RETRY_SCHEDULED", "FAILED", "DELIVERED"]
T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    limit: int
    offset: int
    has_more: bool


class WorkerHealth(BaseModel):
    active: int
    expected: int
    warnings: list[str]


class DashboardSummary(BaseModel):
    workers: WorkerHealth | None = None
    totals: dict[EventStatus, int]
    total_events: int
    active_alerts: int


class CircuitView(BaseModel):
    destination_id: str
    state: Literal["CLOSED", "OPEN", "HALF_OPEN"]
    failure_count: int
    failure_threshold: int
    cooldown_seconds: int
    cooldown_remaining_seconds: int
    opened_at: UtcTime | None
    next_probe_at: UtcTime | None
    transitioned_at: UtcTime
    probe_until: UtcTime | None
    generation: int
    deferred_events: int


class EventSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source: str
    event_key: str
    event_type: str
    status: EventStatus
    attempt_count: int
    manual_retry_count: int
    created_at: UtcTime
    next_attempt_at: UtcTime | None


class AttemptView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_no: int
    started_at: UtcTime
    finished_at: UtcTime | None
    duration_ms: int | None
    http_status: int | None
    outcome: str
    error_type: str | None
    scheduled_at: UtcTime | None
    next_attempt_at: UtcTime | None
    retry_not_before: UtcTime | None
    is_manual: bool
    retryable: bool | None
    circuit_generation: int | None
    is_circuit_probe: bool


class EventDetail(EventSummary):
    updated_at: UtcTime
    retry_not_before: UtcTime | None
    attempts: list[AttemptView]
    destination_id: str
    wait_reason: Literal["retry_after", "backoff", "circuit", "pickup"] | None


class WindowScore(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model_version: str
    window_revision: int
    score: float
    threshold: float
    is_anomaly: bool
    scored_at: UtcTime


class MetricValues(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_count: int
    abandoned_count: int
    error_rate: float | None
    timeout_rate: float | None
    p95_latency_ms: int | None
    retry_rate: float | None


class MetricWindowView(MetricValues):
    id: UUID
    destination: str
    window_start: UtcTime
    window_end: UtcTime
    revision: int
    eligible: bool
    anomaly_score: WindowScore | None


class AlertView(WindowScore):
    window_id: UUID
    destination: str
    window_start: UtcTime
    window_end: UtcTime
    active: bool
    first_detected_at: UtcTime
    updated_at: UtcTime
    evidence: MetricValues


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_attempt_count: Annotated[int, Field(strict=True, ge=1)]


class RetryAccepted(BaseModel):
    event_id: UUID
    status: Literal["RETRY_SCHEDULED"] = "RETRY_SCHEDULED"
    next_attempt_at: UtcTime
    attempt_count: int
    manual_retry_count: int
