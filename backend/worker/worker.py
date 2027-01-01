import argparse
import logging
import multiprocessing
import os
import signal
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from uuid import uuid4

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app.runtime import in_cloud, in_container
from backend.app.database import create_database_engine, database_choices, default_database
from backend.ml.aggregation import aggregate_closed_windows
from backend.ml.scoring import score_completed_windows
from backend.worker.autoscale import Autoscaler, MAX_AUTO, MIN_INTERVAL
from backend.worker.delivery import DeliveryError, DeliverySession, process_claim, receiver_url
from backend.worker.heartbeat import Heartbeat
from backend.worker.wakeup import QueueWakeup
from backend.worker.queue import claim_due_event, recover_expired_lease
from backend.worker.retry_policy import DEFAULT_RETRYABLE_HTTP_STATUSES


POLL_INTERVAL_SECONDS = 1
METRICS_INTERVAL_SECONDS = 5
logger = logging.getLogger(__name__)


def run_once(
    database_engine: Engine,
    receiver_port: int,
    retryable_http_statuses: frozenset[int] = DEFAULT_RETRYABLE_HTTP_STATUSES,
    delivery_session: DeliverySession | None = None,
    check_recovery: bool = True,
) -> bool:
    recovered_id = recover_expired_lease(database_engine) if check_recovery else None
    if recovered_id is not None:
        logger.info("Reconciled expired lease event_id=%s", recovered_id)

    claim = claim_due_event(database_engine, destination=receiver_url(receiver_port))
    if claim is None:
        return recovered_id is not None

    logger.info("Claimed event_id=%s attempt=%s", claim.event_id, claim.attempt_no)
    try:
        process_claim(
            claim, database_engine, receiver_port, retryable_http_statuses, delivery_session=delivery_session,
        )
    except DeliveryError as error:
        logger.warning("event_id=%s attempt=%s result=%s", claim.event_id, claim.attempt_no, error)
    else:
        logger.info("Delivered event_id=%s attempt=%s", claim.event_id, claim.attempt_no)
    return True


def load_anomaly_model():
    from backend.ml.optimized_model import fit_selected_model

    return fit_selected_model()


def report_database_error(operation: str, error: SQLAlchemyError, database: str) -> bool:
    """Return whether the worker should stop for a schema mismatch."""
    sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
    if sqlstate in ("42703", "42P01"):
        logger.error(
            "%s blocked by a database schema mismatch (SQLSTATE %s, database=%s). "
            "Apply the EventGuard Alembic migrations for this database before restarting the worker.",
            operation, sqlstate, database,
        )
        return True
    logger.warning(
        "%s failed (%s, SQLSTATE %s, database=%s). The worker will continue.",
        operation, type(error).__name__, sqlstate or "unavailable", database,
    )
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Poll the EventGuard queue and deliver due events.")
    parser.add_argument("--receiver-port", type=int, default=8001)
    parser.add_argument("--database", choices=database_choices(), default=default_database())
    parser.add_argument("--retry-http-500", action="store_true", help="Treat HTTP 500 as retryable.")
    parser.add_argument("--workers", type=int, help="Local delivery processes (1-8, default 4 fixed or 1 starting automatic).")
    parser.add_argument("--autoscale", action="store_true", default=os.getenv("EVENTGUARD_AUTOSCALE") == "1",
                        help="Start one local worker and adjust capacity to the ready queue.")
    parser.add_argument("--max-workers", type=int, choices=range(1, MAX_AUTO + 1),
                        help="Automatic mode only. Defaults to four.")
    args = parser.parse_args()
    if args.workers is None:
        args.workers = 1 if in_cloud() or args.autoscale else 4
    if args.max_workers is not None and not args.autoscale:
        parser.error("--max-workers requires --autoscale.")
    args.max_workers = args.max_workers or MAX_AUTO
    if args.autoscale and (in_cloud() or args.workers != 1):
        parser.error("Automatic mode requires one starting worker and a local environment.")
    if not 1 <= args.workers <= 8 or (in_cloud() and args.workers != 1):
        parser.error("Choose 1-8 workers locally or one in cloud mode.")
    if not 1 <= args.receiver_port <= 65535:
        parser.error("--receiver-port must be between 1 and 65535.")

    # Each spawned process opens its own connections. Never fork a live engine.
    context = multiprocessing.get_context("spawn")
    children = {}
    args.group_id = uuid4()
    if in_container() and not in_cloud():
        Path("/tmp/eventguard-worker-group").write_text(str(args.group_id), encoding="ascii")
    # A single byte shared across the group. Signal handlers must not acquire locks.
    args.draining = context.RawValue("b", 0)

    def spawn():
        stop = context.Event()
        child = context.Process(target=delivery_process, args=(args, stop), daemon=True)
        child.start()
        children[child] = stop

    try:
        for _ in range(args.workers - 1):
            spawn()
        return run_worker(args, children, spawn)
    except KeyboardInterrupt:
        return 0
    finally:
        for stop in children.values():
            stop.set()
        deadline = monotonic() + 15
        for child in children:
            child.join(timeout=max(0, deadline - monotonic()))
            if child.is_alive():
                logger.error("Shutdown deadline reached. Any unfinished claim will need lease recovery.")
                child.kill()
                child.join()


def delivery_process(args, stop):
    raise SystemExit(run_worker(args, stop=stop))


def run_worker(args, children=None, spawn=None, stop=None):
    primary = children is not None
    scaler = Autoscaler(args.max_workers, receiver_url(args.receiver_port)) if primary and args.autoscale else None
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    retryable_http_statuses = DEFAULT_RETRYABLE_HTTP_STATUSES
    if args.retry_http_500:
        retryable_http_statuses = retryable_http_statuses | {500}

    database_engine = create_database_engine(args.database, worker=True)
    logger.info("EventGuard worker started database=%s", args.database)
    model_loader = ThreadPoolExecutor(max_workers=1) if primary else None
    model_future = model_loader.submit(load_anomaly_model) if primary else None
    model = None
    next_metrics_tick = time.monotonic() + METRICS_INTERVAL_SECONDS
    next_recovery = 0.0
    delivery_session = DeliverySession()
    wakeup = QueueWakeup(database_engine) if not in_cloud() else None
    draining = getattr(args, "draining", None)
    heartbeat = Heartbeat(args.group_id, args.workers) if not in_cloud() and hasattr(args, "group_id") else None

    def request_stop(_signal, _frame):
        if draining is not None:
            draining.value = 1

    def stopping():
        return (draining is not None and draining.value) or (stop is not None and stop.is_set())

    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        signals.append(signal.SIGBREAK)
    previous = {sig: signal.signal(sig, request_stop) for sig in signals}
    try:
        next_start = 0
        while not stopping():
            if children:
                for child, retiring in list(children.items()):
                    if child.exitcode is None:
                        continue
                    child.join()
                    if child.exitcode != 0 or not retiring.is_set():
                        logger.error("A delivery process exited unexpectedly.")
                        return 1
                    del children[child]
                    child.close()
                    logger.info("Retired worker. Processes remaining=%s", 1 + len(children))
            if scaler:
                scaler.tick(database_engine, children, spawn)
            if args.autoscale:
                delay = next_start - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                if stop is not None and stop.is_set():
                    break
                next_start = time.monotonic() + MIN_INTERVAL
            if wakeup:
                wakeup.listen()
            if stopping():
                break
            try:
                # Keep checking during a continuous backlog without locking the
                # destination for an empty recovery scan before every claim.
                now = monotonic()
                check_recovery = now >= next_recovery
                did_work = run_once(
                    database_engine, args.receiver_port, retryable_http_statuses, delivery_session, check_recovery,
                )
                if check_recovery:
                    next_recovery = now + POLL_INTERVAL_SECONDS
                if heartbeat:
                    heartbeat.tick(database_engine)
            except SQLAlchemyError as error:
                if report_database_error("Delivery polling", error, args.database):
                    return 1
                did_work = False

            if stopping():
                break
            if primary and time.monotonic() >= next_metrics_tick:
                try:
                    aggregate_closed_windows(database_engine)
                except SQLAlchemyError as error:
                    if report_database_error("Metric aggregation", error, args.database):
                        return 1

                if model_future is not None and model_future.done():
                    try:
                        model = model_future.result()
                        logger.info("Anomaly model ready version=%s", model.version)
                        if ready_file := os.getenv("EVENTGUARD_MODEL_READY_FILE"):
                            Path(ready_file).write_text(model.version, encoding="ascii")
                    except Exception:
                        model = None
                        logger.warning("Anomaly model unavailable. Delivery and aggregation will continue.")
                    model_future = None

                if model is not None:
                    try:
                        score_completed_windows(database_engine, model)
                    except SQLAlchemyError as error:
                        if report_database_error("Anomaly scoring", error, args.database):
                            return 1
                    except Exception as error:
                        logger.warning(
                            "Anomaly scoring failed (%s). Delivery polling will continue.",
                            type(error).__name__,
                        )

                next_metrics_tick = time.monotonic() + METRICS_INTERVAL_SECONDS
            if not did_work:
                if wakeup:
                    wakeup.wait(POLL_INTERVAL_SECONDS)
                else:
                    time.sleep(POLL_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        logger.info("EventGuard worker stopped")
    finally:
        try:
            delivery_session.close()
        finally:
            if wakeup:
                wakeup.close()
            if model_loader:
                model_loader.shutdown(wait=False, cancel_futures=True)
            if heartbeat:
                heartbeat.close(database_engine)
            database_engine.dispose()
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            logger.info("EventGuard worker shutdown complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
