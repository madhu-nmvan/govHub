#!/usr/bin/env bash
#
# One-shot local setup: dependencies, databases, demo accounts, .env.
#
# Safe to run against a machine that ALREADY has Postgres and a `gov_hub`
# database. By default nothing is dropped — the script creates what is
# missing and upserts the demo accounts. Wiping data requires --reset, and
# --reset asks first unless you also pass --yes.
#
#   ./scripts/setup.sh                 set up, keep any existing data
#   ./scripts/setup.sh --reset         wipe and rebuild the database (asks)
#   ./scripts/setup.sh --reset --yes   same, no prompt (CI)
#   ./scripts/setup.sh --skip-deps     databases only, don't touch venvs/npm
#
# DATABASE_URL overrides the Postgres target if yours is not on the default.
# POSTGRES_ADMIN_URL can supply an administrative connection used only to
# create the local role/database; it is never written to application config.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DEFAULT_DB_URL=postgresql://govhub:govhub@localhost:5432/gov_hub
CONFIGURED_DB_URL=${DATABASE_URL:-$DEFAULT_DB_URL}
case "$CONFIGURED_DB_URL" in
  postgresql+psycopg://*) DB_URL="postgresql://${CONFIGURED_DB_URL#postgresql+psycopg://}" ;;
  *) DB_URL=$CONFIGURED_DB_URL ;;
esac
DB_NAME=$(printf '%s' "${DB_URL##*/}" | cut -d'?' -f1)
if [ "$DB_URL" = "$DEFAULT_DB_URL" ]; then
  ADMIN_URL=${POSTGRES_ADMIN_URL:-postgresql:///postgres}
else
  ADMIN_URL=${POSTGRES_ADMIN_URL:-"${DB_URL%/*}/postgres"}
fi

RESET=0; ASSUME_YES=0; SKIP_DEPS=0
for arg in "$@"; do
  case "$arg" in
    --reset) RESET=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    --skip-deps) SKIP_DEPS=1 ;;
    -h|--help) awk 'NR>1 && /^#/ {sub(/^# ?/,""); print; next} NR>1 {exit}' "$0"; exit 0 ;;
    *) echo "unknown option: $arg (try --help)" >&2; exit 2 ;;
  esac
done

say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '\n\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- preflight
say "Checking prerequisites"
# Resolving a name is not the same as it working, and `set -e` does not cover
# the difference: a command substitution that fails inside an argument does not
# set the enclosing command's exit status, so a dead interpreter printed an
# empty version and the script carried on to fail much later. pyenv shims that
# point at an uninstalled version fail exactly this way (as does the Microsoft
# Store alias on the Windows side). The only honest test is to run it.
# Sets PYTHON to the first candidate that executes and is new enough.
PYTHON=""; PY_VER=""; PY_TOO_OLD=""
for cand in python3 python py; do
  command -v "$cand" >/dev/null 2>&1 || continue
  v=$("$cand" -c 'import sys;print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null) || continue
  [ -n "$v" ] || continue
  # 3.11 minimum, compared numerically so 3.9 does not beat 3.11 as a string.
  if [ "$(printf '%s\n3.11\n' "$v" | sort -t. -k1,1n -k2,2n | head -1)" != "3.11" ]; then
    PY_TOO_OLD="$PY_TOO_OLD $cand ($v)"; continue
  fi
  PYTHON="$cand"; PY_VER="$v"; break
done
if [ -z "$PYTHON" ]; then
  [ -n "$PY_TOO_OLD" ] && die "Python 3.11+ required; found only$PY_TOO_OLD."
  die "No working python found. Install Python 3.11+ and re-run."
fi
ok "python $PY_VER ($PYTHON)"
if [ "$SKIP_DEPS" -eq 0 ]; then
  command -v npm >/dev/null || die "npm not found — install Node.js."
  ok "npm $(npm --version)"
fi
command -v psql >/dev/null || die "psql not found — install the PostgreSQL client tools."

# Reachability is checked against the SERVER (the postgres database), not the
# app database, so "server is down" and "database does not exist yet" stay
# two different messages instead of one confusing failure.
if ! psql "$ADMIN_URL" -Atqc 'select 1' >/dev/null 2>&1; then
  die "Cannot reach PostgreSQL at ${ADMIN_URL%/*}.
     Start it first — e.g.  brew services start postgresql@16
     or point DATABASE_URL at your own instance:
       DATABASE_URL=postgresql://user:pass@host:5432/gov_hub ./scripts/setup.sh"
fi
ok "PostgreSQL reachable"

# ------------------------------------------------------------- dependencies
if [ "$SKIP_DEPS" -eq 0 ]; then
  say "Installing dependencies"
  # One virtualenv. The workspace service's requirements were a strict subset
  # of the engine's, so the second env only ever added drift; the slim list
  # survives as requirements-workspace.txt for Lambda packaging.
  for svc in backend; do
    if [ ! -x "$ROOT/$svc/.venv/bin/python" ]; then
      "$PYTHON" -m venv "$ROOT/$svc/.venv"
    fi
    # Not `.venv/bin/pip` directly: a venv created by `uv venv` has no pip in
    # it at all, so that path is simply absent and the install dies with a
    # confusing "no such file". Prefer the venv's own pip module, fall back to
    # uv against that venv, and only then give up with a message that says
    # what to do.
    VENV="$ROOT/$svc/.venv"
    if "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
      "$VENV/bin/python" -m pip install -q -r "$ROOT/$svc/requirements.txt"
    elif command -v uv >/dev/null 2>&1; then
      VIRTUAL_ENV="$VENV" uv pip install -q -r "$ROOT/$svc/requirements.txt"
    else
      die "$svc/.venv has no pip and uv is not installed.
     Delete $svc/.venv and re-run, or install uv (https://docs.astral.sh/uv/)."
    fi
    ok "$svc virtualenv ready"
  done
  (cd "$ROOT/frontend" && npm install --silent)
  ok "frontend node_modules ready"
fi

TA_PY="$ROOT/backend/.venv/bin/python"
[ -x "$TA_PY" ] || TA_PY="$PYTHON"

# --------------------------------------------------------------- postgres
say "PostgreSQL: $DB_NAME"

# Bootstrap the documented local development principal before connecting as
# it. This branch is deliberately limited to the exact local default: custom
# DATABASE_URL targets are assumed to be provisioned by their owner/provider.
if [ "$DB_URL" = "$DEFAULT_DB_URL" ]; then
  psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -qc \
    "DO \$\$ BEGIN
       IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'govhub') THEN
         CREATE ROLE govhub LOGIN PASSWORD 'govhub';
       ELSE
         ALTER ROLE govhub WITH LOGIN PASSWORD 'govhub';
       END IF;
     END \$\$;" >/dev/null
  ok "role govhub ready"
fi

DB_EXISTS=$(psql "$ADMIN_URL" -Atqc "select 1 from pg_database where datname = '$DB_NAME'" 2>/dev/null || true)

if [ "$RESET" -eq 1 ] && [ -n "$DB_EXISTS" ]; then
  ROWS=$(psql "$DB_URL" -Atqc "select count(*) from govhub_items" 2>/dev/null || echo 0)
  if [ "$ASSUME_YES" -eq 0 ]; then
    warn "Database '$DB_NAME' already exists and holds $ROWS records."
    printf '  This will DROP it and everything in it. Type the database name to confirm: '
    read -r reply
    [ "$reply" = "$DB_NAME" ] || die "Not confirmed — nothing was changed."
  fi
  psql "$ADMIN_URL" -qc "DROP DATABASE IF EXISTS \"$DB_NAME\" WITH (FORCE)" >/dev/null
  DB_EXISTS=""
  ok "dropped $DB_NAME"
fi

if [ -z "$DB_EXISTS" ]; then
  if [ "$DB_URL" = "$DEFAULT_DB_URL" ]; then
    psql "$ADMIN_URL" -qc "CREATE DATABASE \"$DB_NAME\" OWNER govhub" >/dev/null
  else
    psql "$ADMIN_URL" -qc "CREATE DATABASE \"$DB_NAME\"" >/dev/null
  fi
  ok "created $DB_NAME"
else
  ok "using the existing $DB_NAME (pass --reset to rebuild it)"
fi

psql "$DB_URL" -qf "$ROOT/backend/migrations/001_schema.sql" >/dev/null
ok "schema applied"

# ------------------------------------------------------------ demo accounts
say "Demo accounts"
DATABASE_URL="$DB_URL" "$TA_PY" "$ROOT/scripts/seed_accounts.py"

# The full demo dataset is optional: its source file is gitignored, so a
# fresh clone legitimately does not have it. Accounts alone are enough to
# sign in and drive the app.
if [ -f "$ROOT/backend/govhub-local-table.json" ]; then
  say "Demo dataset"
  (cd "$ROOT/backend" && DATABASE_URL="$DB_URL" PYTHONPATH=src "$TA_PY" -m govhub.workspace.store.seed >/dev/null) \
    && ok "requests, packages and reporting data loaded" \
    || warn "seed_postgres.py failed — accounts are still usable"
else
  warn "backend/govhub-local-table.json not present (gitignored)."
  warn "You can sign in and use the app; the pre-baked demo requests are absent."
fi

# -------------------------------------------------- engine (same postgres)
say "Engine database"
# The engine's records and its LangGraph checkpoints live in the SAME database
# as the task/admin service, so --reset already dropped them along with it
# above and there is no second database to clear. What is left here is the
# state that is not in Postgres: uploaded documents, plus the two SQLite files
# a checkout from before the consolidation still has lying around.
if [ "$RESET" -eq 1 ]; then
  rm -rf "$ROOT/backend/uploads"
  rm -f "$ROOT/backend/submitter.db" "$ROOT/backend/graph_checkpoints.sqlite"
  ok "uploads cleared (engine tables went with $DB_NAME)"
else
  ok "shares $DB_NAME — its tables are created on first start"
fi

# ------------------------------------------------------------------- .env
say "AI provider"
ENV_FILE="$ROOT/backend/.env"
if [ ! -f "$ENV_FILE" ]; then
  cp "$ROOT/backend/.env.example" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  ok "created backend/.env from the template"
fi

# The engine reads its storage from .env, never from this script's environment,
# so the URL has to be written in. Authoritative on every run, not just on
# first create: setup has just built the database at $DB_URL, and leaving a
# stale value here would start the engine against a different store than the
# one it seeded — which fails as missing data at runtime, far from its cause.
"$PYTHON" - "$ENV_FILE" "$DB_URL" <<'PY'
import pathlib, sys
path, url = pathlib.Path(sys.argv[1]), sys.argv[2]
lines = path.read_text().splitlines()
app_url = url.replace("postgresql://", "postgresql+psycopg://", 1)
settings = {
    "GOVHUB_STORE": "postgres",
    "DATABASE_URL": app_url,
    "SUBMITTER_DATABASE_URL": app_url,
}
seen = set()
for i, line in enumerate(lines):
    key = line.lstrip("# ").partition("=")[0]
    if key in settings:
        lines[i] = f"{key}={settings[key]}"
        seen.add(key)
for key, value in settings.items():
    if key not in seen:
        lines.append(f"{key}={value}")
path.write_text("\n".join(lines) + "\n")
PY
ok "engine pointed at $DB_NAME"
CURRENT_KEY=$(grep -E '^GEMINI_API_KEY=' "$ENV_FILE" | cut -d= -f2- || true)
if [ -z "$CURRENT_KEY" ] && [ -n "${GEMINI_API_KEY:-}" ]; then
  # Written via python so a key containing / or & cannot break the edit.
  GEMINI_API_KEY="$GEMINI_API_KEY" "$PYTHON" - "$ENV_FILE" <<'PY'
import os, sys, pathlib
p = pathlib.Path(sys.argv[1]); key = os.environ["GEMINI_API_KEY"]
lines = []
for line in p.read_text().splitlines():
    if line.startswith("GEMINI_API_KEY="): line = f"GEMINI_API_KEY={key}"
    elif line.startswith("AI_PROVIDER="):   line = "AI_PROVIDER=gemini"
    lines.append(line)
p.write_text("\n".join(lines) + "\n")
PY
  ok "Gemini key written from \$GEMINI_API_KEY, provider set to gemini"
elif [ -n "$CURRENT_KEY" ]; then
  ok "Gemini key already set"
else
  warn "No Gemini key yet. The app runs without one (built-in provider);"
  warn "extraction and the chat assistant need one. Either:"
  warn "  GEMINI_API_KEY=your-key ./scripts/setup.sh --skip-deps"
  warn "  or edit backend/.env, or paste it in the in-app settings dialog."
fi

# ------------------------------------------------------------------- done
say "Ready"
cat <<'DONE'
  Start it:   ./scripts/dev.sh          then open http://127.0.0.1:5173/

  Sign in with any of these — the password is the username:

    demosub     Submitter
    demorev     Reviewer
    demodec     Reviewer (decision rights)
    demotfl     Task Force Lead
    demoadmin   Admin
DONE
