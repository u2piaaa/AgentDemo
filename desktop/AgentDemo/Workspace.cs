using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.CompilerServices;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

[assembly: InternalsVisibleTo("AgentDemo.Checks")]

namespace AgentDemo
{
    internal sealed class Workspace
    {
        public string LinkedWorkspace { get; set; }
        public bool Portable { get; set; }
        public int UiPort { get; set; } = 5173;
        public int ApiPort { get; set; } = 8000;
        public bool GitHubCli { get; set; }

        internal bool Packaged => LinkedWorkspace == null;
        internal string Root { get; private set; }
        internal string Home { get; private set; }
        internal string Profile { get; private set; }
        internal string Id { get; private set; }
        internal bool Bundled { get; private set; }
        internal string Python => Bundled
            ? Path.Combine(Root, @"runtime\python\python.exe")
            : Path.Combine(Root, @"backend\.venv\Scripts\python.exe");
        internal string KeyFile =>
            Path.Combine(Home, ".local", "desktop", $"instance-{UiPort}-{ApiPort}.key");
        internal string Address => $"http://127.0.0.1:{UiPort}/";

        internal static Workspace Load(string folder)
        {
            var file = Path.Combine(folder, "desktop.json");
            var json = new JavaScriptSerializer { MaxJsonLength = 8192 };
            var config = json.Deserialize<Workspace>(File.ReadAllText(file));
            if (config == null || !Port(config.UiPort) || !Port(config.ApiPort)
                || config.UiPort == config.ApiPort
                || (!config.Packaged && !IsLocalFolder(config.LinkedWorkspace)))
                throw new InvalidDataException();
            string parent = Directory.GetParent(Path.GetFullPath(folder).TrimEnd('\\')).FullName;
            var storage = config.Portable ? Path.Combine(parent, "data")
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                               "AgentDemo");
            config.Home = config.Packaged ? Path.Combine(storage, "Personal")
                : Path.GetFullPath(config.LinkedWorkspace).TrimEnd('\\');
            config.Bundled = config.Packaged || File.Exists(Path.Combine(folder, "installation.json"));
            config.Root = config.Bundled ? Path.Combine(folder, "workspace") : config.Home;
            using (var sha = SHA256.Create())
                config.Id = Hex(sha.ComputeHash(Encoding.UTF8.GetBytes(
                    config.Home.ToUpperInvariant()))).Substring(0, 24);
            config.Profile = Path.Combine(storage, "Profiles", config.Id);
            return config;
        }

        internal static bool IsLocalFolder(string path) => !string.IsNullOrWhiteSpace(path)
            && path.Length > 3 && char.IsLetter(path[0]) && path[1] == ':' && path[2] == '\\';
        private static bool Port(int number) => number > 0 && number <= 65535;
        internal static string Hex(byte[] bytes) => BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();

        internal bool LocalPage(string address) =>
            HttpLink(address, out var url) && url.Scheme == "http" && url.Host == "127.0.0.1"
            && url.Port == UiPort;

        // Handoff accepts a conversation fragment only. Never forward a query, session or access token.
        internal string BrowserAddress(string requested = null)
        {
            if (!LocalPage(requested)) return Address;
            string fragment = new Uri(requested).Fragment;
            if (fragment.StartsWith("#chat/", StringComparison.Ordinal)
                && Guid.TryParseExact(fragment.Substring(6), "D", out var chat))
                return Address + "#chat/" + chat.ToString("D");
            return Address;
        }

        internal static bool HttpLink(string address, out Uri url) =>
            Uri.TryCreate(address, UriKind.Absolute, out url)
            && (url.Scheme == "https" || url.Scheme == "http") && url.UserInfo.Length == 0
            && !string.IsNullOrEmpty(url.Host);

        internal static bool OpenLink(string address)
        {
            if (!HttpLink(address, out var url)) return false;
            try
            {
                Process.Start(new ProcessStartInfo(url.AbsoluteUri) { UseShellExecute = true });
                return true;
            }
            catch (Exception ex) when (ex is Win32Exception || ex is InvalidOperationException)
            {
                return false;
            }
        }
    }
}
