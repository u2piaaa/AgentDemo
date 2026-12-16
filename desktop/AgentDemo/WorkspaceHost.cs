using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace AgentDemo
{
    internal sealed class LaunchFailure : Exception
    {
        internal LaunchFailure(string code) : base(code) { }
    }

    // The UI thread serializes start/stop. Only the private stdin pipe can stop a child.
    internal sealed class WorkspaceHost : IDisposable
    {
        private readonly Workspace config;
        private Process child;
        private volatile string failure;

        internal WorkspaceProbe Probe { get; }
        internal bool OwnsProcess => child != null && !child.HasExited;

        internal WorkspaceHost(Workspace config)
        {
            this.config = config;
            Probe = new WorkspaceProbe(config);
        }

        internal static void UseSystemEnvironment(ProcessStartInfo info)
        {
            // A fresh install must not inherit a developer's DB settings or API credentials.
            var allowed = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
                "ALLUSERSPROFILE", "APPDATA", "COMPUTERNAME", "COMSPEC", "HOMEDRIVE",
                "HOMEPATH", "LOCALAPPDATA", "NUMBER_OF_PROCESSORS", "OS", "PATH", "PATHEXT",
                "PROCESSOR_ARCHITECTURE", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
                "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP", "USERDOMAIN", "USERNAME",
                "USERPROFILE", "WINDIR"
            };
            foreach (DictionaryEntry item in Environment.GetEnvironmentVariables())
                if (!allowed.Contains((string)item.Key)) info.EnvironmentVariables.Remove((string)item.Key);
        }

        private ProcessStartInfo StartInfo()
        {
            string backend = Path.Combine(config.Home, "backend");
            if (!File.Exists(config.Python)
                || !File.Exists(Path.Combine(config.Root, @"backend\app\desktop_runtime.py")))
                throw new LaunchFailure("MISSING");
            if (config.Packaged)
            {
                PrivateFolders.Create(config.Home);
                Directory.CreateDirectory(backend);
            }
            var info = new ProcessStartInfo {
                FileName = config.Python, WorkingDirectory = backend,
                Arguments = (config.Bundled ? "-I" : "-E -s") +
                    " -X utf8 -B -u -m app.desktop_runtime" +
                    $" --ui-port {config.UiPort} --api-port {config.ApiPort}" +
                    (config.Packaged ? " --packaged" : config.Bundled ? " --linked" : "") +
                    (!config.Packaged && config.GitHubCli ? " --github-cli" : ""),
                UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            if (config.Bundled) UseSystemEnvironment(info);
            try { ModelProfile.Read(config.Profile)?.ApplyTo(info.EnvironmentVariables); }
            catch (Exception) { throw new LaunchFailure("MODELS"); }
            return info;
        }

        internal async Task StartAsync(IProgress<string> progress, CancellationToken token)
        {
            progress.Report("CHECKING");
            if (await Probe.AuthenticatedAsync())
            {
                if (!await Probe.ReadyAsync()) throw new LaunchFailure("DATABASE");
                return;
            }
            if (OwnsProcess) throw new LaunchFailure("BUSY");
            if (WorkspaceProbe.Occupied(config.UiPort) || WorkspaceProbe.Occupied(config.ApiPort))
                throw new LaunchFailure("PORTS");
            token.ThrowIfCancellationRequested();
            child?.Dispose();
            child = null;
            failure = null;
            var process = new Process { StartInfo = StartInfo() };
            process.OutputDataReceived += (_, e) => {
                const string prefix = "AGENTDEMO:";
                if (e.Data == null || !e.Data.StartsWith(prefix, StringComparison.Ordinal)) return;
                string stage = e.Data.Substring(prefix.Length);
                if (stage.StartsWith("FAIL:", StringComparison.Ordinal)) failure = stage.Substring(5);
                else progress.Report(stage);
            };
            process.ErrorDataReceived += (_, __) => { }; // Drain without logging connection strings.
            if (!process.Start()) throw new LaunchFailure("MISSING");
            child = process;
            child.BeginOutputReadLine();
            child.BeginErrorReadLine();
            var timer = Stopwatch.StartNew();
            while (timer.Elapsed < TimeSpan.FromSeconds(config.Packaged ? 180 : 90))
            {
                await Task.Delay(300, token);
                if (process.HasExited)
                {
                    process.WaitForExit(); // Flush asynchronous output before reading the error code.
                    throw new LaunchFailure(failure ?? "CONFIG");
                }
                if (await Probe.ReadyAsync()) return;
            }
            throw new LaunchFailure("TIMEOUT");
        }

        internal async Task<bool> StopAsync()
        {
            var process = child;
            if (process == null) return true;
            if (!process.HasExited)
            {
                // Closing the writer also works if shutdown was requested before Python was ready.
                try { process.StandardInput.Close(); }
                catch (IOException) { }
                if (!await Task.Run(() => process.WaitForExit(60000))) return false;
            }
            process.Dispose();
            child = null;
            return true;
        }

        public void Dispose()
        {
            if (OwnsProcess)
            {
                try { child.StandardInput.Close(); }
                catch (IOException) { }
            }
            child?.Dispose();
            Probe.Dispose();
        }
    }
}
