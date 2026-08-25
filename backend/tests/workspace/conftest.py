"""Workspace-suite fixtures.

The engine's tests/conftest.py redirects the engine at a throwaway SQLite file
and pins AI_PROVIDER; none of that applies here. What this suite does need is
the local JSON table rather than a real PostgreSQL — the workspace store
defaults to `postgres` (see govhub.workspace.store.table), so without this the
whole suite would run against the developer's live govhub database, creating
and rewriting rows in it exactly as the engine suite once did.
"""
from __future__ import annotations

import os

os.environ["GOVHUB_STORE"] = "local"
