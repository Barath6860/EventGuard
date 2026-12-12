import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.app.models import DestinationCircuit


@dataclass(frozen=True)
class CircuitPolicy:
    threshold: int = 3
    cooldown_seconds: int = 30


def circuit_policy() -> CircuitPolicy:
    policy = CircuitPolicy(
        int(os.getenv("EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD", "3")),
        int(os.getenv("EVENTGUARD_CIRCUIT_COOLDOWN_SECONDS", "30")),
    )
    if policy.threshold < 1 or policy.cooldown_seconds < 1:
        raise ValueError("Circuit failure threshold and cooldown must be positive integers.")
    return policy


def lock_circuit(session: Session, destination_id: str) -> DestinationCircuit:
    circuit = session.get(DestinationCircuit, destination_id, with_for_update=True)
    if circuit is None:
        session.execute(insert(DestinationCircuit).values(destination_id=destination_id).on_conflict_do_nothing())
        circuit = session.scalars(select(DestinationCircuit).where(
            DestinationCircuit.destination_id == destination_id
        ).with_for_update()).one()
    return circuit


def permits_claim(circuit: DestinationCircuit, now: datetime) -> bool:
    if circuit.state == "CLOSED":
        return True
    return circuit.probe_token is None and circuit.next_probe_at is not None and now >= circuit.next_probe_at


def transition(circuit: DestinationCircuit, state: str, now: datetime) -> None:
    if circuit.state != state:
        circuit.state = state
        circuit.transitioned_at = now
    circuit.generation += 1


def reserve_probe(circuit: DestinationCircuit, token: UUID, until: datetime, now: datetime) -> None:
    transition(circuit, "HALF_OPEN", now)
    circuit.probe_token = token
    circuit.probe_until = until
    circuit.next_probe_at = None


def reopen(circuit: DestinationCircuit, now: datetime, policy: CircuitPolicy) -> None:
    transition(circuit, "OPEN", now)
    circuit.opened_at = now
    circuit.next_probe_at = now + timedelta(seconds=policy.cooldown_seconds)
    circuit.probe_token = None
    circuit.probe_until = None


def qualifying_failure(error_type: str | None, http_status: int | None) -> bool:
    return error_type in ("connection_error", "timeout") or (
        error_type == "http_error" and http_status in (502, 503, 504)
    )


def record_outcome(
    circuit: DestinationCircuit, generation: int | None, token: UUID, now: datetime,
    error_type: str | None, http_status: int | None, policy: CircuitPolicy,
) -> None:
    if generation != circuit.generation:
        return
    failed = qualifying_failure(error_type, http_status)
    if circuit.state == "CLOSED":
        if error_type is None:
            circuit.failure_count = 0
        elif failed:
            circuit.failure_count += 1
            if circuit.failure_count >= policy.threshold:
                reopen(circuit, now, policy)
        return

    if circuit.state != "HALF_OPEN" or circuit.probe_token != token:
        return

    circuit.probe_token = None
    circuit.probe_until = None
    if error_type is None:
        transition(circuit, "CLOSED", now)
        circuit.failure_count = 0
        circuit.opened_at = None
        circuit.next_probe_at = None
    elif failed or error_type == "lease_expired":
        if failed:
            circuit.failure_count += 1
        reopen(circuit, now, policy)
    else:
        # The receiver responded, but this event cannot demonstrate recovery.
        transition(circuit, "HALF_OPEN", now)
        circuit.next_probe_at = now + timedelta(seconds=policy.cooldown_seconds)
