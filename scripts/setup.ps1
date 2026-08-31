<#
.SYNOPSIS
One-shot local setup: dependencies, databases, demo accounts, .env.

.DESCRIPTION
The Windows counterpart of scripts/setup.sh, with identical behaviour and
identical flags. Kept as a separate file rather than asking Windows users to
install a POSIX shell, because the blocker is not shell syntax — a Windows
virtualenv puts its executables in .venv\Scripts, not .venv/bin, so the .sh
script cannot work here even under Git Bash.

Safe to run against a machine that ALREADY has Postgres and a `gov_hub`
database. By default nothing is dropped — it creates what is missing and
upserts the demo accounts. Wiping data requires -Reset, and -Reset asks first
unless you also pass -Yes.

.EXAMPLE
  .\scripts\setup.ps1                 set up, keep any existing data
  .\scripts\setup.ps1 -Reset          wipe and rebuild the database (asks)
  .\scripts\setup.ps1 -Reset -Yes     same, no prompt (CI)
  .\scripts\setup.ps1 -SkipDeps       databases only, don't touch venvs/npm

.NOTES
$env:DATABASE_URL overrides the Postgres target if yours is not on the default
localhost:5432/gov_hub — point it anywhere and nothing else changes.
POSTGRES_ADMIN_URL can supply the administrative connection used to create
the local role/database; it is never written to application config.
#>
[CmdletBinding()]
param(
    [switch]$Reset,
    [switch]$Yes,
    [switch]$SkipDeps
)

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$DefaultDbUrl = 'postgresql://govhub:govhub@localhost:5432/gov_hub'
$ConfiguredDbUrl = if ($env:DATABASE_URL) { $env:DATABASE_URL } else { $DefaultDbUrl }
$DbUrl = $ConfiguredDbUrl -replace '^postgresql\+psycopg://', 'postgresql://'
$DbName = ($DbUrl -split '/')[-1] -split '\?' | Select-Object -First 1
$AdminUrl = if ($env:POSTGRES_ADMIN_URL) {
    $env:POSTGRES_ADMIN_URL
} elseif ($DbUrl -eq $DefaultDbUrl) {
    'postgresql://postgres@localhost:5432/postgres'
} else {
    ($DbUrl -replace '/[^/]*$', '/postgres')
}

function Say  { param($m) Write-Host ''; Write-Host $m -ForegroundColor White }
function Ok   { param($m) Write-Host '  ' -NoNewline; Write-Host '/' -ForegroundColor Green -NoNewline; Write-Host " $m" }
function Warn { param($m) Write-Host '  ' -NoNewline; Write-Host '!' -ForegroundColor Yellow -NoNewline; Write-Host " $m" }
function Die  { param($m) Write-Host ''; Write-Host "x $m" -ForegroundColor Red; exit 1 }

function Have { param($c) [bool](Get-Command $c -ErrorAction SilentlyContinue) }

# Resolving a name is not the same as it working, and for `python` on Windows
# the difference is the common case: the name is normally taken by the
# Microsoft Store "App Execution Alias", which Get-Command finds happily and
# which then opens the Store instead of running Python. pyenv shims fail the
# same way on Unix. Both look installed and fail the moment they are used, so
# the only honest test is to execute the interpreter and see if it answers.
# Returns the version string, or $null if this name is not a usable Python.
function PythonVersion {
    param($Exe)
    if (-not (Have $Exe)) { return $null }
    $v = & $Exe -c 'import sys;print(".".join(map(str,sys.version_info[:3])))' 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $v) { return $null }
    return "$v".Trim()
}

# A Windows virtualenv is .venv\Scripts; a venv made under WSL/Git Bash in the
# same tree is .venv/bin. Checking both means this script keeps working on a
# checkout that has been used from either side.
function VenvExe {
    param($ServiceDir, $Exe)
    foreach ($sub in @('Scripts', 'bin')) {
        foreach ($ext in @('.exe', '')) {
            $p = Join-Path $ServiceDir ".venv/$sub/$Exe$ext"
            if (Test-Path $p) { return $p }
        }
    }
    return $null
}

# ---------------------------------------------------------------- preflight
Say 'Checking prerequisites'

# `py` is the Windows launcher and is last only because it does not exist on
# Unix; each candidate is proven by execution, so the order is a preference,
# not a guess.
$Python = $null; $pyVer = $null; $tooOld = @()
foreach ($cand in @('python3', 'python', 'py')) {
    $v = PythonVersion $cand
    if (-not $v) { continue }
    if ([version]$v -lt [version]'3.11') { $tooOld += "$cand ($v)"; continue }
    $Python = $cand; $pyVer = $v; break
}
if (-not $Python) {
    if ($tooOld) { Die "Python 3.11+ required; found only $($tooOld -join ', ')." }
    Die 'No working python found. Install Python 3.11+ and re-run.
     If `python` is on PATH but does nothing, it is probably the Microsoft
     Store alias: Settings > Apps > Advanced app settings > App execution
     aliases, and turn off the python.exe entries.'
}
Ok "python $pyVer ($Python)"

if (-not $SkipDeps) {
    if (-not (Have 'npm')) { Die 'npm not found - install Node.js.' }
    Ok "npm $(npm --version)"
}

if (-not (Have 'psql')) { Die 'psql not found - install the PostgreSQL client tools.' }

# Reachability is checked against the SERVER (the postgres database), not the
# app database, so "server is down" and "database does not exist yet" stay two
# different messages instead of one confusing failure.
$null = & psql $AdminUrl -Atqc 'select 1' 2>$null
if ($LASTEXITCODE -ne 0) {
    Die @"
Cannot reach PostgreSQL at $($AdminUrl -replace '/[^/]*$','').
     Start it first - e.g.  net start postgresql-x64-16
     or point DATABASE_URL at your own instance:
       `$env:DATABASE_URL='postgresql://user:pass@host:5432/gov_hub'; .\scripts\setup.ps1
"@
}
Ok 'PostgreSQL reachable'

# ------------------------------------------------------------- dependencies
if (-not $SkipDeps) {
    Say 'Installing dependencies'
    # One virtualenv. The workspace service's requirements were a strict subset
    # of the engine's, so the second env only ever added drift; the slim list
    # survives as requirements-workspace.txt for Lambda packaging.
    foreach ($svc in @('backend')) {
        $svcDir = Join-Path $Root $svc
        $venv = Join-Path $svcDir '.venv'
        if (-not (VenvExe $svcDir 'python')) {
            & $Python -m venv $venv
        }
        $venvPy = VenvExe $svcDir 'python'
        $reqs = Join-Path $svcDir 'requirements.txt'

        # Not the pip executable directly: a venv created by `uv venv` has no
        # pip in it at all, so that path is simply absent and the install dies
        # with a confusing "no such file". Prefer the venv's own pip module,
        # fall back to uv against that venv, and only then give up with a
        # message that says what to do. Mirrors setup.sh exactly.
        & $venvPy -m pip --version *> $null
        if ($LASTEXITCODE -eq 0) {
            & $venvPy -m pip install -q -r $reqs
        } elseif (Have 'uv') {
            $env:VIRTUAL_ENV = $venv
            & uv pip install -q -r $reqs
        } else {
            Die "$svc\.venv has no pip and uv is not installed.
     Delete $svc\.venv and re-run, or install uv (https://docs.astral.sh/uv/)."
        }
        Ok "$svc virtualenv ready"
    }
    Push-Location (Join-Path $Root 'frontend')
    try { & npm install --silent } finally { Pop-Location }
    Ok 'frontend node_modules ready'
}

$TaPy = VenvExe (Join-Path $Root 'backend') 'python'
if (-not $TaPy) { $TaPy = $Python }

# --------------------------------------------------------------- postgres
Say "PostgreSQL: $DbName"
if ($DbUrl -eq $DefaultDbUrl) {
    & psql $AdminUrl -v ON_ERROR_STOP=1 -qc @"
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'govhub') THEN
    CREATE ROLE govhub LOGIN PASSWORD 'govhub';
  ELSE
    ALTER ROLE govhub WITH LOGIN PASSWORD 'govhub';
  END IF;
END `$`$;
"@
    if ($LASTEXITCODE -ne 0) { Die 'Could not create the local govhub role.' }
    Ok 'role govhub ready'
}
$DbExists = & psql $AdminUrl -Atqc "select 1 from pg_database where datname = '$DbName'" 2>$null

if ($Reset -and $DbExists) {
    $rows = & psql $DbUrl -Atqc 'select count(*) from govhub_items' 2>$null
    if (-not $rows) { $rows = 0 }
    if (-not $Yes) {
        Warn "Database '$DbName' already exists and holds $rows records."
        $reply = Read-Host '  This will DROP it and everything in it. Type the database name to confirm'
        if ($reply -ne $DbName) { Die 'Not confirmed - nothing was changed.' }
    }
    $null = & psql $AdminUrl -qc "DROP DATABASE IF EXISTS `"$DbName`" WITH (FORCE)"
    $DbExists = $null
    Ok "dropped $DbName"
}

if (-not $DbExists) {
    $createDatabase = if ($DbUrl -eq $DefaultDbUrl) {
        "CREATE DATABASE `"$DbName`" OWNER govhub"
    } else {
        "CREATE DATABASE `"$DbName`""
    }
    $null = & psql $AdminUrl -qc $createDatabase
    Ok "created $DbName"
} else {
    Ok "using the existing $DbName (pass -Reset to rebuild it)"
}

$null = & psql $DbUrl -qf (Join-Path $Root 'backend/migrations/001_schema.sql')
Ok 'schema applied'

# ------------------------------------------------------------ demo accounts
Say 'Demo accounts'
$env:DATABASE_URL = $DbUrl
& $TaPy (Join-Path $Root 'scripts/seed_accounts.py')
# Same reason as the .env write below: a native command's exit code does not
# raise. Without this, a failed seed leaves a database with no accounts in it
# and the first symptom is being unable to sign in.
if ($LASTEXITCODE -ne 0) { Die 'Seeding the demo accounts failed.' }

# The full demo dataset is optional: its source file is gitignored, so a fresh
# clone legitimately does not have it. Accounts alone are enough to sign in
# and drive the app.
$localTable = Join-Path $Root 'backend/govhub-local-table.json'
if (Test-Path $localTable) {
    Say 'Demo dataset'
    Push-Location (Join-Path $Root 'backend')
    try {
        $env:PYTHONPATH = 'src'
        $null = & $TaPy '-m' 'govhub.workspace.store.seed'
        if ($LASTEXITCODE -eq 0) { Ok 'requests, packages and reporting data loaded' }
        else { Warn 'seed_postgres.py failed - accounts are still usable' }
    } finally { Pop-Location }
} else {
    Warn 'backend/govhub-local-table.json not present (gitignored).'
    Warn 'You can sign in and use the app; the pre-baked demo requests are absent.'
}

# -------------------------------------------------- engine (same postgres)
Say 'Engine database'
# The engine's records and its LangGraph checkpoints live in the SAME database
# as the task/admin service, so -Reset already dropped them along with it above
# and there is no second database to clear. What is left here is the state that
# is not in Postgres: uploaded documents, plus the two SQLite files a checkout
# from before the consolidation still has lying around.
if ($Reset) {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $Root 'backend/uploads')
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Root 'backend/submitter.db')
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Root 'backend/graph_checkpoints.sqlite')
    Ok "uploads cleared (engine tables went with $DbName)"
} else {
    Ok "shares $DbName - its tables are created on first start"
}

# ------------------------------------------------------------------- .env
Say 'AI provider'
$EnvFile = Join-Path $Root 'backend/.env'
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $Root 'backend/.env.example') $EnvFile
    # The .sh script chmod 600s this. NTFS inherits directory ACLs instead;
    # locking it down properly is a per-machine decision, so this only warns
    # rather than pretending a mode bit was applied.
    Ok 'created backend/.env from the template'
    Warn 'backend/.env inherits folder permissions - restrict it if this machine is shared.'
}

# The engine reads its storage from .env, never from this script's environment,
# so the URL has to be written in. Authoritative on every run, not just on first
# create: setup has just built the database at $DbUrl, and leaving a stale value
# here would start the engine against a different store than the one it seeded —
# which fails as missing data at runtime, far from its cause. Single-quoted
# here-string so PowerShell does not interpolate into the Python source.
& $Python -c @'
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
'@ $EnvFile $DbUrl
# Checked explicitly. $ErrorActionPreference='Stop' governs PowerShell errors,
# NOT the exit code of a native command, so without this the step prints its
# success line whether or not it wrote anything — and the engine then starts on
# SQLite against an empty database with nothing on screen to say why. (The .sh
# script gets this free from `set -e`.) Not fixed by turning on
# $PSNativeCommandUseErrorActionPreference: the psql probes above are written
# to tolerate a non-zero exit and would start throwing instead.
if ($LASTEXITCODE -ne 0) { Die "Could not write SUBMITTER_DATABASE_URL into backend\.env." }
Ok "engine pointed at $DbName"

$currentKey = (Select-String -Path $EnvFile -Pattern '^GEMINI_API_KEY=(.*)$').Matches.Groups[1].Value
if (-not $currentKey -and $env:GEMINI_API_KEY) {
    # Written via python so a key containing / or & cannot break the edit.
    & $Python -c @"
import os, sys, pathlib
p = pathlib.Path(sys.argv[1]); key = os.environ['GEMINI_API_KEY']
lines = []
for line in p.read_text().splitlines():
    if line.startswith('GEMINI_API_KEY='): line = f'GEMINI_API_KEY={key}'
    elif line.startswith('AI_PROVIDER='):   line = 'AI_PROVIDER=gemini'
    lines.append(line)
p.write_text('\n'.join(lines) + '\n')
"@ $EnvFile
    if ($LASTEXITCODE -ne 0) { Die 'Could not write the Gemini key into backend\.env.' }
    Ok 'Gemini key written from $env:GEMINI_API_KEY, provider set to gemini'
} elseif ($currentKey) {
    Ok 'Gemini key already set'
} else {
    Warn 'No Gemini key yet. The app runs without one (built-in provider);'
    Warn 'extraction and the chat assistant need one. Either:'
    Warn '  $env:GEMINI_API_KEY="your-key"; .\scripts\setup.ps1 -SkipDeps'
    Warn '  or edit backend\.env, or paste it in the in-app settings dialog.'
}

# ------------------------------------------------------------------- done
Say 'Ready'
@'
  Start it:   .\scripts\dev.ps1        then open http://127.0.0.1:5173/

  Sign in with any of these - the password is the username:

    demosub     Submitter
    demorev     Reviewer
    demodec     Reviewer (decision rights)
    demotfl     Task Force Lead
    demoadmin   Admin
'@ | Write-Host
