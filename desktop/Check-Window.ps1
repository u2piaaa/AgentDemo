# Optional interactive smoke test. Run against a trusted, packaged Windows installer.
# Keep the isolated profile under the worktree's cleanup directory for inspection.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Setup,
    [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$Sha256
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Assert-WindowCheck([bool]$Success, [string]$Reason) {
    if (-not $Success) { throw "Window check: $Reason" }
}

function New-WindowSandbox {
    # The helper checks cache ancestors for links and handles linked worktrees.
    $encoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        $cache = & python -B -I -X utf8 (Join-Path $PSScriptRoot 'cache_paths.py')
        Assert-WindowCheck ($LASTEXITCODE -eq 0 -and $cache -is [string]) 'cannot resolve the cleanup directory'
    } finally { [Console]::OutputEncoding = $encoding }
    Assert-WindowCheck ($cache -match '^[a-z]:\\.+\\\.local\\cleanup\\(main|wt-[a-f0-9]{10})$' -and
        [IO.Path]::GetFullPath($cache) -eq $cache) 'invalid cleanup directory'
    for ($parent = [IO.DirectoryInfo]::new($cache); $null -ne $parent; $parent = $parent.Parent) {
        if ($parent.Exists -and ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Window check: cleanup path contains a link'
        }
    }
    [void][IO.Directory]::CreateDirectory($cache)
    $leaf = 'windows-smoke-' + [guid]::NewGuid().ToString('N').Substring(0,12)
    $folder = New-Item -Path (Join-Path $cache $leaf) -ItemType Directory
    Assert-WindowCheck ($folder.Parent.FullName -eq $cache -and
        -not ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) 'invalid new sandbox'
    return $folder.FullName
}

function Set-WindowEnvironment([string]$Name, $Value) {
    $changed[$Name] = [Environment]::GetEnvironmentVariable($Name, 'Process')
    [Environment]::SetEnvironmentVariable($Name, $Value, 'Process')
}

function Wait-WindowState([int]$Seconds, [string]$Description, [scriptblock]$Check) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    do {
        Assert-WindowCheck (-not $primary.HasExited) 'primary process exited early'
        $value = & $Check
        if ($value) { return $value }
        Start-Sleep -Milliseconds 250
    } while ($clock.Elapsed.TotalSeconds -lt $Seconds)
    throw "Window check: timeout waiting for $Description"
}

function Start-WindowInstance([switch]$Quit) {
    # A changed configuration could signal a different workspace's mutex.
    Assert-WindowCheck ((Get-FileHash -LiteralPath $configFile -Algorithm SHA256).Hash -eq $configHash) 'workspace binding changed'
    $launch = @{ FilePath = $executable; WorkingDirectory = $app; WindowStyle = 'Hidden'; PassThru = $true }
    if ($Quit) { $launch.ArgumentList = '--quit' }
    $instance = Start-Process @launch
    # Windows PowerShell 5.1 may lose ExitCode if its first handle is opened after exit.
    [void]$instance.Handle
    return $instance
}

function Get-WindowPorts {
    $sockets = @()
    try {
        while ($sockets.Count -lt 2) {
            $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
            $listener.ExclusiveAddressUse = $true
            $listener.Start()
            if ($listener.LocalEndpoint.Port -in 5173,8000) { $listener.Stop(); continue }
            $sockets += $listener
        }
        foreach ($socket in $sockets) { $socket.LocalEndpoint.Port }
    } finally {
        foreach ($socket in $sockets) { $socket.Stop() }
    }
}

function Test-WindowPortsFree([int[]]$Ports) {
    $ip = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties()
    foreach ($endpoint in $ip.GetActiveTcpListeners()) {
        if ($endpoint.Port -in $Ports -and $endpoint.Address.ToString() -in '127.0.0.1','0.0.0.0','::') {
            return $false
        }
    }
    return $true
}

function Get-WindowProbeResponse([int]$Port, [string]$Path) {
    $url = 'http://127.0.0.1:' + $Port + '/api/' + $Path
    return $client.GetStringAsync($url).GetAwaiter().GetResult()
}

function Test-WindowHealth {
    # Match WorkspaceProbe's two listener challenges before checking local access.
    if (-not [IO.File]::Exists($instanceKey)) { return $false }
    try {
        $key = [IO.File]::ReadAllBytes($instanceKey)
        if ($key.Length -ne 32) { return $false }
        $hmac = [Security.Cryptography.HMACSHA256]::new($key)
        try {
            foreach ($port in $uiPort,$apiPort) {
                $nonce = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
                $data = [Text.Encoding]::ASCII.GetBytes("AgentDemo/1/$port/$nonce")
                $expected = [BitConverter]::ToString($hmac.ComputeHash($data)).Replace('-','').ToLowerInvariant()
                $actual = Get-WindowProbeResponse $port ('health/desktop?challenge=' + $nonce)
                if ($expected -cne $actual) { return $false }
            }
        } finally { $hmac.Dispose() }
        $health = Get-WindowProbeResponse $uiPort 'health/ready' | ConvertFrom-Json
        $auth = Get-WindowProbeResponse $uiPort 'auth/status' | ConvertFrom-Json
        return ($health.status -eq 'ready' -and $health.database -eq 'ok' -and $health.schema -eq 'ok' -and
            $auth.local -eq $true -and $auth.required -eq $false)
    } catch { return $false }
}

function Get-WindowPage {
    if (-not [AgentDemoSmoke.WindowProbe]::Restored($window,$primary.Id)) { return }
    if ($uia) {
        try {
            $element = [Windows.Automation.AutomationElement]::FromHandle($window)
            $condition = [Windows.Automation.PropertyCondition]::new(
                [Windows.Automation.AutomationElement]::NameProperty, '选择模型，本地摘录')
            $button = $element.FindFirst([Windows.Automation.TreeScope]::Descendants,$condition)
            if ($null -ne $button -and -not $button.Current.IsOffscreen -and
                $button.Current.BoundingRectangle.Width -gt 0 -and $button.Current.BoundingRectangle.Height -gt 0) {
                return 'local-model-button'
            }
        } catch { } # UI Automation can be unavailable while the document is being replaced.
        if ($pageClock.Elapsed.TotalSeconds -lt 12) { return }
    }
    if ([AgentDemoSmoke.WindowProbe]::HasBrowser($window,$primary.Id)) { return 'chromium-hwnd-only' }
}

function Stop-WindowSandbox {
    $issues = @()
    if (-not $pgPort -and [IO.File]::Exists($pgFile)) {
        try { $pgPort = [int]([IO.File]::ReadAllLines($pgFile)[3]) } catch { } # Startup may be incomplete.
    }
    try {
        if ($primary.HasExited -and ($null -eq $secondary -or $secondary.HasExited)) {
            $issues += 'unexpected early exit'
        } else {
            $quit = Start-WindowInstance -Quit
            try {
                if (-not $quit.WaitForExit(15000) -or $quit.ExitCode -ne 0) { $issues += 'quit signal' }
            } finally { $quit.Dispose() }
        }
    } catch { $issues += 'sandbox quit command' }
    if (-not $primary.WaitForExit(90000) -or $primary.ExitCode -ne 0) { $issues += 'primary process' }
    if ($null -ne $secondary -and -not $secondary.HasExited) { $issues += 'second process' }
    $clock = [Diagnostics.Stopwatch]::StartNew()
    do {
        $active = @($children | Where-Object { -not $_.HasExited })
        $released = Test-WindowPortsFree @($uiPort,$apiPort,$pgPort)
        $closed = -not [IO.File]::Exists($pgFile) -and -not [IO.File]::Exists($instanceKey)
        if (-not $active.Count -and $released -and $closed) { break }
        Start-Sleep -Milliseconds 250
    } while ($clock.Elapsed.TotalSeconds -lt 20)
    if ($active.Count) {
        $names = $active | ForEach-Object { $childNames[$_.Id] } | Sort-Object -Unique
        $issues += 'still running after 20 seconds (' + ($names -join ', ') + ')'
    }
    if (-not $released) { $issues += 'listeners' }
    if (-not $closed) { $issues += 'runtime state' }
    Assert-WindowCheck (-not $issues.Count) ('incomplete shutdown - ' + ($issues -join ', '))
}

Assert-WindowCheck ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT -and
    [Environment]::Is64BitProcess -and [Environment]::UserInteractive -and
    [Diagnostics.Process]::GetCurrentProcess().SessionId -gt 0) 'interactive 64-bit Windows session required'
Assert-WindowCheck ($Setup -match '^[a-z]:[\\/][^:"]+\.exe$' -and [IO.File]::Exists($Setup)) 'absolute installer path required'
$setupPath = [IO.Path]::GetFullPath($Setup)
Assert-WindowCheck (-not ([IO.File]::GetAttributes($setupPath) -band [IO.FileAttributes]::ReparsePoint)) 'installer is a link'
if (-not $PSBoundParameters.ContainsKey('Sha256')) {
    $sidecar = $setupPath + '.sha256'
    Assert-WindowCheck ([IO.File]::Exists($sidecar)) 'supply -Sha256 or the installer .exe.sha256 file'
    $Sha256 = ([IO.File]::ReadAllText($sidecar).Trim() -split '\s+',2)[0]
}
Assert-WindowCheck ($Sha256 -match '^[0-9a-f]{64}$' -and
    (Get-FileHash -LiteralPath $setupPath -Algorithm SHA256).Hash -eq $Sha256) 'installer hash mismatch'

$root = New-WindowSandbox
$changed = @{}
$children = @()
$childNames = @{}
$primary = $secondary = $client = $installer = $null
$pgPort = 0
try {
    $temp = (New-Item -Path (Join-Path $root 'tmp') -ItemType Directory).FullName
    # Do not inherit development service, database, model or WebView2 overrides.
    $keep = @('ALLUSERSPROFILE','APPDATA','COMPUTERNAME','COMSPEC','HOMEDRIVE','HOMEPATH',
        'LOCALAPPDATA','NUMBER_OF_PROCESSORS','OS','PATH','PATHEXT','PROCESSOR_ARCHITECTURE',
        'PROGRAMDATA','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMW6432','PUBLIC','SYSTEMDRIVE',
        'SYSTEMROOT','USERDOMAIN','USERNAME','USERPROFILE','WINDIR','SESSIONNAME','PSMODULEPATH',
        'COMMONPROGRAMFILES','COMMONPROGRAMFILES(X86)','COMMONPROGRAMW6432','TEMP','TMP','TMPDIR')
    foreach ($name in [Environment]::GetEnvironmentVariables('Process').Keys) {
        if ($name -notin $keep -and -not $name.StartsWith('=')) { Set-WindowEnvironment $name $null }
    }
    foreach ($name in 'TEMP','TMP','TMPDIR') { Set-WindowEnvironment $name $temp }
    Set-WindowEnvironment 'PATH' "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem;$PSHOME"

    Add-Type -AssemblyName System.Net.Http
    if (-not ('AgentDemoSmoke.WindowProbe' -as [type])) {
        Add-Type -TypeDefinition @"
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

namespace AgentDemoSmoke {
    public static class WindowProbe {
        private delegate bool Visitor(IntPtr h, IntPtr data);
        [DllImport("user32.dll")] private static extern bool EnumThreadWindows(uint thread, Visitor visitor, IntPtr data);
        [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent, Visitor visitor, IntPtr data);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint owner);
        [DllImport("user32.dll", CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr h, StringBuilder name, int length);
        [DllImport("user32.dll", CharSet=CharSet.Unicode)] private static extern int GetWindowText(IntPtr h, StringBuilder name, int length);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
        [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr h);
        [DllImport("user32.dll")] private static extern bool IsChild(IntPtr parent, IntPtr child);
        [DllImport("user32.dll")] private static extern bool ShowWindowAsync(IntPtr h, int mode);
        [StructLayout(LayoutKind.Sequential)] private struct Rect { public int L,T,R,B; }
        [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr h, out Rect value);

        private static bool Owned(IntPtr h, int id) {
            uint processId;
            return h != IntPtr.Zero && GetWindowThreadProcessId(h, out processId) != 0 && processId == id;
        }
        private static string Kind(IntPtr h) {
            var name = new StringBuilder(256);
            GetClassName(h, name, name.Capacity);
            return name.ToString();
        }
        private static bool IsMain(IntPtr h, int id) {
            if (!Owned(h,id) || !Kind(h).StartsWith("HwndWrapper[", StringComparison.Ordinal)) return false;
            var title = new StringBuilder(64);
            GetWindowText(h, title, title.Capacity);
            return title.ToString() == "AgentDemo";
        }
        public static IntPtr FindMainWindow(Process process) {
            process.Refresh();
            IntPtr found = IntPtr.Zero;
            foreach (ProcessThread thread in process.Threads) {
                EnumThreadWindows((uint)thread.Id, delegate(IntPtr h, IntPtr unused) {
                    if (!IsMain(h, process.Id)) return true;
                    found = h;
                    return false;
                }, IntPtr.Zero);
                if (found != IntPtr.Zero) break;
            }
            return found;
        }
        private static bool Visible(IntPtr h) {
            Rect bounds;
            return IsWindowVisible(h) && GetClientRect(h, out bounds)
                && bounds.R - bounds.L >= 220 && bounds.B - bounds.T >= 120;
        }
        public static bool Restored(IntPtr h, int id) {
            return IsMain(h,id) && !IsIconic(h) && Visible(h);
        }
        public static bool Minimized(IntPtr h, int id) {
            return IsMain(h,id) && IsIconic(h);
        }
        public static void Show(IntPtr h, int id, bool minimize) {
            if (!IsMain(h,id)) throw new InvalidOperationException("Unexpected desktop window");
            ShowWindowAsync(h, minimize ? 6 : 1);
        }
        public static bool HasBrowser(IntPtr h, int id) {
            if (!Restored(h,id)) return false;
            bool found = false;
            EnumChildWindows(h, delegate(IntPtr child, IntPtr unused) {
                if (!IsChild(h,child) || !Visible(child)) return true;
                string name = Kind(child);
                if (name == "Chrome_WidgetWin_0" || name == "Chrome_WidgetWin_1"
                    || name == "Chrome_RenderWidgetHostHWND" || name == "Chrome_LegacyRenderWidgetHostHWND") {
                    found = true;
                    return false;
                }
                return true;
            }, IntPtr.Zero);
            return found;
        }
    }
}
"@
    }

    $uia = $false
    try {
        Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
        $uia = $true
    } catch { } # Some pwsh installations do not include the WPF automation assemblies.
    $httpHandler = [Net.Http.HttpClientHandler]::new()
    $httpHandler.UseProxy = $false
    $httpHandler.UseCookies = $false
    $httpHandler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($httpHandler)
    $client.Timeout = [TimeSpan]::FromSeconds(3)
    $client.MaxResponseContentBufferSize = 4096
    $uiPort,$apiPort = Get-WindowPorts

    $installArgs = '--quiet --sandbox "{0}" --ports {1} {2}' -f $root,$uiPort,$apiPort
    $diagnostic = Join-Path $temp 'setup-stderr.txt'
    $installer = Start-Process -FilePath $setupPath -ArgumentList $installArgs -WorkingDirectory $root `
        -WindowStyle Hidden -PassThru -RedirectStandardError $diagnostic
    [void]$installer.Handle
    Assert-WindowCheck ($installer.WaitForExit(150000)) 'installer timeout'
    if ($installer.ExitCode -ne 0) {
        $installer.WaitForExit() # Flush the redirected stream after process exit.
        $detail = 'installer exit ' + $installer.ExitCode
        if ([IO.File]::ReadAllText($diagnostic) -match 'AGENTDEMO_SETUP ([A-Za-z]+) [0-9A-F]{8}') {
            $detail += ' (' + $Matches[1] + ')'
        }
        throw "Window check: $detail"
    }
    $app = Join-Path $root 'app'
    $executable = Join-Path $app 'AgentDemo.exe'
    $configFile = Join-Path $app 'desktop.json'
    $configHash = (Get-FileHash -LiteralPath $configFile -Algorithm SHA256).Hash
    $config = [IO.File]::ReadAllText($configFile) | ConvertFrom-Json
    Assert-WindowCheck ($config.Portable -is [bool] -and $config.Portable -and $null -eq $config.LinkedWorkspace -and
        $config.UiPort -eq $uiPort -and $config.ApiPort -eq $apiPort) 'unexpected workspace binding'
    $personal = Join-Path $root 'data\Personal'
    $desktopData = Join-Path $personal '.local\desktop'
    $instanceKey = Join-Path $desktopData "instance-$uiPort-$apiPort.key"
    $pgFile = Join-Path $personal '.local\postgres\data\postmaster.pid'
    Assert-WindowCheck (-not (Test-Path -LiteralPath $personal)) 'nonempty personal profile'
    Assert-WindowCheck (Test-WindowPortsFree @($uiPort,$apiPort)) 'port reservation lost'
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($personal.ToUpperInvariant()))
        $workspaceId = [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant().Substring(0,24)
    } finally { $hash.Dispose() }
    $viewData = Join-Path $root "data\Profiles\$workspaceId\WebView2"
    Assert-WindowCheck (-not (Test-Path -LiteralPath $viewData)) 'nonempty WebView2 profile'

    $primary = Start-WindowInstance
    $window = Wait-WindowState 30 'WPF window' {
        $handle = [AgentDemoSmoke.WindowProbe]::FindMainWindow($primary)
        if ($handle -ne [IntPtr]::Zero) { $handle }
    }
    if (-not [AgentDemoSmoke.WindowProbe]::Restored($window,$primary.Id)) {
        [AgentDemoSmoke.WindowProbe]::Show($window,$primary.Id,$false)
    }
    $null = Wait-WindowState 185 'authenticated services and local access' { Test-WindowHealth }
    $pg = [IO.File]::ReadAllLines($pgFile)
    $pgPort = [int]$pg[3]
    Assert-WindowCheck ($pgPort -gt 0 -and $pgPort -notin 5173,8000,$uiPort,$apiPort) 'unexpected database port'

    # Only the app can create the local binding. Do not open a separate login session.
    $null = Wait-WindowState 45 'automatic local profile' {
        [IO.Directory]::Exists($viewData) -and [IO.Directory]::GetFiles($desktopData,'account-*.dat').Length -eq 1
    }
    # Retain handles before shutdown. A later PID lookup could reference a different process.
    $query = "SELECT ProcessId FROM Win32_Process WHERE ParentProcessId=$($primary.Id) " +
        "AND (Name='python.exe' OR Name='msedgewebview2.exe')"
    $children += [Diagnostics.Process]::GetProcessById([int]$pg[0])
    foreach ($row in Get-CimInstance -Query $query -OperationTimeoutSec 8) {
        try { $children += [Diagnostics.Process]::GetProcessById([int]$row.ProcessId) }
        catch [ArgumentException] { } # A short-lived child already exited.
    }
    Assert-WindowCheck ($children.Count -gt 1) 'no desktop child to observe'
    foreach ($child in $children) {
        [void]$child.Handle
        $childNames[$child.Id] = $child.ProcessName
    }

    $pageClock = [Diagnostics.Stopwatch]::StartNew()
    $first = Wait-WindowState 30 'visible WebView2' { Get-WindowPage }
    [AgentDemoSmoke.WindowProbe]::Show($window,$primary.Id,$true)
    $null = Wait-WindowState 8 'minimization' { [AgentDemoSmoke.WindowProbe]::Minimized($window,$primary.Id) }
    $secondary = Start-WindowInstance
    Assert-WindowCheck ($secondary.WaitForExit(15000) -and $secondary.ExitCode -eq 0) 'second launch did not exit'
    # Only the second launch can restore the original window, without another Show call here.
    $pageClock.Restart()
    $restored = Wait-WindowState 25 'restored WebView2' { Get-WindowPage }
    Assert-WindowCheck ([AgentDemoSmoke.WindowProbe]::FindMainWindow($primary) -eq $window -and
        ([IO.File]::ReadAllLines($pgFile)[0] -eq $pg[0]) -and (Test-WindowHealth)) 'original instance changed'
} finally {
    try {
        if ($null -ne $primary) { Stop-WindowSandbox }
    } finally {
        foreach ($item in @($primary,$secondary,$client,$installer) + $children) {
            if ($null -ne $item) { $item.Dispose() }
        }
        foreach ($name in $changed.Keys) {
            [Environment]::SetEnvironmentVariable($name,$changed[$name],'Process')
        }
    }
}
Write-Output "PASS isolated desktop, automatic local profile, reuse and shutdown (first=$first, restored=$restored)"
