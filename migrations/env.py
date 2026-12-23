"""Alembic is invoked by tools.migrate, which owns the connection and lock."""

from alembic import context
from sqlalchemy import Column, MetaData, String, Table, inspect

if context.is_offline_mode():
    raise RuntimeError("Use python -m tools.migrate; offline mode is not configured")
connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Use python -m tools.migrate to obtain the migration lock")

# Alembic defaults to VARCHAR(32), but existing project revision IDs exceed it.
# Keep published IDs intact and widen older installations before any revision runs.
Table(
    "alembic_version",
    MetaData(),
    Column("version_num", String(128), primary_key=True, nullable=False),
).create(connection, checkfirst=True)
version_column = next(
    column for column in inspect(connection).get_columns("alembic_version")
    if column["name"] == "version_num"
)
if version_column["type"].length < 128:
    connection.exec_driver_sql(
        "ALTER TABLE alembic_version MODIFY COLUMN version_num VARCHAR(128) NOT NULL"
    )

context.configure(connection=connection, target_metadata=None, transactional_ddl=False)
with context.begin_transaction():
    context.run_migrations()
