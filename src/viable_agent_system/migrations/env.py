"""Alembic environment for VAS (issue #39).

The database URL is supplied programmatically by ``vas.db`` via
``config.attributes["db_url"]``; there is no sqlalchemy.url in an ini file.
Connections get the same PRAGMAs as the application engine (busy_timeout
so concurrent starters serialize; foreign_keys on).
"""

from alembic import context
from sqlalchemy import create_engine, event

from viable_agent_system.models import Base

config = context.config

db_url = config.attributes.get("db_url") or config.get_main_option("sqlalchemy.url")
if not db_url:
    raise RuntimeError("no database URL configured for VAS migrations")


def _run_migrations() -> None:
    # str() also satisfies the type checker: attributes.get() is Any-typed.
    engine = create_engine(str(db_url))

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_conn, _record):  # pragma: no cover - exercised via DB
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with engine.connect() as connection:
        # target_metadata gives `alembic revision --autogenerate` (and the
        # drift gate in tests/test_models.py) the model schema to compare
        # against the database (issue #93).
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


_run_migrations()
