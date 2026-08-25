"""
The suite must never touch a real database.

These assert the guarantee `conftest.py` sets up, from inside a running test —
the only place that can see what the app actually resolved to rather than what
the guard intended.

This file exists because the guarantee broke once, silently. `conftest` popped
`SUBMITTER_DATABASE_URL` from the environment, which was airtight until
`scripts/setup.sh` started writing that same name into `backend/.env`:
`app/config.py` calls `load_dotenv()` at import, `load_dotenv` fills in names
that are *absent*, and so the value conftest had just removed came back from
`.env` pointing at the developer's live database. Every test then ran against
real data. Nothing failed — a suite that wipes the wrong database still passes.
"""
from __future__ import annotations

import os
import tempfile

from govhub.engine import config


def test_database_is_not_a_real_one() -> None:
    """The resolved database is a throwaway, whatever .env or the shell says."""
    opted_in = os.environ.get("SUBMITTER_TEST_DATABASE_URL", "").strip()
    if opted_in:
        # The deliberate Postgres opt-in: the URL is whatever the developer
        # named, so the only thing assertable is that it is the one they asked
        # for and not something inherited.
        assert config.DATABASE_URL.endswith(opted_in.split("/")[-1])
        return

    assert not config.is_postgres(), (
        f"suite resolved to Postgres at {config.DATABASE_URL!r}. Tests create, "
        "truncate and rewrite rows — this would have run against real data. "
        "Set SUBMITTER_TEST_DATABASE_URL to opt into a THROWAWAY Postgres."
    )
    assert config.DATABASE_URL.startswith(tempfile.gettempdir(), len("sqlite:///")), (
        f"suite database {config.DATABASE_URL!r} is outside the temp directory"
    )


def test_writable_paths_are_all_throwaway() -> None:
    """Uploads and the .env the settings API writes through to are temp too."""
    tmp = tempfile.gettempdir()
    for name in ("UPLOAD_DIR", "GRAPH_DB_PATH", "DB_PATH"):
        value = str(getattr(config, name))
        assert value.startswith(tmp), f"config.{name} = {value!r} is not throwaway"

    # Not a config attribute — the settings API resolves this env var itself
    # when it writes a published provider key back to disk. It is checked here
    # because a real value means the suite would overwrite a developer's key.
    env_file = os.environ.get("SUBMITTER_ENV_FILE", "")
    assert env_file.startswith(tmp), f"SUBMITTER_ENV_FILE = {env_file!r} is not throwaway"
