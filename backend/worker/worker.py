import argparse
import logging
import os
import signal
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app.runtime import in_cloud
from backend.app.database import create_database_engine, database_choices, default_database
from backend.ml.aggregation import aggregate_closed_windows
from backend.ml.scoring import score_completed_windows
from backend.worker.delivery import DeliveryError, DeliverySession, process_claim, receiver_url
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
) -> bool:
    recovered_id = recover_expired_lease(database_engine)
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


def stop_worker(_signum, _frame):
    raise KeyboardInterrupt


def main() -> int:
    parser = argparse.ArgumentParser(description="Poll the EventGuard queue and deliver due events.")
    parser.add_argument("--receiver-port", type=int, default=8001)
    parser.add_argument("--database", choices=database_choices(), default=default_database())
    parser.add_argument("--retry-http-500", action="store_true", help="Treat HTTP 500 as retryable.")
    args = parser.parse_args()
    if not 1 <= args.receiver_port <= 65535:
        parser.error("--receiver-port must be between 1 and 65535.")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    retryable_http_statuses = DEFAULT_RETRYABLE_HTTP_STATUSES
    if args.retry_http_500:
        retryable_http_statuses = retryable_http_statuses | {500}

    database_engine = create_database_engine(args.database)
    logger.info("EventGuard worker started database=%s", args.database)
    model_loader = ThreadPoolExecutor(max_workers=1)
    model_future = model_loader.submit(load_anomaly_model)
    model = None
    next_metrics_tick = time.monotonic() + METRICS_INTERVAL_SECONDS
    delivery_session = DeliverySession()
    if in_cloud():
        signal.signal(signal.SIGTERM, stop_worker)
    try:
        while True:
            try:
                did_work = run_once(database_engine, args.receiver_port, retryable_http_statuses, delivery_session)
            except SQLAlchemyError as error:
                if report_database_error("Delivery polling", error, args.database):
                    return 1
                did_work = False

            if time.monotonic() >= next_metrics_tick:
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
                time.sleep(POLL_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        logger.info("EventGuard worker stopped")
    finally:
        try:
            delivery_session.close()
        finally:
            model_loader.shutdown(wait=False, cancel_futures=True)
            database_engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
