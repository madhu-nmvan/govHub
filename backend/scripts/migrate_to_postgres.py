#!/usr/bin/env python3
"""Copy the engine's SQLite stores into PostgreSQL.

Moves BOTH stores that live as local files today:

  * the record tables (submissions, answers, audit_entries, ...) — copied
    through SQLAlchemy Core, so every dialect difference (SQLite's 0/1
    integers for booleans, TEXT-encoded JSON, naive-UTC datetimes) is
    converted by the same type machinery the app itself uses. A hand-rolled
    INSERT would have to re-derive all of that and would get booleans wrong
    first.

  * the LangGraph checkpointer — copied through LangGraph's own saver API
    rather than as a table copy. SqliteSaver and PostgresSaver do NOT share a
    schema (different column types, different serialisation), so a row-level
    copy produces a table that looks right and cannot be resumed from.

Safe by default: refuses to write into a target that already holds engine
rows, so a second accidental run cannot double-insert. `--force` truncates the
engine's own tables first and is the only destructive path.

    python scripts/migrate_to_postgres.py \
      --target postgresql://govhub:govhub@localhost:5432/gov_hub
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import create_engine, func, insert, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


def _load_metadata():
    """Import the whole app so EVERY model registers.

    `init_db()` alone imports only `app.models` — 9 of the 14 tables. The
    reviewer and taskforce tables register as a side effect of the routers
    being imported at app startup, which is why the running app has all 14 and
    a bare `import app.database` has 9. Migrating on the short list would
    silently leave notifications, review_states, holds and meetings behind.
    """
    import govhub.engine.main  # noqa: F401
    from govhub.engine.database import Base

    return Base.metadata


def migrate_records(source_url: str, target_url: str, force: bool) -> int:
    metadata = _load_metadata()
    from govhub.engine.config import _sqlalchemy_url

    src = create_engine(source_url, connect_args={"check_same_thread": False})
    # Same normalisation the app uses, so a plain postgresql:// URL pasted on
    # the command line reaches psycopg3 rather than a missing psycopg2.
    dst = create_engine(_sqlalchemy_url(target_url), pool_pre_ping=True)

    metadata.create_all(bind=dst)

    # sorted_tables is dependency-ordered: parents before children, so every
    # foreign key already points at a row that exists.
    tables = list(metadata.sorted_tables)

    with Session(dst) as check:
        existing = {t.name: check.scalar(select(func.count()).select_from(t)) for t in tables}
    occupied = {name: n for name, n in existing.items() if n}
    if occupied and not force:
        print("Target already holds engine rows — refusing to double-insert:")
        for name, n in sorted(occupied.items()):
            print(f"  {name}: {n}")
        print("\nRe-run with --force to replace them.")
        return 1

    with src.connect() as sconn, dst.begin() as dconn:
        if force and occupied:
            # Children first, so no FK is violated mid-delete.
            for table in reversed(tables):
                dconn.execute(table.delete())

        total = 0
        for table in tables:
            rows = [dict(r) for r in sconn.execute(select(table)).mappings()]
            if rows:
                dconn.execute(insert(table), rows)
            total += len(rows)
            print(f"  {table.name:26s} {len(rows):6d}")

    # Verify by re-counting from the target rather than trusting the writes.
    print("\nVerifying:")
    ok = True
    with src.connect() as sconn, dst.connect() as dconn:
        for table in tables:
            s = sconn.execute(select(func.count()).select_from(table)).scalar_one()
            d = dconn.execute(select(func.count()).select_from(table)).scalar_one()
            flag = "OK " if s == d else "MISMATCH"
            if s != d:
                ok = False
            print(f"  {flag} {table.name:26s} sqlite={s:6d} postgres={d:6d}")

    print(f"\n{total} rows copied." if ok else "\nROW COUNTS DIFFER — do not cut over.")
    return 0 if ok else 1


def migrate_checkpoints(graph_path: str, target_url: str) -> int:
    """Copy every graph thread through LangGraph's own savers."""
    import sqlite3

    from langgraph.checkpoint.postgres import PostgresSaver
    from langgraph.checkpoint.sqlite import SqliteSaver
    from psycopg import Connection

    src_conn = sqlite3.connect(graph_path, check_same_thread=False)
    source = SqliteSaver(src_conn)

    raw_target_url = target_url.replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with Connection.connect(raw_target_url, autocommit=True) as pg:
        target = PostgresSaver(pg)
        target.setup()

        threads = [
            row[0]
            for row in src_conn.execute("SELECT DISTINCT thread_id FROM checkpoints")
        ]
        migrated = 0
        for thread_id in threads:
            cfg = {"configurable": {"thread_id": thread_id}}
            # Oldest first, so each checkpoint's parent already exists in the
            # target when it is written.
            entries = list(source.list(cfg))
            for entry in reversed(entries):
                # `new_versions` is the checkpoint's own channel versions, NOT
                # the parent id — passing the parent here fails deep inside the
                # saver with a bare AttributeError on a str.
                target.put(
                    entry.config,
                    entry.checkpoint,
                    entry.metadata,
                    entry.checkpoint.get("channel_versions", {}),
                )
                # Pending writes are a separate table and are lost by put()
                # alone. A thread interrupted mid-node has them; dropping them
                # is exactly the resume-correctness bug this migration exists
                # to avoid.
                for task_id, channel, value in entry.pending_writes or []:
                    target.put_writes(entry.config, [(channel, value)], task_id)
            migrated += 1
            print(f"  thread {thread_id[:12]}… {len(entries):4d} checkpoints")

    src_conn.close()
    print(f"\n{migrated} threads migrated.")
    return 0


def reset_sequences(target_url: str) -> int:
    """Advance every identity sequence past the ids that were just inserted.

    Bulk-loading rows with explicit primary keys does NOT move the sequence
    backing that column — Postgres only advances a sequence when it is the one
    supplying the value. So the table ends up perfectly correct (every row
    present, every count equal, which is exactly what this script's own
    verification checks) while the sequence still sits at 1, and the very next
    INSERT the application makes dies on a duplicate-key violation.

    SQLite gives no warning of this: its AUTOINCREMENT derives the next id from
    MAX(rowid), so there is no equivalent piece of state to carry over and
    nothing on the source side to notice missing.

    Idempotent, and safe to run on its own against an already-migrated database
    (`--fix-sequences`), which is how a migration done before this existed gets
    repaired.
    """
    from sqlalchemy import create_engine, text

    from govhub.engine.config import _sqlalchemy_url

    engine = create_engine(_sqlalchemy_url(target_url), pool_pre_ping=True)
    fixed = 0
    with engine.begin() as conn:
        columns = conn.execute(text("""
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND column_default LIKE 'nextval%'
            ORDER BY table_name
        """)).all()
        for table, column in columns:
            seq = conn.execute(
                text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": table, "c": column}
            ).scalar()
            if not seq:
                continue
            # is_called=true means "the next value handed out is last_value+1",
            # which is what we want after loading rows up to MAX. COALESCE keeps
            # an empty table valid: setval(seq, 0) is rejected, so it starts at 1
            # with is_called false.
            current, target = conn.execute(text(f"""
                SELECT (SELECT last_value FROM {seq}),
                       COALESCE(MAX("{column}"), 0) FROM "{table}"
            """)).one()
            conn.execute(text(
                f'SELECT setval(:s, GREATEST(COALESCE((SELECT MAX("{column}") FROM "{table}"), 0), 1), '
                f'  (SELECT COUNT(*) FROM "{table}") > 0)'
            ), {"s": seq})
            after = conn.execute(text(f"SELECT last_value FROM {seq}")).scalar()
            flag = "" if current == after else "  <- advanced"
            print(f"  {table:26s}.{column:<8} {current:>7} -> {after:<7}{flag}")
            fixed += 1
    print(f"\n{fixed} sequences checked.")
    return 0


def main() -> int:
    from govhub.engine import config

    ap = argparse.ArgumentParser(
        description=(
            "Copy this engine's SQLite data into the Postgres database the "
            "task/admin service already uses, so one server holds everything. "
            "Both sources are left untouched; re-count verification runs at the "
            "end and a mismatch is reported as a non-zero exit."
        ),
        epilog=(
            "Point SUBMITTER_DATABASE_URL at the same target afterwards "
            "(scripts/setup.sh writes it for you) and restart the engine."
        ),
    )
    ap.add_argument("--target", required=True, help="postgresql:// URL to migrate INTO")
    ap.add_argument(
        "--source",
        default=f"sqlite:///{config.DB_PATH}",
        help="engine records to read (default: this checkout's submitter.db)",
    )
    ap.add_argument(
        "--graph",
        default=config.GRAPH_DB_PATH,
        help="LangGraph checkpoint file to read (default: this checkout's)",
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help="replace existing engine rows; without it an occupied target aborts",
    )
    ap.add_argument(
        "--records-only", action="store_true", help="skip the LangGraph checkpoints"
    )
    ap.add_argument(
        "--checkpoints-only", action="store_true", help="skip the engine records"
    )
    ap.add_argument(
        "--fix-sequences",
        action="store_true",
        help="only repair identity sequences on an already-migrated target",
    )
    args = ap.parse_args()

    if args.fix_sequences:
        print("Identity sequences:")
        return reset_sequences(args.target)

    rc = 0
    if not args.checkpoints_only:
        print("Record tables:")
        rc = migrate_records(args.source, args.target, args.force)
        if rc:
            return rc
        # Always, and always right after the rows land: the tables are correct
        # at this point but unusable for new inserts until the sequences move.
        print("\nIdentity sequences:")
        reset_sequences(args.target)
    if not args.records_only:
        print("\nGraph checkpoints:")
        rc = migrate_checkpoints(args.graph, args.target)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
