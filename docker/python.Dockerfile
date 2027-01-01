FROM node:24.13.0-bookworm-slim AS build

WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV VITE_EVENTGUARD_RECEIVER_URL=http://receiver:8001/demo/receive
RUN npm run build

FROM python:3.13.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY docker/requirements.txt ./requirements-container.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements-container.txt \
    && useradd --uid 10001 --user-group --create-home eventguard

COPY alembic.ini .
COPY backend ./backend
COPY receiver ./receiver
COPY migrations ./migrations
COPY source ./source
COPY docker/healthcheck.py ./docker/healthcheck.py

COPY --from=build /app/dist ./frontend/dist
USER 10001:10001
CMD ["python", "-m", "uvicorn", "backend.app.local_web:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--timeout-keep-alive", "20"]
