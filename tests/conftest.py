import pytest
from sqlalchemy import text

from backend.app.database import TEST_DATABASE, create_database_engine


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
