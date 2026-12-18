# Start one already built local workspace. No downloads or schema changes.
[CmdletBinding()]
param(
    [switch]$Check,
    [switch]$StartDatabase,
    [switch]$UseGitHubCli,
    [ValidateRange(1, 65535)][int]$UiPort = 5173,
    [ValidateRange(1, 65535)][int]$ApiPort = 8000
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $RepoRoot 'backend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Backend is not installed. Run uv sync --locked --extra dev --python 3.14.11 from backend.'
}
if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot 'frontend\dist\index.html') -PathType Leaf)) {
    throw 'Frontend is not built. Run npm ci and npm run build from frontend.'
}
if ($StartDatabase) {
    $cluster = Join-Path $RepoRoot '.local\postgres'
    $pgctl = Join-Path $cluster 'pgsql\bin\pg_ctl.exe'
    $data = Join-Path $cluster 'data'
    if (-not (Test-Path -LiteralPath $pgctl -PathType Leaf) -or
        -not (Test-Path -LiteralPath (Join-Path $data 'PG_VERSION') -PathType Leaf)) {
        throw 'This checkout has no local cluster. Start your configured database separately.'
    }
    & $pgctl status -s -D $data
    if ($LASTEXITCODE -eq 3) {
        & $pgctl start -w -D $data -l (Join-Path $cluster 'postgres.log')
    }
    if ($LASTEXITCODE -ne 0) { throw 'Check the local PostgreSQL log before restarting.' }
}

$previousEncoding = $env:PYTHONUTF8
$previousToken = $env:GITHUB_PERSONAL_ACCESS_TOKEN
Push-Location -LiteralPath $backend
try {
    $env:PYTHONUTF8 = '1'
    $arguments = @('-m', 'app.local_server', '--ui-port', $UiPort, '--api-port', $ApiPort)
    if ($Check) {
        $arguments += '--check'
    } elseif ($UseGitHubCli -and -not $previousToken) {
        $env:GITHUB_PERSONAL_ACCESS_TOKEN = & gh auth token --hostname github.com
        if ($LASTEXITCODE -ne 0 -or -not $env:GITHUB_PERSONAL_ACCESS_TOKEN) {
            throw 'GitHub CLI credentials unavailable. Omit -UseGitHubCli or check your CLI login.'
        }
    }
    & $python @arguments
    if ($LASTEXITCODE -ne 0) { throw 'Workspace startup failed. See the message above.' }
} finally {
    $env:GITHUB_PERSONAL_ACCESS_TOKEN = $previousToken
    $env:PYTHONUTF8 = $previousEncoding
    Pop-Location
}
