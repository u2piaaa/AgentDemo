[CmdletBinding()]
param(
    [string]$Cache,
    [string]$OutputDirectory,
    [switch]$CheckBrowser,
    [switch]$SkipInstallerSmoke
)
$ErrorActionPreference = 'Stop'
if ($CheckBrowser -and $SkipInstallerSmoke) { throw 'Browser verification requires installer checks' }
$root = Split-Path -Parent $PSScriptRoot
if (-not $Cache) { $Cache = Join-Path $root '.local\windows' }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root '.local\releases' }
$Cache = [IO.Path]::GetFullPath($Cache)
$OutputDirectory = [IO.Path]::GetFullPath($OutputDirectory)
function Invoke-CheckedBuild {
    param([string]$Program, [string[]]$BuildArguments)
    & $Program @BuildArguments
    if ($LASTEXITCODE -ne 0) { throw "Failed to run $Program ($LASTEXITCODE)" }
}

Push-Location $root
try {
    Invoke-CheckedBuild 'python' @('-B', '-c', 'import sys; assert sys.version_info >= (3, 11)')
    $node = [version]((node --version).TrimStart('v'))
    if (-not (($node.Major -eq 22 -and $node -ge [version]'22.22.2') -or
               ($node.Major -eq 24 -and $node -ge [version]'24.15.0') -or
               ($node.Major -ge 26))) {
        throw 'Use Node 24.15+ LTS, Node 22.22.2+ in the 22.x line, or Node 26 and above'
    }
    $npmHome = Split-Path -Parent (Get-Command npm.cmd -ErrorAction Stop).Source
    $npmCli = Join-Path $npmHome 'node_modules/npm/bin/npm-cli.js'
    Invoke-CheckedBuild 'uv' @('--version')
    Push-Location 'frontend'
    try {
        foreach ($command in @('ci', 'test', 'run build')) {
            if (Test-Path -LiteralPath $npmCli) {
                Invoke-CheckedBuild 'node' (@($npmCli) + $command.Split(' '))
            } else { Invoke-CheckedBuild 'npm.cmd' $command.Split(' ') }
        }
    } finally { Pop-Location }
    foreach ($project in 'desktop/Checks', 'desktop/Setup') {
        Invoke-CheckedBuild 'dotnet' @('build', $project, '-c', 'Release', '-p:RestoreLockedMode=true')
    }
    Invoke-CheckedBuild '.\desktop\Checks\bin\Release\net48\win-x64\AgentDemo.Checks.exe' @()
    Invoke-CheckedBuild 'python' @('-B', 'desktop/prepare_runtime.py', '--cache', $Cache)
    $bundledPython = Join-Path $Cache 'prepared/runtime/python/python.exe'
    Invoke-CheckedBuild $bundledPython @('-I', '-B', 'desktop/check_shutdown.py')
    Invoke-CheckedBuild 'python' @('-B', 'desktop/package.py', '--cache', $Cache, '--out', $OutputDirectory)
    if (-not $SkipInstallerSmoke) {
        $setup = Join-Path $OutputDirectory 'AgentDemo-Setup.exe'
        $checks = @('-B', 'desktop/verify_release.py', '--setup', $setup)
        if ($CheckBrowser) {
            $pictures = Join-Path $root '.local\desktop-qa'
            [IO.Directory]::CreateDirectory($pictures) | Out-Null
            $previousPictures = $env:AGENTDEMO_QA_PICTURES
            try {
                $env:AGENTDEMO_QA_PICTURES = $pictures
                Invoke-CheckedBuild 'python' ($checks + '--browser')
            } finally {
                $env:AGENTDEMO_QA_PICTURES = $previousPictures
            }
            Invoke-CheckedBuild 'node' @('frontend/qa/desktop-guide.mjs', $OutputDirectory, $pictures)
        } else {
            Invoke-CheckedBuild 'python' $checks
        }
    }
} finally { Pop-Location }
