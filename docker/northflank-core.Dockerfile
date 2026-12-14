FROM python:3.13.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    EVENTGUARD_CONTAINER_MODE=1 EVENTGUARD_CLOUD_MODE=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    EVENTGUARD_MODEL_READY_FILE=/tmp/eventguard-model-version

WORKDIR /app
COPY docker/requirements.txt ./requirements-container.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements-container.txt \
    && useradd --uid 10001 --user-group --create-home eventguard

COPY alembic.ini .
COPY backend ./backend
COPY receiver ./receiver
COPY migrations ./migrations
COPY source ./source
COPY docker/northflank-core.sh docker/northflank-health.sh ./docker/

USER 10001:10001
ENTRYPOINT ["bash", "/app/docker/northflank-core.sh"]
