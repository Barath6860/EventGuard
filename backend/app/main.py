from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from backend.app.auth import router as auth_router
from backend.app.events import router as events_router
from backend.app.limits import AdmissionLimits
from backend.app.live import router as live_router
from backend.app.manual_retry import router as retry_router
from backend.app.runtime import in_cloud
from backend.app.monitoring import router as monitoring_router
from backend.app.testing_lab import router as lab_router


class HealthResponse(BaseModel):
    status: Literal["ok"]


app = FastAPI(
    title="EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection",
    description=(
        "A local webhook orchestration API for HMAC-authenticated intake, durable delivery, "
        "bounded recovery, and delivery anomaly monitoring."
    ),
)
if not in_cloud():
    app.add_middleware(AdmissionLimits)
app.include_router(auth_router)
app.state.account_read = None
app.state.live_feeds = {}
app.state.overview_reads = {}
app.state.overview_cache = {}
app.include_router(live_router)
app.include_router(events_router)
app.include_router(monitoring_router)
app.include_router(retry_router)
app.include_router(lab_router)

if in_cloud():
    from backend.app.recruiter import create_recruiter_app

    app.mount("/_recruiter", create_recruiter_app())



@app.get("/health")
def health() -> HealthResponse:
    return HealthResponse(status="ok")
