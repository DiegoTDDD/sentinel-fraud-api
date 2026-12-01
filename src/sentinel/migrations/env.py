"""Alembic environment. Uses the connection passed by sentinel.migrate when present."""

from alembic import context
from sqlalchemy import create_engine

import sentinel.models  # noqa: F401  (registers the tables on Base.metadata)
from sentinel.db import Base

target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      render_as_batch=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    with create_engine(context.config.get_main_option("sqlalchemy.url")).connect() as conn:
        _run(conn)
