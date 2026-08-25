#!/usr/bin/env python3
"""
Wipe every store that holds submission/ticket state, for a fresh demo run.

Run:  .venv/bin/python scripts/reset_demo_data.py          # plan only, deletes nothing
      .venv/bin/python scripts/reset_demo_data.py --yes    # actually delete

WHY A SCRIPT AND NOT THE /admin/reset ENDPOINT
----------------------------------------------
`POST /admin/reset/submissions` (app/routers/admin.py -> app/services/reset_service.py)
DELETEs rows and leaves the files in place, deliberately: the running server holds an
open handle on the checkpointer, and unlinking that file underneath it leaves the app
writing to an inode nothing can read. That is the right trade for a mid-demo click.

This script is the other half — the cold reset you run with the server STOPPED. It
removes the files themselves, including SQLite's `-wal` / `-shm` / `-journal` sidecars.
Those sidecars are the reason a "clean" demo comes up haunted: a WAL holds committed
pages that have not been checkpointed into the main file yet, so deleting only
`submitter.db` and leaving `submitter.db-wal` behind can resurrect rows on the next
open. They are always deleted together, never one without the others.

WHAT IT CLEARS (every store found in this build)
------------------------------------------------
  1. config.DB_PATH        — backend/submitter.db, the record tables: submissions,
                             documents, answers, team_activations, tickets,
                             team_records, clarifications, audit_entries, AND the
                             reviewer module's own tables (review_states,
                             notifications). The reviewer package persists nothing
                             outside this file — see app/reviewer/models.py.
  2. config.GRAPH_DB_PATH  — backend/graph_checkpoints.sqlite, the LangGraph
                             checkpointer. This is the actual source of truth for
                             every answer; clearing SQL and leaving it behind is a
                             reset that resets nothing.
  3. config.UPLOAD_DIR     — backend/uploads/<submissionId>/<uuid>_<filename>, the
                             stored evidence documents.
  4. stale SQLite files sitting in backend/ that are not (1) or (2) — e.g. app.db,
     a 0-byte leftover from an older DB_PATH default that no code references.
  + the `-wal`, `-shm` and `-journal` sidecar of every one of the above.

WHAT IT CANNOT CLEAR
--------------------
Browser localStorage. The "My requests" registry (`agh.submitter.registry.v1`,
frontend/src/lib/registry.ts) is client-owned state — there is no `GET /submissions`
in the contract, so the browser is the only index of what this user raised. The
instructions are printed at the end of a run.

SAFETY
------
Refuses to run against anything that does not look like a local dev checkout:
non-SQLite database URLs, paths outside backend/ or the system temp dir, paths whose
names contain prod/staging/uat/shared-style tokens, network mounts, and shells whose
APP_ENV/ENVIRONMENT says deployed. Deleting is opt-in (`--yes`); without it the script
prints exactly what it would remove and exits 0 having touched nothing. Running it
twice, or on an already-empty checkout, is a no-op.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR / "src"))

try:
    from govhub.engine import config
except ModuleNotFoundError as exc:  # pragma: no cover - operator error, not a code path
    sys.exit(
        f"Could not import app.config ({exc}).\n"
        "Run this with the backend virtualenv, from the backend directory:\n"
        "    cd backend && .venv/bin/python scripts/reset_demo_data.py"
    )


# --------------------------------------------------------------------------
# Safety: this must never be pointed at a shared or production store
# --------------------------------------------------------------------------

# Deleting is only ever allowed inside a local checkout or a throwaway temp dir
# (the test suite and scripts/smoke_test.py both redirect SUBMITTER_*_PATH there).
ALLOWED_ROOTS: tuple[Path, ...] = (
    BACKEND_DIR,
    Path(tempfile.gettempdir()).resolve(),
)

# Matched against PATH SEGMENTS split on separators, dots, dashes and underscores —
# never as substrings, so an ordinary directory name is not condemned for containing
# these letters somewhere inside a longer word.
FORBIDDEN_PATH_TOKENS = frozenset({
    "prod", "prd", "production", "prodn",
    "stage", "staging", "stg", "preprod", "preprd",
    "uat", "sit", "qa", "perf", "load",
    "shared", "share", "common", "team", "teams",
    "live", "corp", "corporate", "enterprise", "ent",
    "backup", "backups", "snapshot", "snapshots", "archive",
})

# A deployed-looking shell is a refusal on its own, whatever the paths say.
ENV_KEYS = ("APP_ENV", "ENV", "ENVIRONMENT", "DEPLOY_ENV", "DEPLOYMENT_ENV", "STAGE", "TIER")
ENV_DEPLOYED_VALUES = frozenset({
    "prod", "production", "prd", "stage", "staging", "stg",
    "uat", "preprod", "live", "shared", "test-shared",
})

# Anything that smells like it is not this machine's own disk.
REMOTE_PREFIXES = ("/Volumes/", "/Network/", "/net/", "/mnt/", "/media/", "/srv/", "/var/lib/")


class Refused(Exception):
    """A safety check said no. Nothing has been deleted when this is raised."""


def _segments(path: Path) -> set[str]:
    """Path segments broken into comparable words: `/a/prod-db/x.sqlite` -> the set
    includes 'prod'. Substring matching is deliberately avoided — it would reject a
    perfectly ordinary path for containing 'prod' inside a longer word."""
    words: set[str] = set()
    for part in path.parts:
        token = part.lower()
        for sep in ("-", "_", ".", " ", "@"):
            token = token.replace(sep, "\n")
        words.update(w for w in token.split("\n") if w)
    return words


def _under_allowed_root(path: Path) -> bool:
    for root in ALLOWED_ROOTS:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def check_environment() -> None:
    for key in ENV_KEYS:
        value = (os.environ.get(key) or "").strip().lower()
        if value in ENV_DEPLOYED_VALUES and value:
            raise Refused(
                f"{key}={value!r} — this shell describes a deployed environment. "
                "This script only ever runs against a local dev checkout."
            )

    url = str(getattr(config, "DATABASE_URL", ""))
    # `sqlite:///` (three slashes) is a local FILE. `sqlite://host/...`, postgresql://,
    # mysql:// and friends all mean a server somewhere, which this must never touch.
    if not url.startswith("sqlite:///"):
        raise Refused(
            f"config.DATABASE_URL is {url!r}. This script only deletes local SQLite "
            "files; a non-file database is never in scope."
        )


def check_path(path: Path, label: str, *, must_be_nested: bool = False) -> None:
    """Every safety rule, applied to one target. Raises `Refused` on the first no."""
    text = str(path)
    if not path.is_absolute():
        raise Refused(f"{label}: {text} is not an absolute path.")
    if any(text.startswith(prefix) for prefix in REMOTE_PREFIXES) or text.startswith("//"):
        raise Refused(
            f"{label}: {text} looks like a mounted or shared volume, not local dev storage."
        )
    if not _under_allowed_root(path):
        roots = " or ".join(str(r) for r in ALLOWED_ROOTS)
        raise Refused(
            f"{label}: {text} is outside {roots}. Repoint SUBMITTER_DB_PATH / "
            "SUBMITTER_GRAPH_DB_PATH / SUBMITTER_UPLOAD_DIR at the local checkout, or "
            "delete it by hand — this script will not reach out of the dev tree."
        )
    hits = sorted(_segments(path) & FORBIDDEN_PATH_TOKENS)
    if hits:
        raise Refused(
            f"{label}: {text} contains {', '.join(hits)} in its name. That reads as a "
            "shared, production or backup store, so this refuses to delete it."
        )
    if must_be_nested:
        # A directory is deleted wholesale, so it must be a real leaf — never the
        # backend dir itself, an allowed root, or anything at or above them.
        for root in (*ALLOWED_ROOTS, Path(path.anchor)):
            if path == root or root.is_relative_to(path):
                raise Refused(
                    f"{label}: {text} is not a nested directory of its own. Refusing to "
                    "delete a directory tree that contains the project or the filesystem root."
                )


def _holders(paths: list[Path]) -> list[str]:
    """Processes with these files OPEN, via lsof.

    The lock probe below is not enough on its own and this is not a theoretical
    gap: a running uvicorn holds open handles on `submitter.db` and
    `graph_checkpoints.sqlite` for the life of the process (the checkpointer
    connection in app/graph/submission_graph.py is a module-level singleton), but
    takes no lock while it sits idle between requests — so `BEGIN IMMEDIATE`
    succeeds and the server is invisible to it. Deleting the files at that moment
    leaves the server writing to an unlinked inode: the app looks fine, the demo
    looks reset, and every write goes nowhere.

    Best-effort, never fatal by itself: no lsof (or a slow one) simply yields
    nothing and the lock probe still runs.
    """
    existing = [str(p) for p in paths if p.exists()]
    if not existing:
        return []
    exe = shutil.which("lsof")
    if not exe:
        return []
    try:
        proc = subprocess.run(
            [exe, "-t", "-w", "--", *existing],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    pids = {p for p in proc.stdout.split() if p.isdigit() and int(p) != os.getpid()}
    described = []
    for pid in sorted(pids, key=int):
        name = ""
        try:
            name = subprocess.run(
                ["ps", "-p", pid, "-o", "command="],
                capture_output=True, text=True, timeout=5,
            ).stdout.strip()[:200]
        except (OSError, subprocess.SubprocessError):
            pass
        described.append(f"pid {pid}  {name}" if name else f"pid {pid}")
    return described


def check_not_in_use(paths: list[Path]) -> list[str]:
    """Is anything still holding these SQLite files? Two probes, because either
    one alone misses the case the other catches: open handles (a server that is
    merely running) and write locks (a server mid-transaction)."""
    problems = [f"held open by {who}" for who in _holders(paths)]
    for path in paths:
        if not path.exists() or path.stat().st_size == 0:
            continue
        try:
            conn = sqlite3.connect(str(path), timeout=0)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.rollback()
            finally:
                conn.close()
        except sqlite3.OperationalError:
            problems.append(f"locked: {path}")
        except sqlite3.DatabaseError:
            continue  # not a usable SQLite file; deleting it is still fine
    return problems


# --------------------------------------------------------------------------
# What exists right now
# --------------------------------------------------------------------------

SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")

# Counted in the plan so the operator sees what they are agreeing to destroy rather
# than a bare filename. Missing tables are skipped, so this works on a partial or
# older database too.
INTERESTING_TABLES = (
    "submissions", "answers", "documents", "team_activations", "tickets",
    "team_records", "clarifications", "audit_entries", "review_states",
    "notifications", "checkpoints", "writes",
)


@dataclass
class Target:
    label: str
    path: Path
    is_dir: bool = False
    # Set when the target is a SQLite main file: its sidecars travel with it.
    sidecars: list[Path] = field(default_factory=list)


def _human(n: int) -> str:
    step = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if step < 1024 or unit == "GB":
            return f"{step:.0f} {unit}" if unit == "B" else f"{step:.1f} {unit}"
        step /= 1024
    return f"{n} B"


def _sqlite_rows(path: Path) -> str:
    """Row counts, read-only, never creating or upgrading the file."""
    if not path.exists() or path.stat().st_size == 0:
        return ""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return ""
    try:
        names = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not names:
            return "no tables"
        counts = []
        for table in INTERESTING_TABLES:
            if table not in names:
                continue
            try:
                (n,) = conn.execute(f"SELECT count(*) FROM {table}").fetchone()
            except sqlite3.Error:
                continue
            if n:
                counts.append(f"{table}={n}")
        return ", ".join(counts) if counts else "empty"
    except sqlite3.DatabaseError:
        return "unreadable"
    finally:
        conn.close()


def _dir_files(path: Path) -> list[Path]:
    return [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else []


def sqlite_target(label: str, raw: str | os.PathLike[str]) -> Target:
    main = Path(raw).resolve()
    return Target(
        label=label,
        path=main,
        sidecars=[main.with_name(main.name + suffix) for suffix in SIDECAR_SUFFIXES],
    )


def stale_targets(known: set[Path]) -> list[Target]:
    """SQLite files loose in backend/ that the CONFIG does not point at.

    `app.db` is the one in this checkout: a 0-byte leftover from an earlier DB_PATH
    default, referenced by no module — the live record store is `submitter.db`. Found
    by glob rather than by name so a future stray is caught too. Non-recursive, so a
    virtualenv or a package's own fixtures are never in scope.
    """
    found: list[Target] = []
    for pattern in ("*.db", "*.sqlite", "*.sqlite3"):
        for candidate in sorted(BACKEND_DIR.glob(pattern)):
            resolved = candidate.resolve()
            if resolved in known or resolved in {t.path for t in found}:
                continue
            found.append(
                Target(
                    label="stale SQLite file (not referenced by config)",
                    path=resolved,
                    sidecars=[
                        resolved.with_name(resolved.name + suffix)
                        for suffix in SIDECAR_SUFFIXES
                    ],
                )
            )
    return found


def build_plan(include_stale: bool) -> list[Target]:
    db = sqlite_target("relational DB (config.DB_PATH)", config.DB_PATH)
    graph = sqlite_target("LangGraph checkpointer (config.GRAPH_DB_PATH)", config.GRAPH_DB_PATH)
    uploads = Target(
        label="uploaded documents (config.UPLOAD_DIR)",
        path=Path(config.UPLOAD_DIR).resolve(),
        is_dir=True,
    )
    plan = [db, graph, uploads]
    if include_stale:
        plan.extend(stale_targets({db.path, graph.path}))
    return plan


def describe(plan: list[Target]) -> None:
    for target in plan:
        print(f"\n  {target.label}")
        if target.is_dir:
            files = _dir_files(target.path)
            if not target.path.exists():
                print(f"    {target.path}  — already gone")
            else:
                size = sum(f.stat().st_size for f in files)
                subdirs = sum(1 for p in target.path.iterdir() if p.is_dir())
                print(
                    f"    {target.path}/  — {len(files)} file(s) in {subdirs} "
                    f"submission folder(s), {_human(size)}"
                )
            continue

        if target.path.exists():
            detail = _sqlite_rows(target.path)
            suffix = f"  [{detail}]" if detail else ""
            print(f"    {target.path}  — {_human(target.path.stat().st_size)}{suffix}")
        else:
            print(f"    {target.path}  — already gone")
        for sidecar in target.sidecars:
            if sidecar.exists():
                print(
                    f"    {sidecar}  — {_human(sidecar.stat().st_size)}  "
                    "[SQLite sidecar; leaving this behind can resurrect deleted rows]"
                )


# --------------------------------------------------------------------------
# Delete
# --------------------------------------------------------------------------


def delete(plan: list[Target]) -> dict[str, int]:
    """Idempotent by construction: every removal tolerates the thing already being
    gone, so a second run (or a run against a fresh checkout) is a clean no-op."""
    stats = {"files_removed": 0, "dirs_removed": 0, "bytes_freed": 0}

    for target in plan:
        if target.is_dir:
            files = _dir_files(target.path)
            stats["bytes_freed"] += sum(f.stat().st_size for f in files)
            stats["files_removed"] += len(files)
            if target.path.exists():
                shutil.rmtree(target.path, ignore_errors=True)
                stats["dirs_removed"] += 1
            continue

        # Main file and sidecars together, always. Deleting the main file and
        # leaving a `-wal` behind is the specific failure this script exists to
        # prevent: the WAL still holds committed pages, and the next open replays
        # them into a "fresh" database.
        for path in (target.path, *target.sidecars):
            if not path.exists():
                continue
            stats["bytes_freed"] += path.stat().st_size
            path.unlink(missing_ok=True)
            stats["files_removed"] += 1

    return stats


def verify(plan: list[Target]) -> list[str]:
    left: list[str] = []
    for target in plan:
        for path in (target.path, *target.sidecars):
            if path.exists():
                left.append(str(path))
    return left


# --------------------------------------------------------------------------
# Recreate empty schema
# --------------------------------------------------------------------------


def recreate() -> list[str]:
    """Bring the empty stores back.

    Strictly speaking optional: `app.main`'s lifespan calls `config.UPLOAD_DIR.mkdir`
    and `app.database.init_db()` on startup, and the LangGraph checkpointer creates
    its own tables lazily on first use — so a deleted file is rebuilt when the server
    next boots. It is done here anyway so the checkout is never left in a state where
    something that reads the database WITHOUT booting the app (a psql/sqlite3 poke, a
    reporting script) finds no tables at all.

    `app.reviewer.models` and `app.taskforce.models` are imported explicitly.
    `init_db()` only imports `app.models`, so without these lines
    `review_states`/`notifications` and `taskforce_meetings`/
    `taskforce_assignments`/`request_holds` would not be registered on the
    metadata and the reviewer flow / Task Force Lead flow would come up
    against a database missing their tables.
    """
    from govhub.engine.database import init_db
    from govhub.engine import models  # noqa: F401  (registers the record tables)
    from govhub.engine.reviewer import models as reviewer_models  # noqa: F401  (reviewer tables)
    from govhub.engine.taskforce import models as taskforce_models  # noqa: F401  (task force lead tables)
    from sqlalchemy import inspect
    from govhub.engine.database import engine

    Path(config.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    init_db()
    return sorted(inspect(engine).get_table_names())


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

CLIENT_SIDE_NOTE = """
STILL TO DO, IN THE BROWSER
---------------------------
"My requests" is a browser-local index (frontend/src/lib/registry.ts) — the API has no
list endpoint, so localStorage is the only record of what this browser raised. A
backend wipe alone leaves those rows on the dashboard.

  DevTools > Application > Local Storage > http://localhost:5174, then either
  "Clear all", or run this in the console:

    ["agh.submitter.registry.v1","govhub.session","govhub.workspace",
     "govhub.auth.user","govhub.actor","govhub.signedInAs"]
      .forEach(k => localStorage.removeItem(k));
    location.href = "/";

  agh.submitter.registry.v1 is the request registry itself; the govhub.* keys are the
  sign-in / workspace markers, which otherwise drop you back into a workspace whose
  data is gone.

The Dashboard does self-heal: any registry row whose submission returns 404 is dropped
on the next load (screens/dashboard/Dashboard.tsx). That only works with the backend
RUNNING — while it is down every row errors instead, and stays.

There is NO in-app button that does this today. `admin/ResetControl.tsx` (which calls
clearRegistry() and signs out) is not mounted on any screen — nothing imports it — so
the console snippet above is the only client-side path.
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Delete every local store holding submission/ticket state.",
        epilog="Without --yes this prints the plan and deletes nothing.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="actually delete. Required; there is no interactive prompt.",
    )
    parser.add_argument(
        "--keep-stale",
        action="store_true",
        help="leave unreferenced SQLite files in backend/ alone (e.g. app.db).",
    )
    parser.add_argument(
        "--no-recreate",
        action="store_true",
        help="skip recreating the empty schema and upload directory afterwards.",
    )
    args = parser.parse_args()

    print("Submitter Flow — demo data reset")
    print(f"  backend:  {BACKEND_DIR}")
    print(f"  database: {config.DATABASE_URL}")

    plan = build_plan(include_stale=not args.keep_stale)

    try:
        check_environment()
        for target in plan:
            check_path(target.path, target.label, must_be_nested=target.is_dir)
    except Refused as exc:
        print(f"\nREFUSED — {exc}", file=sys.stderr)
        print("Nothing was deleted.", file=sys.stderr)
        return 2

    print("\nWILL DELETE (main file + every -wal/-shm/-journal sidecar):")
    describe(plan)

    # Checked in the DRY RUN too, so the answer to "can I do this right now" comes
    # before the operator commits, not after.
    busy = check_not_in_use([t.path for t in plan if not t.is_dir])

    if not args.yes:
        if busy:
            print("\nNOT SAFE YET — the stores are in use:\n  " + "\n  ".join(busy))
            print(
                "  Stop the backend first (Ctrl-C the uvicorn / scripts/dev.sh shell).\n"
                "  Deleting these while the server runs leaves it writing to an unlinked\n"
                "  inode: the app looks healthy and every write disappears."
            )
        print(
            "\nDry run — nothing was deleted.\n"
            "Re-run with --yes to delete the above:\n"
            "    .venv/bin/python scripts/reset_demo_data.py --yes"
        )
        return 0

    if busy:
        print(
            "\nREFUSED — the stores are in use:\n  "
            + "\n  ".join(busy)
            + "\nStop the backend (uvicorn / scripts/dev.sh) and run this again.\n"
            "Nothing was deleted.",
            file=sys.stderr,
        )
        return 2

    stats = delete(plan)
    print(
        f"\nDeleted {stats['files_removed']} file(s) and {stats['dirs_removed']} "
        f"director(y/ies), freeing {_human(stats['bytes_freed'])}."
    )

    leftover = verify(plan)
    if leftover:
        print("\nWARNING — these survived deletion:\n  " + "\n  ".join(leftover), file=sys.stderr)
        return 1

    if args.no_recreate:
        print(
            "\nSchema NOT recreated (--no-recreate). app.main's lifespan calls "
            "init_db() on boot, so the tables come back when the server starts."
        )
    else:
        tables = recreate()
        print(f"\nRecreated empty schema — {len(tables)} table(s): {', '.join(tables)}")
        print(f"Recreated empty upload directory: {config.UPLOAD_DIR}")
        print(
            "The LangGraph checkpointer file is intentionally NOT recreated: "
            "SqliteSaver builds its own tables on first use."
        )

    print(CLIENT_SIDE_NOTE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
