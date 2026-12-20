using System;
using System.Collections.Specialized;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace AgentDemo.Checks
{
    internal static class ProbeChecks
    {
        internal static async Task Sandbox(Workspace config, int port)
        {
            string url = "http://127.0.0.1:" + port;
            var primary = ModelService.Create(ServiceRole.Primary, url + "/probe", "First, Second", "main-key",
                                              options: new ServiceOptions { Protocol = "responses", Auth = "api-key" });
            var token = CancellationToken.None;
            var models = await ModelProbe.CheckAsync(config, primary, true, token);
            if (!models.SequenceEqual(new[] { "First", "Second" })) throw new Exception("Wrong catalog");
            foreach (var item in new[] {
                primary,
                ModelService.Create(ServiceRole.Secondary, url + "/probe", "Other", "second-key",
                                    options: new ServiceOptions { Protocol = "messages" }),
                ModelService.Create(ServiceRole.Local, url + "/probe", "Only", ""),
                ModelService.Create(ServiceRole.Embedding, url + "/probe/vectors", "Embed", "embed-key",
                                    options: new ServiceOptions { Full = true, Dimensions = 768, SendDimensions = true }),
                ModelService.Create(ServiceRole.Rerank, url + "/probe/rank", "Rank", "rank-key",
                                    options: new ServiceOptions { Protocol = "cohere" }),
                ModelService.Create(ServiceRole.Search, url + "/probe/search", "", "web-key",
                                    options: new ServiceOptions { Protocol = "brave" }),
                ModelService.Create(ServiceRole.Custom, url + "/probe/custom", "Extra", "extra-key",
                                    options: new ServiceOptions { Id = "extra", Full = true }),
            })
            {
                try { await ModelProbe.CheckAsync(config, item, false, token); }
                catch (Exception ex) { throw new Exception("Probe failed " + item.Role, ex); }
            }
        }

        internal static void Verify(Action<bool, string> expect, string temp)
        {
            const string endpoint = "https://example.org/v1";
            var key = Guid.NewGuid().ToString("N");
            var services = new[] {
                ModelService.Create(ServiceRole.Primary, endpoint, "First\nSecond", key,
                    options: new ServiceOptions { Protocol = "responses", Auth = "api-key", ContextMaxChars = 24000 }),
                ModelService.Create(ServiceRole.Secondary, endpoint, "Third\nFourth", "second-" + key,
                    options: new ServiceOptions { Protocol = "messages", ContextMaxChars = 1000 }),
                ModelService.Create(ServiceRole.Local, "http://localhost:9876/v1", "Loop", "ignored"),
                ModelService.Create(ServiceRole.Embedding, endpoint + "/vectors", "Vector", "vec-" + key,
                    options: new ServiceOptions { Full = true, Dimensions = 768, SendDimensions = true }),
                ModelService.Create(ServiceRole.Rerank, endpoint + "/sort/", "Rank", "sort-" + key,
                    options: new ServiceOptions { Protocol = "cohere" }),
                ModelService.Create(ServiceRole.Search, endpoint + "/web", "", "search-" + key,
                    options: new ServiceOptions { Protocol = "brave", Fetch = false, Limit = 8, Pages = 2,
                        RewriteTimeout = 6, AllowedDomains = "Example.ORG，example.net", BlockedDomains = "news.example.net" }),
                ModelService.Create(ServiceRole.Mcp, "", "fetch\nnotes", ""),
                ModelService.Create(ServiceRole.Custom, endpoint, "Extra", "more-" + key,
                    options: new ServiceOptions { Id = "mine", TokenParameter = "omit", Temperature = "omit",
                        ContextMaxChars = 1_000_000 }),
                ModelService.Create(ServiceRole.Remote, endpoint + "/mcp", "", "mcp-" + key,
                    options: new ServiceOptions { Id = "notes" }),
            };
            ModelProfile.Save(temp, new ModelProfile(services));
            var profile = ModelProfile.Read(temp);
            expect(!Encoding.UTF8.GetString(File.ReadAllBytes(Path.Combine(temp, "models.dat"))).Contains(key),
                "all settings encrypted");
            var env = new StringDictionary();
            profile.ApplyTo(env);
            expect(env["LLM_OPTIONS"].Contains("responses") && env["LLM_OPTIONS"].Contains("api-key"), "chat options");
            expect(env["LLM_OPTIONS"].Contains("\"context_max_chars\":24000") &&
                   env["LLM_OPTIONS"].Contains("\"max_output_tokens\":4096") &&
                   !env["LLM_OPTIONS"].Contains(key), "separate input and output budgets without secrets");
            expect(env["SECONDARY_LLM_OPTIONS"].Contains("\"context_max_chars\":1000") &&
                   env["DESKTOP_CHAT_SERVICES"].Contains("\"context_max_chars\":1000000") &&
                   !env["LOCAL_LLM_OPTIONS"].Contains("context_max_chars"), "independent chat budgets and inheritance");
            expect(env["SECONDARY_LLM_OPTIONS"].Contains("messages") &&
                env["SECONDARY_LLM_EXTRA_MODELS"] == "[\"Fourth\"]", "second service");
            expect(env["EMBEDDING_DIMENSIONS"] == "768" && env["EMBEDDING_ENDPOINT_MODE"] == "full" &&
                bool.Parse(env["EMBEDDING_SEND_DIMENSIONS"]), "vector options");
            expect(env["RAG_RERANK_PROTOCOL"] == "cohere", "rank options");
            expect(env["WEB_SEARCH_PROVIDER"] == "brave" && !bool.Parse(env["WEB_SEARCH_FETCH_RESULTS"])
                && env["WEB_SEARCH_MAX_RESULTS"] == "8", "search options");
            expect(env["WEB_SEARCH_FETCH_MAX_PAGES"] == "2" && env["WEB_SEARCH_REWRITE_TIMEOUT_SECONDS"] == "6" &&
                env["WEB_SEARCH_ALLOW_DOMAINS"] == "example.org,example.net" &&
                env["WEB_SEARCH_BLOCK_DOMAINS"] == "news.example.net", "source controls");
            expect(env["MCP_SERVER_NAMES"] == "[\"fetch\",\"notes\"]", "MCP restrictions");
            expect(env["DESKTOP_CHAT_SERVICES"].Contains("more-" + key) &&
                !env["DESKTOP_CHAT_SERVICES"].Contains("mcp-") && profile.Added.Length == 2, "additional chat");
            expect(env["DESKTOP_MCP_SERVICES"].Contains("mcp-" + key), "remote MCP credentials");
            var json = new JavaScriptSerializer();
            foreach (var service in services.Where(s => s.Role != ServiceRole.Mcp))
            {
                string draft = Encoding.UTF8.GetString(ModelProbe.Draft(service));
                expect(json.DeserializeObject(draft) != null && !draft.Contains("DEEPSEEK_API_KEY"), "draft");
                expect(service.Key.Length > 0 ? draft.Contains(service.Key) : !draft.Contains(key), "one draft key");
                foreach (var other in services.Where(s => s != service && s.Key.Length > key.Length))
                    expect(!draft.Contains(other.Key), "no cross-service testing");
            }
            var off = new StringDictionary();
            ModelService.Off(ServiceRole.Mcp).ApplyTo(off);
            ModelService.Off(ServiceRole.Search).ApplyTo(off);
            expect(!bool.Parse(off["MCP_CLIENT_ENABLED"]) && off["MCP_SERVER_NAMES"] == "[]", "MCP off");
            expect(off["WEB_SEARCH_PROVIDER"] == "disabled" && off["WEB_SEARCH_API_KEY"] == "", "search off");
            void Invalid(Action action)
            {
                try { action(); throw new Exception("Invalid config accepted"); }
                catch (ArgumentException) { expect(true, "invalid config"); }
            }
            Invalid(() => ModelService.Create(ServiceRole.Primary, endpoint, "One", "", services[0]));
            Invalid(() => ModelService.Create(ServiceRole.Primary, endpoint, "One", "", services[0],
                                                options: new ServiceOptions { Protocol = "responses" }));
            Invalid(() => ModelService.Create(ServiceRole.Embedding, endpoint, "One", key,
                                                options: new ServiceOptions { Dimensions = 2000 }));
            Invalid(() => ModelService.Create(ServiceRole.Search, endpoint, "", key,
                                                options: new ServiceOptions { Limit = 0 }));
            Invalid(() => ModelService.Create(ServiceRole.Search, endpoint, "", key,
                                                options: new ServiceOptions { Pages = 6 }));
            Invalid(() => ModelService.Create(ServiceRole.Search, endpoint, "", key,
                                                options: new ServiceOptions { AllowedDomains = "https://example.org" }));
            Invalid(() => ModelService.Create(ServiceRole.Search, endpoint, "", key,
                                                options: new ServiceOptions { BlockedDomains = "localhost" }));
            Invalid(() => ModelService.Create(ServiceRole.Mcp, "", "wrong name", ""));
            Invalid(() => new ModelProfile(services[7], services[7]));
            expect(ModelProbe.ReadReply("{\"code\":\"ok\"}", false).Length == 0, "probe completion");
            expect(ModelProbe.ReadReply("{\"code\":\"ok\",\"models\":[\"First\"]}", true)[0] == "First", "model catalog");
            foreach (var reply in new[] { key, "{}", "{\"code\":\"http-401\"}", "{\"code\":\"timeout\"}",
                                           "{\"code\":\"format\"}", "{\"code\":\"" + key + "\"}" })
            {
                try { ModelProbe.ReadReply(reply, false); throw new Exception("Invalid reply accepted"); }
                catch (ModelProbe.Failure ex) { expect(!ex.Message.Contains(key), "no echoed diagnostic"); }
            }

            // Build every native tab without relying on an interactive session.
            File.WriteAllText(Path.Combine(temp, "desktop.json"), "{\"Portable\":true}");
            var workspace = Workspace.Load(temp);
            var window = new ModelWindow(workspace, false);
            window.ApplyTemplate();
            window.Services.ApplyTemplate();
            expect(window.Services.Items.Count == 7, "built-in services");
            foreach (var s in services)
            {
                var loaded = ModelService.Dynamic(s.Role)
                    ? profile.Added.Single(item => item.Role == s.Role) : profile.Find(s.Role);
                var editor = new ModelEditor(workspace, s.Role, loaded, new System.Windows.Controls.TextBlock());
                var saved = editor.ReadSelection();
                expect(saved.Key == s.Key && saved.Endpoint == s.Endpoint && saved.Models.SequenceEqual(s.Models),
                       "editor round trip");
                expect(saved.Options.Protocol == s.Options.Protocol && saved.Options.Auth == s.Options.Auth,
                       "protocol round trip");
                if (ModelService.Chat(s.Role))
                {
                    expect(editor.ContextMaxChars.Text == s.Options.ContextMaxChars.ToString() &&
                           saved.Options.ContextMaxChars == s.Options.ContextMaxChars, "saved input cap in editor");
                    foreach (var bad in new[] { "0", "999", "1000001", "24000.5", "xx" })
                    {
                        editor.ContextMaxChars.Text = bad;
                        Invalid(() => editor.ReadSelection());
                    }
                    editor.ContextMaxChars.Text = " 16000 ";
                    var adjusted = editor.ReadSelection();
                    expect(adjusted.Options.ContextMaxChars == 16000 && adjusted.Key == s.Key &&
                           adjusted.Options.MaxTokens == s.Options.MaxTokens, "adjust only the context cap");
                    editor.ContextMaxChars.Text = "";
                    expect(!editor.ReadSelection().Options.Chat().ContainsKey("context_max_chars"),
                           "clear to inherit the system cap");
                }
                if (s.Role == ServiceRole.Search)
                    expect(saved.Options.Pages == 2 && saved.Options.RewriteTimeout == 6 &&
                           saved.Options.AllowedDomains == "example.org,example.net" &&
                           saved.Options.BlockedDomains == "news.example.net", "domain editor round trip");
                if (s.Role != ServiceRole.Mcp && s.Role != ServiceRole.Local)
                {
                    editor.ApiKey.Password = key;
                    editor.Address.Text = "https://other.example/v1";
                    expect(editor.ApiKey.Password.Length == 0, "clear draft");
                }
            }
            window.Close();
        }
    }
}
