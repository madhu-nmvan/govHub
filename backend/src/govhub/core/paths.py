"""The four roots, resolved once.

Every module that needs a file used to re-derive its own root with a
`parents[N]` chain, and every one of those broke silently the moment the
package moved: the expression still evaluates, it just points somewhere that
does not exist, and the failure surfaces far away as a FileNotFoundError. They
are counted here once instead, so a future move is one edit.

Resources that ship WITH a package (seed JSON, reporting fixtures) should be
addressed relative to that package's own `__file__`, not from here — they move
with the code and should not depend on where the service root is.
"""
from __future__ import annotations

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]  # backend/src/govhub
SRC_ROOT = PACKAGE_ROOT.parent                      # backend/src
BACKEND_ROOT = SRC_ROOT.parent                      # backend
REPO_ROOT = BACKEND_ROOT.parent                     # the checkout

# Not code: the runtime data and documents that live beside the services.
DOCS_DIR = REPO_ROOT / "docs"
MIGRATIONS_DIR = BACKEND_ROOT / "migrations"
LOCAL_TABLE_PATH = BACKEND_ROOT / "govhub-local-table.json"
