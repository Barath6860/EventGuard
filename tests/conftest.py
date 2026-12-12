import socket
import threading
import time
from contextlib import contextmanager
from secrets import token_bytes

import pytest
import uvicorn
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.database import TEST_DATABASE, create_database_engine, get_session


@pytest.fixture
def database_engine():
    engine = create_database_engine(TEST_DATABASE)
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT current_database()")) != TEST_DATABASE:
                pytest.fail("Database integration tests require eventguard_test.")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def live_receiver(database_engine):
    @contextmanager
    def serve(app):
        def test_session():
            with Session(database_engine) as session:
                yield session

        app.dependency_overrides[get_session] = test_session
        try:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
                thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
                thread.start()
                try:
                    for _ in range(30):
                        if server.started:
                            break
                        time.sleep(0.1)
                    assert server.started, "Receiver did not start."
                    yield listener.getsockname()[1]
                finally:
                    server.should_exit = True
                    thread.join(10)
                    assert not thread.is_alive(), "Receiver did not stop."
        finally:
            del app.dependency_overrides[get_session]

    return serve

@pytest.fixture
def webhook_key(tmp_path, monkeypatch):
    key = token_bytes(32)
    file = tmp_path / "webhook-signing-key"
    file.write_text(key.hex(), encoding="ascii")
    monkeypatch.setenv("EVENTGUARD_WEBHOOK_KEY_FILE", str(file))
    monkeypatch.delenv("EVENTGUARD_WEBHOOK_MAX_AGE", raising=False)
    monkeypatch.delenv("EVENTGUARD_WEBHOOK_FUTURE_TOLERANCE", raising=False)
    return key
