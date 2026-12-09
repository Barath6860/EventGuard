from collections.abc import Iterator

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session


DEVELOPMENT_DATABASE = "eventguard_dev"
TEST_DATABASE = "eventguard_test"


def create_database_engine(database: str = DEVELOPMENT_DATABASE) -> Engine:
    if database not in (DEVELOPMENT_DATABASE, TEST_DATABASE):
        raise ValueError("Choose eventguard_dev or eventguard_test.")

    # Psycopg uses the local PostgreSQL password file for authentication.
    url = URL.create(
        "postgresql+psycopg",
        username="postgres",
        host="127.0.0.1",
        port=5432,
        database=database,
    )
    return create_engine(
        url,
        isolation_level="READ COMMITTED",
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"},
    )


engine = create_database_engine()


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
