"""Configuration shared by both services.

Service-specific settings stay with their service — the engine's AI provider
and upload directory are not the workspace's business, and vice versa. What
lives here is the small set of things that genuinely describe the deployment
rather than one half of it.
"""
from __future__ import annotations

import os

DEFAULT_POSTGRES_URL = "postgresql://govhub:govhub@localhost:5432/gov_hub"


def postgres_url(default: str | None = DEFAULT_POSTGRES_URL) -> str | None:
    """The raw-psycopg PostgreSQL URL, under either configuration name.

    The engine and the workspace grew up as separate deployments and picked
    different names for the same setting — `SUBMITTER_DATABASE_URL` and
    `DATABASE_URL`. Consolidating them onto one database did not merge the two
    knobs, so setting only one left the other service quietly on its own
    default: the engine on the migrated data and the workspace on a database
    that may not be the same one, with nothing to say so.

    `DATABASE_URL` wins when both are set, because that is the name the
    workspace already documented and the one setup.sh exports for psql.
    """
    for name in ("DATABASE_URL", "SUBMITTER_DATABASE_URL"):
        value = os.environ.get(name, "").strip()
        if value:
            return value.replace("postgresql+psycopg://", "postgresql://", 1)
    return default.replace("postgresql+psycopg://", "postgresql://", 1) if default else None
