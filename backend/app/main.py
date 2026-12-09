from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from backend.app.events import router as events_router


class HealthResponse(BaseModel):
    status: Literal["ok"]


app = FastAPI(title="EventGuard")
app.include_router(events_router)


@app.get("/health")
def health() -> HealthResponse:
    return HealthResponse(status="ok")
