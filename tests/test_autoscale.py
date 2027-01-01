from datetime import UTC, datetime, timedelta
from threading import Event as Stop
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from backend.app.models import DeliveryAttempt, DestinationCircuit, Event
from backend.worker import autoscale, capacity, worker
from backend.worker.autoscale import Autoscaler, Policy, snapshot


def test_growth_is_gradual_and_capped():
    p = Policy(4)
    assert p.target(1, 50, 0, None, 0) == 1
    assert p.target(1, 51, 0, None, 1) == 2
    assert p.target(2, 101, 0, None, 2) == 3
    assert p.target(3, 201, 0, None, 3) == 4
    assert p.target(4, 9999, 3, None, 4) == 4
    assert p.target(1, 9999, 3, None, 5) == 2
    assert p.target(1, 2, 2, None, 6) == 2
    assert Policy(2).target(2, 9999, 5, None, 7) == 2


def test_cooldown_resets_after_spike():
    p = Policy(4)
    assert p.target(4, 0, 0, None, 0) == 4
    assert p.target(4, 210, 0, None, 25) == 4
    assert p.target(4, 0, 0, None, 27) == 4
    assert p.target(4, 0, 0, None, 56) == 4
    assert p.target(4, 0, 0, None, 57) == 1
    assert p.target(1, 999, 0, None, 59) == 1
    assert p.target(1, 999, 0, None, 62) == 2


@pytest.mark.parametrize("reason", ["cpu", "memory", "unknown", "database", "receiver"])
def test_pressure_reduces_load_and_blocks_regrowth(reason):
    p = Policy(4)
    assert p.target(4, 999, 10, reason, 0) == 1
    assert p.target(1, 999, 10, None, 9) == 1
    assert p.target(1, 999, 10, None, 10) == 2


def test_capacity_sensors(monkeypatch):
    samples = iter([([(10, 100)], .40, 2**30), ([(95, 200)], .40, 2**30),
                    ([(96, 300)], .90, 2**30), ([(97, 400)], .50, 1024),
                    ([(98, 500)], .30, 2**30)])
    name = "windows_sample" if capacity.os.name == "nt" else "linux_sample"
    monkeypatch.setattr(capacity, name, lambda: next(samples))
    sensor = capacity.Capacity()
    assert [sensor.pressure() for _ in range(5)] == ["warming", "cpu", "memory", "memory", None]


def test_future_retries_and_receiver_pressure(database_engine):
    key = uuid4()
    now = datetime.now(UTC)
    destination = "test-" + str(key)
    with Session(database_engine) as s:
        try:
            before = snapshot(database_engine, destination)[0]
            s.add(Event(id=key, source="scale-test", event_key=str(key), event_type="payment.succeeded",
                        payload={}, payload_hash="test", status="RETRY_SCHEDULED",
                        next_attempt_at=now + timedelta(hours=1)))
            s.commit()
            assert snapshot(database_engine, destination)[0] == before
            s.execute(update(Event).where(Event.id == key).values(next_attempt_at=now))
            s.commit()
            assert snapshot(database_engine, destination)[0] == before + 1
            s.add(DeliveryAttempt(event_id=key, attempt_no=1, outcome="FAILED", destination=destination,
                                  started_at=now, finished_at=now, http_status=429))
            s.commit()
            assert snapshot(database_engine, destination)[2] == "receiver"
            s.execute(update(DestinationCircuit).values(state="OPEN"))
            s.commit()
            assert snapshot(database_engine, "other")[2] == "receiver"
        finally:
            s.rollback()
            s.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id == key))
            s.execute(delete(Event).where(Event.id == key))
            s.commit()


def test_pressure_signals_retirement_without_replacing_live_child(monkeypatch):
    scaler = Autoscaler(4, "test")
    stop = Stop()
    children = {object(): stop}
    monkeypatch.setattr(autoscale, "snapshot", lambda *_: (200, 10, None))
    monkeypatch.setattr(scaler.capacity, "pressure", lambda: "memory")
    scaler.tick(None, children, lambda: pytest.fail("unexpected growth"))
    assert stop.is_set()
    scaler.next_check = scaler.policy.grow_after = 0
    monkeypatch.setattr(scaler.capacity, "pressure", lambda: None)
    scaler.tick(None, children, lambda: pytest.fail("retiring process still alive"))


def test_retiring_worker_completes_current_job(monkeypatch):
    stop = Stop()
    calls = []
    def deliver(*args):
        calls.append("claim")
        stop.set()
        calls.append("finished")
        return True
    monkeypatch.setattr(worker, "run_once", deliver)
    monkeypatch.setattr(worker.QueueWakeup, "listen", lambda self: None)
    args = SimpleNamespace(autoscale=True, database="eventguard_test", retry_http_500=False, receiver_port=8001)
    assert worker.run_worker(args, stop=stop) == 0
    assert calls == ["claim", "finished"]


@pytest.mark.parametrize("args", [["--max-workers", "5"], ["--workers", "2"], ["--max-workers", "0"]])
def test_invalid_limits(monkeypatch, args):
    monkeypatch.setattr("sys.argv", ["worker", "--autoscale", *args])
    with pytest.raises(SystemExit) as error:
        worker.main()
    assert error.value.code == 2


def test_cloud_and_fixed_mode_cannot_enable_auto_limits(monkeypatch):
    monkeypatch.delenv("EVENTGUARD_AUTOSCALE", raising=False)
    monkeypatch.setattr("sys.argv", ["worker", "--workers", "8", "--max-workers", "2"])
    with pytest.raises(SystemExit):
        worker.main()
    monkeypatch.setattr(worker, "in_cloud", lambda: True)
    monkeypatch.setattr("sys.argv", ["worker", "--autoscale"])
    with pytest.raises(SystemExit):
        worker.main()


def test_spawn_failure_keeps_primary_and_backs_off(monkeypatch):
    scaler = Autoscaler(4, "test")
    monkeypatch.setattr(autoscale, "snapshot", lambda *_: (201, 1, None))
    monkeypatch.setattr(scaler.capacity, "pressure", lambda: None)
    def unavailable():
        raise OSError("no free process")
    scaler.tick(None, {}, unavailable)
    assert scaler.policy.grow_after > scaler.next_check


def test_database_error_requests_drain(monkeypatch):
    scaler = Autoscaler(4, "test")
    def unavailable(*args):
        raise autoscale.SQLAlchemyError("offline")
    monkeypatch.setattr(autoscale, "snapshot", unavailable)
    stop = Stop()
    scaler.tick(None, {object(): stop}, lambda: pytest.fail("unexpected spawn"))
    assert stop.is_set()


@pytest.mark.parametrize("cloud,flags,count,auto", [
    (False, [], 4, False),
    (True, [], 1, False),
    (False, ["--workers", "1"], 1, False),
    (False, ["--autoscale"], 1, True),
])
def test_worker_startup(monkeypatch, cloud, flags, count, auto):
    monkeypatch.delenv("EVENTGUARD_AUTOSCALE", raising=False)
    monkeypatch.setattr(worker, "in_cloud", lambda: cloud)
    monkeypatch.setattr("sys.argv", ["worker", *flags])
    started = []
    context = worker.multiprocessing.get_context("spawn")
    monkeypatch.setattr(context.Process, "start", lambda child: started.append(child))
    monkeypatch.setattr(context.Process, "join", lambda child, timeout: None)
    monkeypatch.setattr(context.Process, "is_alive", lambda child: False)

    def check(args, children, spawn):
        assert args.autoscale is auto
        assert args.workers == len(started) + 1 == count
        return 0

    monkeypatch.setattr(worker, "run_worker", check)
    assert worker.main() == 0
