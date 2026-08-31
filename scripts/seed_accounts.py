#!/usr/bin/env python3
"""Create the seven demo sign-in accounts in Postgres.

Deliberately independent of `task_admin_backend/govhub-local-table.json`.
That file is gitignored, so a fresh clone does not have it and
`seed_postgres.py` cannot run at all — which meant nobody could sign in to a
newly cloned checkout. The accounts are reproducible from nothing but a
username, so they are built here rather than read from a file that may not
exist.

The password of every demo account IS its username. The stored value is an
scrypt digest salted with the NORMALIZED username, matching
task_admin_backend/service.password_hash exactly — the two must agree or
login silently rejects a correct password.

Idempotent: re-running upserts, so it is safe against a database that already
has these rows.
"""
from __future__ import annotations

import hashlib
import os
import sys

# (username, display name, role). The password is always the username.
DEMO_ACCOUNTS: list[tuple[str, str, str]] = [
    ("demosub", "Demo Sub", "request-owner"),
    ("demorev", "Devon Pike", "expert-reviewer"),
    ("demodec", "Marcus Bell", "decision-owner"),
    ("demotfl", "Demo TFL", "taskforce-lead"),
    ("demotflj", "Jennifer Hartman", "taskforce-lead"),
    ("demotfll", "Lysa Rowe", "taskforce-lead"),
    ("demoadmin", "Maya Thompson", "administrator"),
]


def password_hash(username: str, password: str) -> str:
    """Byte-for-byte the same as task_admin_backend/service.password_hash.

    Kept as a copy rather than an import because this script must run before
    that service's dependencies are installed. Any change there has to be
    mirrored here; `--check` below is what catches it if it is not.
    """
    return hashlib.scrypt(
        password.encode(),
        salt=f"govhub-review-demo:{username}".encode(),
        n=2**14, r=8, p=1, dklen=32,
    ).hex()


def rows() -> list[tuple[str, str, str, str]]:
    # The salt uses the normalized (stripped, lowercased) username because
    # that is what the login endpoint has by the time it verifies; the
    # password itself is hashed as typed.
    return [(u, name, password_hash(u.strip().lower(), u), role) for u, name, role in DEMO_ACCOUNTS]


def main() -> int:
    if "--check" in sys.argv:
        # Prove this file still agrees with the service it mirrors.
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "src"))
        try:
            from govhub.workspace.services.admin import password_hash as theirs  # type: ignore
        except Exception as exc:
            print(f"cannot import the service to compare against: {exc}")
            return 2
        bad = [u for u, _, _ in DEMO_ACCOUNTS
               if theirs(u.strip().lower(), u) != password_hash(u.strip().lower(), u)]
        print("hashes match the service" if not bad else f"DRIFT on {bad}")
        return 0 if not bad else 1

    url = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://govhub:govhub@localhost:5432/gov_hub",
    ).replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        import psycopg
    except ImportError:
        print("psycopg is not installed — run this with task_admin_backend/.venv/bin/python")
        return 2

    with psycopg.connect(url) as connection:
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO govhub_users (username, name, password, role)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (username) DO UPDATE
                SET name = EXCLUDED.name,
                    password = EXCLUDED.password,
                    role = EXCLUDED.role
                """,
                rows(),
            )
        connection.commit()

    print(f"seeded {len(DEMO_ACCOUNTS)} demo accounts (password = username)")
    for username, name, role in DEMO_ACCOUNTS:
        print(f"  {username:11s} / {username:11s}  {name:18s} {role}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
