using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Web.Script.Serialization;

namespace AgentDemo.Setup
{
    internal sealed class SetupFailure : Exception
    {
        internal SetupFailure(string code) : base(code) { }
    }

    internal sealed class Installed
    {
        public string Product { get; set; }
        public string Version { get; set; }
        public bool Desktop { get; set; }
        public List<string> Files { get; set; }
    }

    internal sealed class Installer
    {
        private const string Product = "AgentDemo.Windows.v1";
        private readonly string root, app, profile, exe;
        private readonly ShellIntegration integration;
        private readonly Options options;
        private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 8 * 1024 * 1024 };
        internal bool Exists => Directory.Exists(app);
        internal string App => app;
        internal string Executable => Path.Combine(app, "AgentDemo.exe");
        internal string Remembered => Path.Combine(profile, "desktop.json");
        internal bool Removing => options.Remove;
        internal bool Desktop { get; set; } = true;

        internal Installer(Options settings, string source)
        {
            options = settings;
            exe = source;
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            root = settings.Sandbox ?? Path.Combine(local, "Programs", "AgentDemo");
            app = Path.Combine(root, "app");
            profile = settings.Sandbox == null ? Path.Combine(local, "AgentDemo") : Path.Combine(root, "data");
            integration = options.Sandbox == null ? new ShellIntegration(app) : null;
            if (Exists) Desktop = ReadInstalled().Desktop;
        }

        private Installed ReadInstalled()
        {
            var path = Path.Combine(app, "installation.json");
            if (!File.Exists(path)) throw new SetupFailure("LOCATION");
            var state = json.Deserialize<Installed>(File.ReadAllText(path));
            if (state?.Product != Product || state.Files == null ||
                !state.Files.Contains("AgentDemo.exe") || !state.Files.Contains("installation.json"))
                throw new SetupFailure("LOCATION");
            return state;
        }

        private HashSet<string> CurrentFiles()
        {
            var files = new HashSet<string>(ReadInstalled().Files, StringComparer.OrdinalIgnoreCase);
            foreach (var item in Payload.RegularFiles(app))
                if (!files.Contains(item.Substring(app.Length + 1).Replace('\\', '/')))
                    throw new SetupFailure("EXTRA");
            return files;
        }

        private Workspace Configuration()
        {
            var config = Exists && File.Exists(Path.Combine(app, "desktop.json"))
                ? Workspace.Load(app)
                : File.Exists(Remembered) ? Workspace.Load(profile) : new Workspace {
                    Portable = options.Sandbox != null, LinkedWorkspace = options.Linked,
                    GitHubCli = options.GitHub, UiPort = options.UiPort, ApiPort = options.ApiPort
                };
            if (config.Portable != (options.Sandbox != null) ||
                (options.Linked != null && !string.Equals(options.Linked, config.LinkedWorkspace,
                    StringComparison.OrdinalIgnoreCase)))
                throw new SetupFailure("PROFILE");
            if (!Removing && !config.Packaged &&
                !File.Exists(Path.Combine(config.LinkedWorkspace, @"backend\.env")))
                throw new SetupFailure("MISSING");
            if (Exists && Mutex.TryOpenExisting(@"Local\AgentDemo." + config.Id, out var active))
            {
                active.Dispose();
                throw new SetupFailure("ACTIVE");
            }
            return config;
        }

        internal void Run(Action<int> report)
        {
            using (var mutex = new Mutex(true, @"Local\AgentDemo.Setup", out bool first))
            {
                if (!first) throw new SetupFailure("BUSY");
                try
                {
                    if (Removing && !Exists) throw new SetupFailure("LOCATION");
                    var config = Configuration();
                    var previous = Exists ? ReadInstalled() : null;
                    var files = Exists ? CurrentFiles() : null;
                    if (Removing) { Uninstall(files, report); return; }
                    integration?.Check(Desktop);
                    Install(config, previous, files, report);
                }
                finally { mutex.ReleaseMutex(); }
            }
        }

        // Windows can briefly keep a just-closed executable open. Retry only the rename
        // before it takes effect. Never replay installation, registration or a partial removal.
        private static void MoveProgram(string source, string destination)
        {
            for (int retry = 0; ; retry++)
            {
                try
                {
                    Directory.Move(source, destination);
                    return;
                }
                catch (Exception error) when (
                    retry < 7 && (error is IOException || error is UnauthorizedAccessException)
                    && (error.HResult & 0xffff) is 5 or 32 or 33
                    && Directory.Exists(source) && !Directory.Exists(destination))
                {
                    Thread.Sleep(100 * (retry + 1));
                }
            }
        }

        private void Install(Workspace config, Installed previous, HashSet<string> oldFiles, Action<int> report)
        {
            PrivateFolders.Create(root);
            var stage = Path.Combine(root, ".new-" + Guid.NewGuid().ToString("N"));
            var backup = Path.Combine(root, ".old-" + Guid.NewGuid().ToString("N"));
            var drive = new DriveInfo(Path.GetPathRoot(root));
            if (drive.AvailableFreeSpace < 520L * 1024 * 1024) throw new SetupFailure("SPACE");
            Directory.CreateDirectory(stage);
            try
            {
                var names = Payload.Extract(exe, stage, report);
                string text = json.Serialize(config);
                File.WriteAllText(Path.Combine(stage, "desktop.json"), text);
                File.WriteAllText(Path.Combine(stage, "installation.json"), json.Serialize(
                    new Installed { Product = Product, Version = ShellIntegration.Version,
                        Desktop = Desktop, Files = names }));
                Workspace.Load(stage);
                report(92);
                if (previous != null) MoveProgram(app, backup);
                bool swapped = false;
                try
                {
                    MoveProgram(stage, app);
                    swapped = true;
                    integration?.Install(Desktop);
                    PrivateFolders.Create(profile);
                    string pending = Path.Combine(profile, ".pending-" + Guid.NewGuid().ToString("N"));
                    File.WriteAllText(pending, text);
                    if (File.Exists(Remembered)) File.Replace(pending, Remembered, null);
                    else File.Move(pending, Remembered);
                }
                catch
                {
                    if (swapped) MoveProgram(app, stage);
                    if (previous != null)
                    {
                        MoveProgram(backup, app);
                        integration?.Install(previous.Desktop);
                    }
                    else integration?.Remove();
                    throw;
                }
                report(96);
                if (previous != null) Payload.RemoveTree(backup, oldFiles);
                report(100);
            }
            finally
            {
                if (Directory.Exists(stage)) Payload.RemoveTree(stage, null);
            }
        }

        private void Uninstall(HashSet<string> files, Action<int> report)
        {
            var old = Path.Combine(root, ".remove-" + Guid.NewGuid().ToString("N"));
            report(15);
            MoveProgram(app, old);
            try { integration?.Remove(); }
            catch
            {
                MoveProgram(old, app);
                throw;
            }
            report(55);
            Payload.RemoveTree(old, files);
            if (Directory.GetFileSystemEntries(root).Length == 0) Directory.Delete(root);
            report(100);
        }

        internal void Launch()
        {
            Process.Start(new ProcessStartInfo(Executable) { WorkingDirectory = app, UseShellExecute = true });
        }
    }
}
