using System;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;

namespace AgentDemo.Checks
{
    internal sealed class ProbeChecks : HttpMessageHandler
    {
        private readonly string response;
        private readonly HttpStatusCode code;
        private int calls;
        private string auth, url, payload, accept;

        private ProbeChecks(string response, HttpStatusCode code = HttpStatusCode.OK)
        {
            this.response = response;
            this.code = code;
        }

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            calls++;
            url = request.RequestUri.ToString();
            auth = request.Headers.Authorization?.ToString();
            payload = await request.Content.ReadAsStringAsync();
            accept = request.Headers.Accept.ToString();
            token.ThrowIfCancellationRequested();
            return new HttpResponseMessage(code) { Content = new StringContent(response) };
        }

        internal static async Task Verify(Action<bool, string> expect)
        {
            var chat = ModelService.Create(ServiceRole.Primary, "https://example.org/v1", "First\nSecond", "test");
            var local = ModelService.Create(ServiceRole.Local, "http://localhost:9876/v1", "First", "ignored");
            var vector = ModelService.Create(ServiceRole.Embedding, "http://localhost:9876/v1", "Vector", "");
            var rank = ModelService.Create(ServiceRole.Rerank, "https://example.org/sort/", "Rank", "test");
            var token = CancellationToken.None;
            foreach (var service in new[] { chat, local })
            {
                var probe = new ProbeChecks(": starting\n\ndata: {\"choices\":[{\"delta\":{\"content\":\"ok\"}}]}\n\n");
                await ModelProbe.CheckAsync(service, token, probe);
                expect(probe.calls == 1 && probe.url == service.Endpoint + "/chat/completions", "chat probe path");
                expect(probe.auth == (service == local ? null : "Bearer test"), "chat probe credentials");
                expect(probe.accept == "text/event-stream" && probe.payload.Contains("First") &&
                    !probe.payload.Contains("Second") && probe.payload.Contains("Reply OK."), "static, first model only");
            }
            string Data(int size, int value) => "{\"data\":[{\"index\":0,\"embedding\":[" +
                string.Join(",", Enumerable.Repeat(value, size)) + "]}]}";
            var embedding = new ProbeChecks(Data(1536, 1));
            await ModelProbe.CheckAsync(vector, token, embedding);
            expect(embedding.url == vector.Endpoint + "/embeddings" && embedding.auth == null &&
                embedding.payload.Contains("AgentDemo"), "fixed vector probe");
            var rerank = new ProbeChecks("{\"results\":[{\"index\":1,\"relevance_score\":0.1}," +
                                         "{\"index\":0,\"relevance_score\":1}]}");
            await ModelProbe.CheckAsync(rank, token, rerank);
            expect(rerank.url == rank.Endpoint && rerank.auth == "Bearer test" &&
                rerank.payload.Contains("blue") && rerank.payload.Contains("red"), "fixed rank probe");
            async Task Reject(ModelService service, string payload, HttpStatusCode status = HttpStatusCode.OK)
            {
                var failing = new ProbeChecks(payload, status);
                try { await ModelProbe.CheckAsync(service, token, failing); throw new Exception("False success"); }
                catch (ModelProbe.Failure ex)
                {
                    expect(failing.calls == 1 && !ex.Message.Contains("secret") && !ex.Message.Contains("example.org"),
                        "reject malformed response without exposing content");
                }
            }
            await Reject(vector, Data(512, 1));
            await Reject(vector, Data(1536, 0));
            await Reject(chat, "data: [DONE]\n\n");
            await Reject(chat, "data: secret\n\n");
            await Reject(chat, "secret", HttpStatusCode.Redirect);
            await Reject(chat, "secret", HttpStatusCode.Unauthorized);
            await Reject(chat, new string('x', 140000));
            await Reject(rank, "{\"results\":[]}");
            using (var cancelled = new CancellationTokenSource())
            {
                cancelled.Cancel();
                try { await ModelProbe.CheckAsync(chat, cancelled.Token, new ProbeChecks("")); }
                catch (OperationCanceledException) { expect(true, "cancellation"); return; }
                throw new Exception("Cancelled test continued");
            }
        }
    }
}
