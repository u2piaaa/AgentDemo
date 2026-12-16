using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    // Invoked only by the explicit button in the native editor. No workspace data is available here.
    internal static class ModelProbe
    {
        internal sealed class Failure : Exception
        {
            internal Failure(string safeMessage) : base(safeMessage) { }
        }

        private const int Limit = 128 * 1024;

        internal static async Task CheckAsync(ModelService service, CancellationToken token,
                                              HttpMessageHandler handler = null)
        {
            var json = new JavaScriptSerializer { MaxJsonLength = Limit, RecursionLimit = 16 };
            string url = service.Endpoint, model = service.Models[0];
            object body;
            switch (service.Role)
            {
                case ServiceRole.Embedding:
                    url += "/embeddings";
                    body = new { model, input = new[] { "AgentDemo" } };
                    break;
                case ServiceRole.Rerank:
                    body = new { model, query = "blue", documents = new[] { "blue", "red" },
                                 top_n = 2, return_documents = false };
                    break;
                default:
                    url += "/chat/completions";
                    body = new { model, stream = true, messages = new[] { new { role = "user", content = "Reply OK." } } };
                    break;
            }

            using (var client = new HttpClient(handler ?? new HttpClientHandler {
                UseProxy = !ModelService.Loopback(url), AllowAutoRedirect = false, UseCookies = false,
            }))
            using (var request = new HttpRequestMessage(HttpMethod.Post, url))
            using (var deadline = CancellationTokenSource.CreateLinkedTokenSource(token))
            {
                deadline.CancelAfter(TimeSpan.FromSeconds(20));
                if (service.Key.Length > 0)
                    request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", service.Key);
                bool chat = service.Role != ServiceRole.Embedding && service.Role != ServiceRole.Rerank;
                if (chat) request.Headers.Accept.ParseAdd("text/event-stream");
                request.Content = new StringContent(json.Serialize(body), Encoding.UTF8, "application/json");
                try
                {
                    using (var response = await client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead,
                                                                 deadline.Token).ConfigureAwait(false))
                    using (deadline.Token.Register(response.Dispose))
                    {
                        if (!response.IsSuccessStatusCode)
                        {
                            int status = (int)response.StatusCode;
                            string detail = status switch {
                                401 or 403 => "请核对密钥和模型权限。",
                                404 => "请检查地址路径和模型名称。",
                                429 => "请求过于频繁，稍后再试。",
                                >= 300 and < 400 => "请填写最终地址，测试不会跟随跳转。",
                                _ => "请核对接口类型、模型名称和服务状态。",
                            };
                            throw new Failure($"HTTP {status} · {detail}");
                        }
                        using (var stream = await response.Content.ReadAsStreamAsync().ConfigureAwait(false))
                        {
                            await Validate(stream, service.Role, json, deadline.Token).ConfigureAwait(false);
                        }
                    }
                }
                catch (Exception) when (deadline.IsCancellationRequested)
                {
                    throw new OperationCanceledException(deadline.Token);
                }
            }
        }

        private static async Task Validate(Stream stream, ServiceRole role, JavaScriptSerializer json,
                                           CancellationToken token)
        {
            var buffer = new byte[4096];
            using (var received = new MemoryStream())
            {
                int count, start = 0;
                while ((count = await stream.ReadAsync(buffer, 0, buffer.Length, token).ConfigureAwait(false)) > 0)
                {
                    if (received.Length + count > Limit)
                        throw new Failure("测试响应过大，请核对接口地址和模型。");
                    received.Write(buffer, 0, count);
                    if (role == ServiceRole.Embedding || role == ServiceRole.Rerank) continue;
                    var raw = received.GetBuffer();
                    for (int i = (int)received.Length - count; i < received.Length; i++)
                    {
                        if (raw[i] != '\n') continue;
                        var line = Encoding.UTF8.GetString(raw, start, i - start).Trim();
                        start = i + 1;
                        if (!line.StartsWith("data:", StringComparison.Ordinal)) continue;
                        var text = line.Substring(5).Trim();
                        if (text == "[DONE]") break;
                        var data = Parse(json, text);
                        if (ArrayAt(data, "choices").FirstOrDefault() is Dictionary<string, object> choice &&
                            choice.TryGetValue("delta", out var delta) && delta is Dictionary<string, object> fields &&
                            fields.TryGetValue("content", out var value) && value is string part && part.Length > 0)
                            return;
                    }
                }
                if (role == ServiceRole.Embedding || role == ServiceRole.Rerank)
                {
                    var data = Parse(json, Encoding.UTF8.GetString(received.ToArray()));
                    if (role == ServiceRole.Embedding)
                    {
                        var rows = ArrayAt(data, "data");
                        if (rows.Length == 1 && rows[0] is Dictionary<string, object> row)
                        {
                            var vector = ArrayAt(row, "embedding");
                            if (row.TryGetValue("index", out var index) && index is int j && j == 0 &&
                                vector.Length == 1536 && vector.All(Numeric) && vector.Any(x => Convert.ToDouble(x) != 0))
                                return;
                        }
                        throw new Failure("需要返回一条 1536 维的数值向量，请核对模型和输出维度。");
                    }
                    var results = ArrayAt(data, "results");
                    var indexes = new HashSet<int>();
                    foreach (var item in results)
                        if (item is Dictionary<string, object> result &&
                            result.TryGetValue("index", out var index) && index is int i &&
                            result.TryGetValue("relevance_score", out var score) && Numeric(score))
                            indexes.Add(i);
                    if (results.Length == 2 && indexes.SetEquals(new[] { 0, 1 })) return;
                    throw new Failure("重排服务需要为两条测试资料返回索引和相关性分数。");
                }
                throw new Failure("没有收到流式回答，请确认服务支持 Chat Completions 流式输出。");
            }
        }

        private static bool Numeric(object item) =>
            item is int || item is long || item is decimal ||
            (item is double n && !double.IsNaN(n) && !double.IsInfinity(n));

        private static object[] ArrayAt(Dictionary<string, object> data, string name) =>
            data.TryGetValue(name, out var value) && value is object[] items ? items : Array.Empty<object>();

        private static Dictionary<string, object> Parse(JavaScriptSerializer json, string text)
        {
            try
            {
                if (json.DeserializeObject(text) is Dictionary<string, object> result) return result;
            }
            catch (Exception) { /* Never expose a remote response or JSON error in the dialog. */ }
            throw new Failure("没有收到兼容的模型响应，请检查接口类型和服务地址。");
        }
    }
}
