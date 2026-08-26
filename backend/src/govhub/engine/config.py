"""
Local-only configuration for the Submitter Flow backend.

Everything here is a plain env-overridable constant read once at import — no
managed secret store, no cloud config service. This build is LOCAL ONLY.

It is NOT model-free: pick `azure_openai` or `gemini` and real extraction,
scoring and clarification calls go to that provider. Those settings are the
one thing a user can change while the app runs, so they live in
`app/ai/settings.py` rather than here — this module is import-time constants,
that one is live state. See also app/ai_provider.py.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Two different roots, deliberately kept apart.
#
# PACKAGE_DIR is where the CODE lives (src/govhub/engine). Resources shipped
# with the package — the seed JSON — are addressed from here, so they keep
# working no matter where the service root ends up.
#
# BASE_DIR is the SERVICE root (backend/), the working directory for things
# that are not code: .env, uploads, and the SQLite fallback files. It is three
# levels up because the package sits at backend/src/govhub/engine; this was
# `parent.parent` while the package was backend/app, and moving to a src layout
# silently pointed every one of these paths at src/govhub until it was fixed.
PACKAGE_DIR = Path(__file__).resolve().parent          # src/govhub/engine/
BASE_DIR = Path(__file__).resolve().parents[3]         # backend/

# Loads backend/.env if present. Never overrides an already-set env var (so
# tests that set SUBMITTER_* env vars before importing govhub.engine.* are
# untouched).
# .env itself is gitignored — see .env.example for the variable names without
# values.
load_dotenv(dotenv_path=BASE_DIR / ".env")

# --- Persistence -------------------------------------------------------
# Two stores, two jobs, deliberately separate files:
#   DB_PATH    — the record tables (audit, answers, dispatch artifacts).
#   GRAPH_DB_PATH — the LangGraph checkpointer, the single source of truth
#                   for where each submission's graph run is paused. Kept in
#                   its own file so it is obvious that graph position is
#                   never a column in the record schema.
# `SUBMITTER_DATABASE_URL` is the one knob that decides the engine. Set it to a
# postgresql:// URL and BOTH stores below move to that server; leave it unset
# and everything stays on the two local SQLite files, which is what the test
# suite uses (conftest points the two *_PATH vars at a temp dir, so tests never
# need a running database).
#
# The record store and the checkpointer stay logically separate — see the note
# above — but on Postgres "separate" means separate TABLES on one server rather
# than separate files. Graph position is still never a column in the record
# schema; the checkpointer owns its own `checkpoints`/`writes` tables.
DB_PATH = os.environ.get("SUBMITTER_DB_PATH", str(BASE_DIR / "submitter.db"))
GRAPH_DB_PATH = os.environ.get("SUBMITTER_GRAPH_DB_PATH", str(BASE_DIR / "graph_checkpoints.sqlite"))

_RAW_DATABASE_URL = os.environ.get("SUBMITTER_DATABASE_URL", "").strip() or f"sqlite:///{DB_PATH}"


def is_postgres() -> bool:
    """Which engine the record store and the checkpointer are running on.

    Read in the few places that genuinely have to differ by dialect: the
    engine's connect args, the add-a-column helper, and the checkpointer
    choice. Nothing else in the app should need to know.
    """
    return _RAW_DATABASE_URL.startswith(("postgresql://", "postgres://", "postgresql+"))


def _sqlalchemy_url(url: str) -> str:
    """Pin the psycopg3 driver for SQLAlchemy.

    A bare `postgresql://` makes SQLAlchemy reach for psycopg2, which this
    project does not install — the failure is a ModuleNotFoundError at engine
    construction, far from the config line that caused it. `postgres://` is
    accepted too because that is what several hosted providers hand out.
    Normalising here means every URL form a person might paste in works, and
    no caller has to remember the dialect suffix.
    """
    if url.startswith("postgresql+"):
        return url  # an explicit driver was chosen; respect it
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


# What SQLAlchemy connects with.
DATABASE_URL = _sqlalchemy_url(_RAW_DATABASE_URL)

# What raw psycopg connects with — the LangGraph checkpointer opens its own
# connection and does not understand SQLAlchemy's `+driver` suffix.
PSYCOPG_URL = _RAW_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)

# --- "Evidence" storage (stand-in for S3 evidence/<submission_id>/<filename>) --
UPLOAD_DIR = Path(os.environ.get("SUBMITTER_UPLOAD_DIR", str(BASE_DIR / "uploads")))

# --- Document upload limits (Documents phase 2) -------------------------
MAX_UPLOAD_BYTES = int(os.environ.get("SUBMITTER_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))  # 10 MB
ALLOWED_DOC_EXTENSIONS = {"docx": "docx", "pptx": "pptx", "pdf": "pdf"}

# --- Locally-seeded rule set version label (stands in for the Admin flow's
# published, versioned trigger-rule set in S3) ---------------------------
RULESET_VERSION = "local-seed-v1"

# UI identity is backend data. A deployment can replace this document without
# rebuilding or editing the frontend.
WORKSPACE_IDENTITY_PATH = Path(os.environ.get(
    "SUBMITTER_WORKSPACE_IDENTITY_PATH",
    str(PACKAGE_DIR / "seed" / "workspace_identity.json"),
))

# --- CORS ---------------------------------------------------------------
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "SUBMITTER_CORS_ORIGINS", "http://localhost:5174,http://127.0.0.1:5174"
).split(",") if o.strip()]

# --- Auth (local stand-in) ----------------------------------------------
# The real contract requires an Okta-issued JWT validated by a Lambda
# Authorizer (security: okta_jwt in openapi.yaml). There is no Okta, no API
# Gateway, and no Lambda Authorizer in this local build. We accept any
# `Authorization: Bearer <token>` header (the frontend always sends one —
# see frontend/src/api/client.ts) without cryptographic verification, and
# derive a stable local actor identity from it for the audit trail. This is
# a deliberate, documented local-only simplification — see README.md.
DEFAULT_ACTOR = os.environ.get("SUBMITTER_DEFAULT_ACTOR", "submitter-local@example.com")

# --- AI provider ---------------------------------------------------------
# The live values are in app/ai/settings.py, which reads these at import and
# can then be changed from the settings panel without a restart.
#
#   "stub" (default) — zero network calls, deterministic. Always what the test
#     suite runs against: conftest.py pins AI_PROVIDER=stub, so tests never
#     spend tokens or need credentials.
#   "azure_openai"   — Chat Completions on an Azure OpenAI deployment.
#   "gemini"         — Google Generative Language API.
#   "ehap"           — the sanctioned Elevance model gateway. Selectable only
#                       through the environment (see docs/adr/0001); the
#                       in-app settings panel does not list it.
#
# NEVER hardcode a key here or anywhere in source. Set them in backend/.env
# (gitignored) or through the settings panel, which writes to the same file.
AI_PROVIDER = os.environ.get("AI_PROVIDER", "stub").strip().lower()
