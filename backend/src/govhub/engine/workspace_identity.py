"""Backend-owned display identity for the submitter workspace."""
from __future__ import annotations

import json
from functools import lru_cache

from govhub.engine import config, schemas


@lru_cache(maxsize=1)
def get() -> schemas.WorkspaceIdentity:
    """Load and validate the configured identity document once per process."""
    with config.WORKSPACE_IDENTITY_PATH.open(encoding="utf-8") as source:
        return schemas.WorkspaceIdentity.model_validate(json.load(source))
