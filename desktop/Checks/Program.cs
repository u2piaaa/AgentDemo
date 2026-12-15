using System;
using System.IO;
using System.Collections.Specialized;
using System.Text;
using System.Security.Cryptography;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace AgentDemo.Checks
{
    internal static class Program
    {
        static int checks;
        static void Expect(bool ok, string name)
        {
            if (!ok) throw new Exception("Failed: " + name);
            checks++;
        }

        static void VerifyMac()
        {
            // Python hmac.digest(bytes(range(32)), b"AgentDemo/1/5173/" + b"ab"*32, "sha256").hex()
            string mac = "04e3edb9178089da6718f3214954d4624c1b1ee451e07e28cf50759e0e8da067";
            string nonce = string.Concat(Enumerable.Repeat("ab", 32));
            var key = Enumerable.Range(0, 32).Select(i => (byte)i).ToArray();
            Expect(WorkspaceProbe.Matches(key, 5173, nonce, mac), "python protocol");
            Expect(!WorkspaceProbe.Matches(key, 8000, nonce, mac), "different port");
            Expect(!WorkspaceProbe.Matches(key, 5173, nonce + "b", mac), "different challenge");
            Expect(!WorkspaceProbe.Matches(key, 5173, nonce, mac.Substring(1)), "truncated digest");
            Expect(!WorkspaceProbe.Matches(new byte[32], 5173, nonce, mac), "different key");
            Expect(!WorkspaceProbe.Matches(new byte[0], 5173, nonce, mac), "invalid key");
        }

        static void CheckModels(string directory)
        {
            string saved = Path.Combine(directory, "models.dat");
            string secret = "synthetic-" + Guid.NewGuid().ToString("N");
            var local = ModelProfile.Create(true, "http://127.0.0.1:8080/v1", "Alpha, Beta\nAlpha", secret, null);
            var env = new StringDictionary();
            local.ApplyTo(env);
            Expect(local.Key == "" && env["LLM_API_KEY"] == null, "never copy a key into the loopback model");
            Expect(env["LOCAL_LLM_MODELS"] == "[\"Alpha\",\"Beta\"]", "unique local names");
            foreach (var invalid in new[] { "https://other.invalid/v1", "http://localhost@bad.invalid",
                                            "file:///secret", "http://127.0.0.1:65537" })
            {
                try { ModelProfile.ValidateEndpoint(true, invalid); throw new Exception("Invalid loopback address"); }
                catch (ArgumentException) { checks++; }
            }
            foreach (var invalid in new[] { "http://example.org", "https://u:p@example.org/v1",
                     "https://example.org/v1?key", "https://example.org/v1/chat/completions" })
            {
                try { ModelProfile.ValidateEndpoint(false, invalid); throw new Exception("Invalid service address"); }
                catch (ArgumentException) { checks++; }
            }
            var service = ModelProfile.Create(false, "https://example.org/v1/", "One, Two", secret, null);
            ModelProfile.Save(directory, service);
            var data = File.ReadAllBytes(saved);
            Expect(!Encoding.UTF8.GetString(data).Contains(secret), "no plaintext in the model profile");
            var last = ModelProfile.Read(directory);
            Expect(last.Key == secret, "DPAPI roundtrip");
            var other = ModelProfile.Create(false, "https://example.org/v1", "Two", "", last);
            other.ApplyTo(env);
            Expect(env["LLM_CHAT_MODEL"] == "Two" && env["LLM_API_KEY"] == secret, "same service");
            try
            {
                ModelProfile.Create(false, "https://other.invalid/v1", "One", "", last);
                throw new Exception("Key would be sent to a different service");
            }
            catch (ArgumentException) { checks++; }
            data[data.Length - 1] ^= 1;
            File.WriteAllBytes(saved, data);
            try { ModelProfile.Read(directory); throw new Exception("Accepted damaged credentials"); }
            catch (CryptographicException) { checks++; }
            ModelProfile.Save(directory, null);
            Expect(ModelProfile.Read(directory) == null, "original settings restored");
        }

        static async Task Exercise(string dir)
        {
            var serializer = new JavaScriptSerializer();
            string configFile = Path.Combine(dir, "desktop.json");
            Workspace Create(object obj)
            {
                File.WriteAllText(configFile, serializer.Serialize(obj));
                return Workspace.Load(dir);
            }
            var config = Create(new { Portable = true });
            Expect(config.Packaged && config.Home == Path.Combine(Directory.GetParent(dir).FullName, "data", "Personal"), "portable data");
            Expect(config.Address == "http://127.0.0.1:5173/", "default address");
            Expect(config.LocalPage(config.Address + "#settings"), "settings route");
            string link = config.Address + "#chat/" + Guid.NewGuid().ToString("D");
            Expect(config.BrowserAddress(link) == link, "browser can resume a chat");
            Expect(config.BrowserAddress(link + "?token=secret") == config.Address, "omit untrusted fragment");
            Expect(config.BrowserAddress(config.Address + "?token=secret") == config.Address, "omit query");
            Expect(config.BrowserAddress("https://example.org/") == config.Address, "reject foreign handoff");
            Expect(config.LocalPage(config.Address + "#spaces/123"), "space route");
            foreach (var bad in new[] {
                "http://localhost:5173", "https://127.0.0.1:5173", "http://127.0.0.1:8000/",
                "http://x@127.0.0.1:5173/", "http://127.0.0.1.example.net:5173", "https://example.com/"
            }) Expect(!config.LocalPage(bad), "navigation " + bad);
            foreach (var bad in new[] {
                "", "file:///a", "data:text/html,text", "javascript:alert(1)", "mailto:user@example.com",
                @"C:\temp\file", @"\\example.com\test", "https://u:p@example.com", "ms-settings:privacy"
            }) Expect(!Workspace.HttpLink(bad, out _), "external URL " + bad);
            Expect(Workspace.HttpLink("https://example.com/project", out _), "external source");
            string id = config.Id;
            config = Create(new { LinkedWorkspace = dir, Portable = true });
            Expect(!config.Packaged && id != config.Id && config.Home == dir, "linked data separation");
            Expect(config.Id == Create(new { LinkedWorkspace = dir.ToLowerInvariant() + "\\" }).Id, "stable key");
            foreach (var invalid in new object[] {
                new { UiPort = 0 }, new { UiPort = 8000 }, new { ApiPort = 65536 },
                new { LinkedWorkspace = "relative" }, new { LinkedWorkspace = @"\\test\share" }
            })
            {
                try { Create(invalid); throw new Exception("Invalid config accepted"); }
                catch (InvalidDataException) { checks++; }
            }
            using (var owner = new Instance(id))
            using (var second = new Instance(id))
                Expect(owner.First && !second.First, "single instance");
            var foreign = new TcpListener(IPAddress.Loopback, 0);
            foreign.Start();
            try
            {
                int port = ((IPEndPoint)foreign.LocalEndpoint).Port;
                config = Create(new { Portable = true, UiPort = port, ApiPort = port == 8000 ? 8001 : 8000 });
                using (var host = new WorkspaceHost(config))
                {
                    Expect(!await host.Probe.AuthenticatedAsync(), "missing identity");
                    try
                    {
                        await host.StartAsync(new Progress<string>(), CancellationToken.None);
                        throw new Exception("Accepted an unknown server");
                    }
                    catch (LaunchFailure e) { Expect(e.Message == "PORTS", "conflict"); }
                    Expect(!host.OwnsProcess && await host.StopAsync(), "no child to stop");
                    Expect(WorkspaceProbe.Occupied(port) && !foreign.Pending(), "never contacted foreign server");
                }
            }
            finally { foreign.Stop(); }
        }

        private static int RunHost(string path)
        {
            var config = Workspace.Load(path);
            if (!config.Portable) throw new ArgumentException("The check requires an isolated sandbox");
            var progress = new Progress<string>(stage => Console.WriteLine("STAGE " + stage));
            using (var gate = new Instance(config.Id))
            using (var host = new WorkspaceHost(config))
            {
                Expect(gate.First, "unused profile");
                try
                {
                    host.StartAsync(progress, CancellationToken.None).GetAwaiter().GetResult();
                    Expect(host.OwnsProcess, "owns server");
                    using (var second = new WorkspaceHost(config))
                    {
                        second.StartAsync(progress, CancellationToken.None).GetAwaiter().GetResult();
                        Expect(!second.OwnsProcess, "attached to the same server");
                        second.StopAsync().GetAwaiter().GetResult();
                    }
                    Expect(host.Probe.ReadyAsync().GetAwaiter().GetResult(), "server still ready");
                    Console.WriteLine("READY");
                    Console.ReadLine();
                }
                catch (LaunchFailure error)
                {
                    Console.WriteLine("FAIL " + error.Message);
                    return 1;
                }
                finally { Expect(host.StopAsync().GetAwaiter().GetResult(), "orderly stop"); }
            }
            return 0;
        }

        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length == 3 && args[0] == "--sandbox-model")
            {
                var config = Workspace.Load(Path.GetFullPath(args[1]));
                if (!config.Portable || !config.Packaged) throw new ArgumentException("Test install required");
                ModelProfile.Save(config.Profile, args[2] == "reset" ? null :
                    ModelProfile.Create(true, args[2], "OfflineFixture", "", null));
                return 0;
            }
            if (args.Length == 2 && args[0] == "--host")
                return RunHost(Path.GetFullPath(args[1]));
            string temp = Path.Combine(Path.GetTempPath(), "AgentDemo-checks-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(temp);
            try
            {
                VerifyMac();
                CheckModels(temp);
                Exercise(temp).GetAwaiter().GetResult();
                Console.WriteLine($"Passed {checks} native checks.");
                return 0;
            }
            finally
            {
                File.Delete(Path.Combine(temp, "desktop.json"));
                File.Delete(Path.Combine(temp, "models.dat"));
                Directory.Delete(temp);
            }
        }
    }
}
