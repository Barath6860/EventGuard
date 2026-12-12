from collections.abc import Iterator

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session

from backend.app.runtime import container_db_password, in_container


DEVELOPMENT_DATABASE = "eventguard_dev"
TEST_DATABASE = "eventguard_test"
CONTAINER_DATABASE = "eventguard_docker"


def database_choices() -> tuple[str, ...]:
    return (CONTAINER_DATABASE,) if in_container() else (DEVELOPMENT_DATABASE, TEST_DATABASE)


def default_database() -> str:
    return database_choices()[0]


def create_database_engine(database: str | None = None) -> Engine:
    database = default_database() if database is None else database
    if database not in database_choices():
        if in_container():
            raise ValueError("Choose eventguard_docker in container mode.")
        raise ValueError("Choose eventguard_dev or eventguard_test.")

    if in_container():
        url = URL.create(
            "postgresql+psycopg",
            username="eventguard",
            password=container_db_password(),
            host="postgres",
            port=5432,
            database=database,
        )
    else:
        # Psycopg uses the host's PostgreSQL password file for local development.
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
