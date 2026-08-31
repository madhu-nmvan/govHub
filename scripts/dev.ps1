<#
.SYNOPSIS
Run all three local services: engine (8000), task-admin relay (4176), frontend (5173).

.DESCRIPTION
The Windows counterpart of scripts/dev.sh, same three processes on the same
three ports. Ctrl+C stops all of them — the `finally` block is the equivalent
of the shell script's `trap cleanup EXIT INT TERM`, and it matters for the same
reason: without it, killing this window leaves three orphaned servers holding
their ports, and the next run fails with an address-already-in-use error that
looks nothing like its cause.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot

# A Windows virtualenv is .venv\Scripts; a venv made under WSL/Git Bash in the
# same tree is .venv/bin. Checking both means this keeps working on a checkout
# that has been used from either side.
function VenvPython {
    param($ServiceDir)
    foreach ($sub in @('Scripts', 'bin')) {
        foreach ($ext in @('.exe', '')) {
            $p = Join-Path $ServiceDir ".venv/$sub/python$ext"
            if (Test-Path $p) { return $p }
        }
    }
    return $null
}

$UxPython = VenvPython (Join-Path $Root 'backend')
# One virtualenv now: the workspace service's dependencies were a strict
# subset of the engine's, so a second env bought nothing but a second thing
# to keep in sync.
$TaskAdminPython = VenvPython (Join-Path $Root 'backend')

if (-not $UxPython) {
    Write-Host 'Create backend/.venv first - run .\scripts\setup.ps1, or see README.md.' -ForegroundColor Red
    exit 1
}
if (-not $TaskAdminPython) {
    Write-Host 'Create task_admin_backend/.venv first - run .\scripts\setup.ps1, or see README.md.' -ForegroundColor Red
    exit 1
}

if (-not $env:GOVHUB_STORE) { $env:GOVHUB_STORE = 'postgres' }
# The govhub package is not pip-installed (both venvs come from `uv venv` and
# have no pip), so src/ has to be on the path for `-m govhub...` to resolve.
# uvicorn gets the same thing via --app-dir below.
$env:PYTHONPATH = 'src'

$procs = @()
try {
    $procs += Start-Process -FilePath $UxPython `
        -ArgumentList '-m', 'uvicorn', '--app-dir', 'src', 'govhub.engine.main:app', '--host', '127.0.0.1', '--port', '8000' `
        -WorkingDirectory (Join-Path $Root 'backend') -NoNewWindow -PassThru

    $procs += Start-Process -FilePath $TaskAdminPython `
        -ArgumentList '-m', 'govhub.workspace.api.local_server', '--host', '127.0.0.1', '--port', '4176' `
        -WorkingDirectory (Join-Path $Root 'backend') -NoNewWindow -PassThru

    # npm is a .cmd shim on Windows, so it is launched through cmd rather than
    # directly — Start-Process cannot exec a batch file as a bare FilePath.
    $procs += Start-Process -FilePath 'cmd.exe' `
        -ArgumentList '/c', 'npm', 'run', 'dev', '--', '--host', '127.0.0.1' `
        -WorkingDirectory (Join-Path $Root 'frontend') -NoNewWindow -PassThru

    Write-Host ''
    Write-Host '  engine    http://127.0.0.1:8000'
    Write-Host '  relay     http://127.0.0.1:4176'
    Write-Host '  frontend  http://127.0.0.1:5173'
    Write-Host ''
    Write-Host '  Ctrl+C stops all three.' -ForegroundColor DarkGray

    # Equivalent of the shell script's `wait`: block until any one exits, so a
    # backend that dies on a bad config surfaces immediately instead of leaving
    # a half-running stack that looks healthy from the browser.
    $null = Wait-Process -Id ($procs | ForEach-Object { $_.Id }) -Any
}
finally {
    foreach ($p in $procs) {
        if ($p -and -not $p.HasExited) {
            # Kills the whole tree: uvicorn --reload and npm both spawn
            # children that would otherwise keep the ports bound.
            & taskkill /PID $p.Id /T /F *> $null
        }
    }
}
