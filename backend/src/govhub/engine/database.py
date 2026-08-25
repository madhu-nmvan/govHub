"""SQLAlchemy engine / session plumbing.

Runs on SQLite (a local file, no external services — what the test suite uses)
or PostgreSQL, decided entirely by `config.DATABASE_URL`. Everything that has
to differ between the two is confined to this module: the connect args and the
add-a-column helper. No model, service or router knows which engine it is on.
"""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from govhub.engine import config


class Base(DeclarativeBase):
    pass


def _engine_kwargs() -> dict:
    if config.is_postgres():
        # Recycle before typical managed-Postgres idle timeouts (RDS included)
        # and check liveness on checkout, so a connection dropped while the
        # app sat idle surfaces as a reconnect rather than as a failed request.
        return {"pool_pre_ping": True, "pool_recycle": 1800}
    # SQLite only: FastAPI serves requests from a threadpool, and SQLite
    # objects are otherwise pinned to their creating thread.
    return {"connect_args": {"check_same_thread": False}}


engine = create_engine(config.DATABASE_URL, **_engine_kwargs())

SessionLocal = sessionmaker(bind=engine, autoflush=True, autocommit=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    # Import models so they register on Base.metadata before create_all.
    from govhub.engine import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _add_missing_columns()


# Columns added to a table that already exists. `create_all` only ever CREATES
# tables — it will not alter one — so a new column is invisible to any database
# that predates it, and every read of that model then fails with "no such
# column" against a file that looks perfectly healthy.
#
# This is not a migration system and does not pretend to be one: it adds
# nullable columns and nothing else. Renames, drops, type changes and backfills
# all need a real tool. It exists so that adding an optional field does not
# force everyone to delete a database full of real submissions.
_ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "submissions": {"title": "VARCHAR"},
    "clarifications": {"target": "VARCHAR NOT NULL DEFAULT 'submitter'"},
    "question_bank_versions": {"payload_json": "TEXT"},
}


def _add_missing_columns() -> None:
    """Add any column in `_ADDED_COLUMNS` that the live database lacks.

    Uses SQLAlchemy's Inspector rather than `PRAGMA table_info`, which is
    SQLite-only and would have silently reported "no columns" on Postgres —
    meaning every ALTER below was skipped and the missing column surfaced far
    away, as an UndefinedColumn error on first read.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    present_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            if table not in present_tables:
                continue  # create_all owns the table-does-not-exist case
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl_type in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl_type}"))
