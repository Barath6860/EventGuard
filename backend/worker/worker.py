import argparse
import logging
import time

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app.database import DEVELOPMENT_DATABASE, TEST_DATABASE, create_database_engine
from backend.ml.aggregation import aggregate_closed_windows
from backend.worker.delivery import DeliveryError, process_claim, receiver_url
from backend.worker.queue import claim_due_event, recover_expired_lease
from backend.worker.retry_policy import DEFAULT_RETRYABLE_HTTP_STATUSES


POLL_INTERVAL_SECONDS = 1
METRICS_INTERVAL_SECONDS = 5
logger = logging.getLogger(__name__)


def run_once(
    database_engine: Engine,
    receiver_port: int,
    retryable_http_statuses: frozenset[int] = DEFAULT_RETRYABLE_HTTP_STATUSES,
) -> bool:
    recovered_id = recover_expired_lease(database_engine)
    if recovered_id is not None:
        logger.info("Reconciled expired lease event_id=%s", recovered_id)

    claim = claim_due_event(database_engine, destination=receiver_url(receiver_port))
    if claim is None:
        return recovered_id is not None

    logger.info("Claimed event_id=%s attempt=%s", claim.event_id, claim.attempt_no)
    try:
        process_claim(claim, database_engine, receiver_port, retryable_http_statuses)
    except DeliveryError as error:
        logger.warning("event_id=%s attempt=%s result=%s", claim.event_id, claim.attempt_no, error)
    else:
        logger.info("Delivered event_id=%s attempt=%s", claim.event_id, claim.attempt_no)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Poll the EventGuard queue and deliver due events.")
    parser.add_argument("--receiver-port", type=int, default=8001)
    parser.add_argument("--database", choices=[DEVELOPMENT_DATABASE, TEST_DATABASE], default=DEVELOPMENT_DATABASE)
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
    next_metrics_tick = time.monotonic() + METRICS_INTERVAL_SECONDS
    try:
        while True:
            try:
                did_work = run_once(database_engine, args.receiver_port, retryable_http_statuses)
            except SQLAlchemyError:
                logger.warning("Database operation failed. Waiting before polling again.")
                did_work = False

            if time.monotonic() >= next_metrics_tick:
                try:
                    aggregate_closed_windows(database_engine)
                except SQLAlchemyError:
                    logger.warning("Metric aggregation failed. Delivery polling will continue.")
                next_metrics_tick = time.monotonic() + METRICS_INTERVAL_SECONDS

            if not did_work:
                time.sleep(POLL_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        logger.info("EventGuard worker stopped")
    finally:
        database_engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
