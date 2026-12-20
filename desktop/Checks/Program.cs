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
            var local = ModelService.Create(ServiceRole.Local, "http://127.0.0.1:8080/v1",
                                            "Alpha, Beta\nAlpha", secret);
            var env = new StringDictionary();
            local.ApplyTo(env);
            Expect(local.Key == "" && env["LLM_API_KEY"] == null, "never copy a key into the loopback model");
            Expect(env["LOCAL_LLM_MODELS"] == "[\"Alpha\",\"Beta\"]", "unique local names");
            foreach (var invalid in new[] { "https://other.invalid/v1", "http://localhost@bad.invalid",
                                            "file:///secret", "http://127.0.0.1:65537" })
            {
                try { ModelService.ValidateEndpoint(ServiceRole.Local, invalid); throw new Exception("Invalid loopback address"); }
                catch (ArgumentException) { checks++; }
            }
            foreach (var invalid in new[] { "http://example.org", "https://u:p@example.org/v1",
                     "https://example.org/v1?key", "https://example.org/v1/chat/completions",
                     "https://example.org/embeddings/", "http://127.0.0.1.evil.example/v1" })
            {
                try { ModelService.ValidateEndpoint(ServiceRole.Primary, invalid); throw new Exception("Invalid service address"); }
                catch (ArgumentException) { checks++; }
            }

            const string endpoint = "https://example.org/v1";
            // Real pre-1.3 DPAPI format for both kinds of installations.
            foreach (bool wasLocal in new[] { false, true })
            {
                var legacy = new { Local = wasLocal, Endpoint = wasLocal ? local.Endpoint : endpoint,
                    Models = new[] { "Old", "Alternate" }, Key = wasLocal ? "" : secret };
                var bytes = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(legacy));
                var old = ProtectedData.Protect(bytes, Encoding.UTF8.GetBytes("AgentDemo.ModelProfile.1"),
                                                 DataProtectionScope.CurrentUser);
                File.WriteAllBytes(saved, old);
                var migrated = ModelProfile.Read(directory);
                var selected = migrated.Find(wasLocal ? ServiceRole.Local : ServiceRole.Primary);
                Expect(selected.Key == legacy.Key && selected.Models.SequenceEqual(legacy.Models), "legacy models");
                Expect(migrated.Find(ServiceRole.Embedding) == null &&
                    migrated.Find(wasLocal ? ServiceRole.Primary : ServiceRole.Local) == null, "honor old scope");
                Expect(old.SequenceEqual(File.ReadAllBytes(saved)), "reading never rewrites a profile");
                ModelProfile.Save(directory, migrated);
                Expect(ModelProfile.Read(directory).Find(selected.Role).Key == legacy.Key, "migrated DPAPI");
            }

            // Earlier v3 profiles stored an output token limit without an input character limit.
            var previous = new { Version = 3, Services = new[] {
                new { Role = ServiceRole.Primary, Endpoint = endpoint, Models = new[] { "Old" },
                      Key = secret, Options = new { MaxTokens = 6144 } }
            } };
            var cipher = ProtectedData.Protect(
                Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(previous)),
                Encoding.UTF8.GetBytes("AgentDemo.ModelProfile.1"), DataProtectionScope.CurrentUser);
            File.WriteAllBytes(saved, cipher);
            var restored = ModelProfile.Read(directory).Find(ServiceRole.Primary);
            Expect(restored.Key == secret && restored.Options.MaxTokens == 6144 &&
                   !restored.Options.Chat().ContainsKey("context_max_chars") &&
                   cipher.SequenceEqual(File.ReadAllBytes(saved)), "previous v3 inherits input budget without migration");

            var service = ModelService.Create(ServiceRole.Primary, endpoint + "/", "One, Two", secret);
            var second = ModelService.Create(ServiceRole.Secondary, endpoint, "Other", secret + "2");
            var embedding = ModelService.Create(ServiceRole.Embedding, endpoint, "Vector", secret + "3");
            var ranker = ModelService.Create(ServiceRole.Rerank, "http://[::1]:9889/rerank/", "Sort", "");
            ModelProfile.Save(directory, new ModelProfile(service, second, local, embedding, ranker));
            var data = File.ReadAllBytes(saved);
            Expect(!Encoding.UTF8.GetString(data).Contains(secret), "no plaintext in the model profile");
            var last = ModelProfile.Read(directory);
            var primary = last.Find(ServiceRole.Primary);
            Expect(primary.Key == secret, "DPAPI roundtrip");
            env = new StringDictionary();
            last.ApplyTo(env);
            Expect(env["LLM_CHAT_MODEL"] == "One" && env["LLM_EXTRA_MODELS"] == "[\"Two\"]", "main selections");
            Expect(env["SECONDARY_LLM_CHAT_MODEL"] == "Other" && env["SECONDARY_LLM_API_KEY"] == secret + "2",
                "independent secondary key");
            Expect(env["EMBEDDING_MODEL"] == "Vector" && env["EMBEDDING_API_KEY"] == secret + "3", "vector key");
            Expect(env["RAG_RERANK_MODE"] == "api" && env["RAG_RERANK_API_KEY"] == "" &&
                env["RAG_RERANK_URL"] == ranker.Endpoint && ranker.Endpoint.EndsWith("/rerank/"), "local rank URL");
            Expect(env["OPENAI_API_KEY"] == null && env["LOCAL_LLM_MODELS"].Contains("Alpha"), "legacy isolation");
            var other = ModelService.Create(ServiceRole.Primary, endpoint, "Two", "", primary);
            other.ApplyTo(env);
            Expect(env["LLM_CHAT_MODEL"] == "Two" && env["LLM_API_KEY"] == secret, "same service");

            void Refuse(Func<ModelService> attempt)
            {
                try { attempt(); throw new Exception("Invalid credential transfer or model"); }
                catch (ArgumentException) { checks++; }
            }
            Refuse(() => ModelService.Create(ServiceRole.Primary, "https://other.invalid/v1", "One", "", primary));
            Refuse(() => ModelService.Create(ServiceRole.Primary, endpoint + "/different", "One", "", primary));
            Refuse(() => ModelService.Create(ServiceRole.Secondary, endpoint, "One", "", primary));
            Refuse(() => ModelService.Create(ServiceRole.Embedding, endpoint, "One,Two", secret));
            Refuse(() => ModelService.Create(ServiceRole.Rerank, "https://example.org", "Sort", secret));
            Refuse(() => ModelService.Create(ServiceRole.Primary, endpoint, "One", "", primary, true));
            var withKey = ModelService.Create(ServiceRole.Embedding, local.Endpoint, "Vector", secret);
            var withoutKey = ModelService.Create(ServiceRole.Embedding, local.Endpoint, "Vector", "", withKey, true);
            Expect(withoutKey.Key == "", "remove a saved local key");
            var off = new ModelProfile(ModelService.Off(ServiceRole.Secondary), ModelService.Off(ServiceRole.Rerank),
                ModelService.Off(ServiceRole.Embedding), ModelService.Off(ServiceRole.Primary), ModelService.Off(ServiceRole.Local));
            ModelProfile.Save(directory, off);
            ModelProfile.Read(directory).ApplyTo(env);
            Expect(env["LLM_API_KEY"] == "" && env["LLM_CHAT_MODEL"] == "" && env["LLM_EXTRA_MODELS"] == "[]",
                "disable primary");
            Expect(env["SECONDARY_LLM_BASE_URL"] == "" && env["EMBEDDING_BASE_URL"] == "" &&
                env["RAG_RERANK_MODE"] == "local" && env["LOCAL_LLM_MODELS"] == "[]", "disable overrides");
            data[data.Length - 1] ^= 1;
            File.WriteAllBytes(saved, data);
            try { ModelProfile.Read(directory); throw new Exception("Accepted damaged credentials"); }
            catch (CryptographicException) { checks++; }
            ModelProfile.Save(directory, new ModelProfile());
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
            if ((args.Length == 1 || args.Length == 2) && args[0] == "--service-ui")
            {
                SettingsWindowChecks.Run(Expect, args.Length == 2 ? Path.GetFullPath(args[1]) : null);
                Console.WriteLine($"Passed {checks} native settings window checks.");
                return 0;
            }
            if (args.Length == 3 && args[0] == "--sandbox-probes")
            {
                var config = Workspace.Load(Path.GetFullPath(args[1]));
                if (!config.Portable || !config.Packaged) throw new ArgumentException("Test install required");
                ProbeChecks.Sandbox(config, int.Parse(args[2])).GetAwaiter().GetResult();
                return 0;
            }
            if (args.Length == 3 && args[0] == "--sandbox-services")
            {
                var config = Workspace.Load(Path.GetFullPath(args[1]));
                if (!config.Portable || !config.Packaged) throw new ArgumentException("Test install required");
                int port = int.Parse(args[2]);
                string url = "http://127.0.0.1:" + port;
                ModelService Fixture(ServiceRole role, string path) => ModelService.Create(role, url + path,
                    role + "Fixture", "test-" + port + "-" + role);
                ModelProfile.Save(config.Profile, new ModelProfile(
                    Fixture(ServiceRole.Primary, "/main"), Fixture(ServiceRole.Secondary, "/second"),
                    ModelService.Create(ServiceRole.Local, url + "/v1", "OfflineFixture", ""),
                    Fixture(ServiceRole.Embedding, "/vector"), Fixture(ServiceRole.Rerank, "/rerank")));
                return 0;
            }
            if (args.Length == 3 && args[0] == "--sandbox-model")
            {
                var config = Workspace.Load(Path.GetFullPath(args[1]));
                if (!config.Portable || !config.Packaged) throw new ArgumentException("Test install required");
                ModelProfile.Save(config.Profile, args[2] == "reset" ? null :
                    new ModelProfile(ModelService.Create(ServiceRole.Local, args[2], "OfflineFixture", "")));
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
                ProbeChecks.Verify(Expect, temp);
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
