import os

from alembic import context
from sqlalchemy import text

from backend.app.database import DEVELOPMENT_DATABASE, create_database_engine
from receiver.models import Base


def include_name(name, type_, parent_names):
    return type_ != "schema" or name in (None, "receiver")


def run_migrations() -> None:
    database = os.getenv("EVENTGUARD_DB", DEVELOPMENT_DATABASE)
    engine = create_database_engine(database)
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT current_database()")) != database:
                raise RuntimeError("The PostgreSQL connection reached an unexpected database.")
            connection.commit()

            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                include_schemas=True,
                include_name=include_name,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Run EventGuard migrations with a live PostgreSQL connection.")

run_migrations()
