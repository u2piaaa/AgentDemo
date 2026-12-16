using System;
using System.Collections.Specialized;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    // Keep the normal backend and the browser out of unsaved credentials. A new
    // isolated process runs the same adapters as production with one fixed sample.
    internal static class ModelProbe
    {
        internal sealed class Failure : Exception
        {
            internal Failure(string safeMessage) : base(safeMessage) { }
        }

        private sealed class Response
        {
            public string code { get; set; }
            public string[] models { get; set; }
        }

        internal static byte[] Draft(ModelService service)
        {
            if (service == null || service.Disabled || service.Role == ServiceRole.Mcp)
                throw new Failure("请先选择要测试的服务。");
            var env = new StringDictionary();
            service.ApplyTo(env);
            env.Remove("DEEPSEEK_API_KEY");
            var fields = env.Keys.Cast<string>().ToDictionary(key => key, key => env[key]);
            return Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(fields));
        }

        internal static string[] ReadReply(string line, bool models)
        {
            Response result;
            try
            {
                result = new JavaScriptSerializer { MaxJsonLength = 196608, RecursionLimit = 8 }
                    .Deserialize<Response>(line);
            }
            catch (Exception) { throw new Failure("测试未完成，请检查本机运行环境。"); }
            string code = result?.code ?? "";
            if (code == "ok")
            {
                if (!models) return Array.Empty<string>();
                if (result.models != null && result.models.Length > 0 && result.models.Length <= 200
                    && result.models.All(m => !string.IsNullOrWhiteSpace(m) && m.Length <= 120
                                              && !m.Any(char.IsControl))) return result.models;
                code = "empty";
            }
            if (code.StartsWith("http-", StringComparison.Ordinal) && code.Length == 8
                && int.TryParse(code.Substring(5), out var status) && status >= 300 && status < 600)
            {
                string detail = status switch {
                    401 or 403 => "请核对密钥、鉴权方式和服务权限。",
                    404 => "请检查地址路径和模型名称。",
                    429 => "请求过于频繁，稍后再试。",
                    < 400 => "请填写最终地址，测试不会跟随跳转。",
                    _ => "请核对接口类型、模型名称和服务状态。",
                };
                throw new Failure($"HTTP {status} · {detail}");
            }
            throw new Failure(code switch {
                "empty" => "未发现可用的模型名称，可以手动填写。",
                "config" => "请检查服务类型、地址、模型与密钥。",
                "network" => "无法连接，请检查地址、网络和服务状态。",
                "timeout" => "等待超时，请确认服务正在运行。",
                _ when models => "此地址未返回兼容的模型列表，可以手动填写。",
                _ => "响应格式不符或不完整。请核对协议、模型、维度和服务权限。",
            });
        }

        internal static async Task<string[]> CheckAsync(Workspace config, ModelService service,
                bool models, CancellationToken token)
        {
            token.ThrowIfCancellationRequested();
            var start = new ProcessStartInfo {
                FileName = config.Python, WorkingDirectory = Path.Combine(config.Root, "backend"),
                Arguments = (config.Bundled ? "-I " : "-E -s ") + "-X utf8 -B -m app.service_probe "
                    + service.Role.ToString().ToLowerInvariant() + " --pipe" + (models ? " --models" : ""),
                UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
            };
            WorkspaceHost.UseSystemEnvironment(start);
            using (var deadline = CancellationTokenSource.CreateLinkedTokenSource(token))
            using (var process = Process.Start(start))
            using (deadline.Token.Register(() => { try { if (!process.HasExited) process.Kill(); } catch { } }))
            {
                deadline.CancelAfter(TimeSpan.FromSeconds(20));
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.BaseStream.CopyToAsync(Stream.Null);
                var data = Draft(service);
                try
                {
                    using (var input = process.StandardInput.BaseStream)
                    {
                        await input.WriteAsync(data, 0, data.Length, deadline.Token).ConfigureAwait(false);
                    }
                    await Task.WhenAll(output, errors).ConfigureAwait(false);
                    deadline.Token.ThrowIfCancellationRequested();
                    return ReadReply(output.Result, models);
                }
                catch (Exception) when (deadline.IsCancellationRequested)
                {
                    throw new OperationCanceledException(deadline.Token);
                }
                finally
                {
                    Array.Clear(data, 0, data.Length);
                    try { if (!process.WaitForExit(300)) process.Kill(); } catch { }
                }
            }
        }
    }
}
