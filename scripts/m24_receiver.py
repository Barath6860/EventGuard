"""Loopback fault injection around the real transactional receiver."""

import asyncio
import os
import random
from pathlib import Path

import uvicorn
from fastapi.responses import Response

from backend.app import database
from backend.app.runtime import in_cloud, in_container
from receiver.main import create_app


def serve():
    if (
        in_cloud()
        or in_container()
        or os.environ.get("EVENTGUARD_DB") != "eventguard_test"
    ):
        raise RuntimeError("Disposable test database required")
    database.engine = database.create_database_engine(database.TEST_DATABASE)
    app = create_app()
    root = Path(os.environ["M24_TEMP"])
    rng = random.Random(2401)
    bag = []

    @app.middleware("http")
    async def simulate(request, call_next):
        mode = (root / "mode").read_text().strip()
        if mode == "down":
            return Response(status_code=503)
        if mode == "flaky":
            if not bag:
                bag.extend(["500"] * 30 + ["delay"] * 10 + ["ok"] * 60)
                rng.shuffle(bag)
            action = bag.pop()
            with (root / "faults").open("a") as log:
                print(action, file=log)
            if action == "500":
                return Response(status_code=500)
            if action == "delay":
                await asyncio.sleep(5)
                if await request.is_disconnected():
                    return Response(status_code=408)
        response = await call_next(request)
        if mode == "crash" and response.status_code == 200:
            (root / "committed").touch()
            await asyncio.sleep(3)
        return response

    uvicorn.run(app, host="127.0.0.1", port=9000, log_level="error")


if __name__ == "__main__":
    serve()
