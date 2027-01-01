import os
from collections.abc import Iterator

from sqlalchemy import URL, Engine, create_engine, make_url
from sqlalchemy.orm import Session

from backend.app.runtime import container_db_password, in_cloud, in_container


DEVELOPMENT_DATABASE = "eventguard_dev"
TEST_DATABASE = "eventguard_test"
CONTAINER_DATABASE = "eventguard_docker"


def cloud_database_url() -> URL:
    try:
        url = make_url(os.environ["EVENTGUARD_CLOUD_DB_URI"])
        if url.drivername not in ("postgresql", "postgres", "postgresql+psycopg"):
            raise ValueError()
        if not (url.host and url.database and url.username and url.password):
            raise ValueError()
    except Exception:
        # A malformed URI may contain credentials. Never include it in the error.
        raise ValueError("Configure the private cloud PostgreSQL connection URI.") from None
    return url.set(drivername="postgresql+psycopg", query={})


def database_choices() -> tuple[str, ...]:
    if in_cloud():
        return (cloud_database_url().database,)
    return (CONTAINER_DATABASE,) if in_container() else (DEVELOPMENT_DATABASE, TEST_DATABASE)


def default_database() -> str:
    return database_choices()[0]


def create_database_engine(database: str | None = None, *, worker: bool = False) -> Engine:
    database = default_database() if database is None else database
    if database not in database_choices():
        if in_container():
            raise ValueError("Choose eventguard_docker in container mode.")
        raise ValueError("Choose eventguard_dev or eventguard_test.")

    if in_cloud():
        return create_engine(
            cloud_database_url(),
            pool_size=2, max_overflow=0, pool_timeout=3, pool_pre_ping=True,
            isolation_level="READ COMMITTED",
            connect_args={
                "connect_timeout": 5, "options": "-c timezone=UTC",
                "sslmode": "verify-full",
                "sslrootcert": os.getenv("EVENTGUARD_CLOUD_DB_CA", "/etc/ssl/certs/ca-certificates.crt"),
            },
        )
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
        # Each synchronous delivery process uses one short transaction at a time.
        **({"pool_size": 1, "max_overflow": 0} if worker else {}),
        isolation_level="READ COMMITTED",
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"},
    )


engine = create_database_engine()


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
