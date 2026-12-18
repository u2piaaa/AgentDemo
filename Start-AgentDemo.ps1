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
# Retain the original command for saved shortcuts and existing checkouts.
& (Join-Path $PSScriptRoot 'scripts\Start-AgentDemo.ps1') @PSBoundParameters
