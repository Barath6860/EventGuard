from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from backend.app.auth import router as auth_router
from backend.app.events import router as events_router
from backend.app.manual_retry import router as retry_router
from backend.app.monitoring import router as monitoring_router
from backend.app.testing_lab import router as lab_router


class HealthResponse(BaseModel):
    status: Literal["ok"]


app = FastAPI(title="EventGuard")
app.include_router(auth_router)
app.include_router(events_router)
app.include_router(monitoring_router)
app.include_router(retry_router)
app.include_router(lab_router)


@app.get("/health")
def health() -> HealthResponse:
    return HealthResponse(status="ok")
