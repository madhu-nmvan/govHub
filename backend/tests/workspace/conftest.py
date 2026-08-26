"""Workspace-suite fixtures.

The engine's tests/conftest.py redirects the engine at a throwaway SQLite file
and pins AI_PROVIDER; none of that applies here. What this suite does need is
the local JSON table rather than a real PostgreSQL — the workspace store
defaults to `postgres` (see govhub.workspace.store.table), so without this the
whole suite would run against the developer's live govhub database, creating
and rewriting rows in it exactly as the engine suite once did.

AI_PROVIDER is pinned here for the same reason the engine suite pins it — the
workspace is about to start reading the setting through the model-gateway seam
(ticket 02), and without the pin a developer with EHAP selected in their own
environment would have the workspace suite make real gateway calls. Set now
while the change is still inert so the guard is in place before it matters.
"""
from __future__ import annotations

import os

os.environ["GOVHUB_STORE"] = "local"
os.environ["AI_PROVIDER"] = "stub"
