using System;
using System.Collections.Specialized;
using System.Linq;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    // Persisted numeric values. Do not reorder or reuse IDs.
    internal enum ServiceRole { Primary = 1, Secondary = 2, Local = 3, Embedding = 4, Rerank = 5 }

    internal sealed class ModelService
    {
        public ServiceRole Role { get; set; }
        public bool Disabled { get; set; }
        public string Endpoint { get; set; }
        public string[] Models { get; set; }
        public string Key { get; set; }

        internal static string Label(ServiceRole role) => role switch {
            ServiceRole.Primary => "主对话",
            ServiceRole.Secondary => "第二对话",
            ServiceRole.Local => "本机模型",
            ServiceRole.Embedding => "向量化",
            ServiceRole.Rerank => "重排",
            _ => throw new ArgumentException("无法识别模型用途。"),
        };

        internal static bool Multiple(ServiceRole role) =>
            role == ServiceRole.Primary || role == ServiceRole.Local;

        internal static bool Loopback(string address) => Regex.IsMatch(address,
            @"^https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)*/?$",
            RegexOptions.CultureInvariant);

        internal static string ValidateEndpoint(ServiceRole role, string value)
        {
            var target = (value ?? "").Trim();
            if (role != ServiceRole.Rerank) target = target.TrimEnd('/');
            var local = Loopback(target);
            if (!local && role == ServiceRole.Local)
                throw new ArgumentException("本机模型请使用 127.0.0.1、localhost 或 [::1]。");
            if (target.Length > 1024 || (!local && !Regex.IsMatch(target,
                    @"^https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9._~-]*)*/?$")) ||
                !Uri.TryCreate(target, UriKind.Absolute, out var url) || url.Port < 1 ||
                url.UserInfo != "" || (!local && url.IsLoopback))
                throw new ArgumentException("请填写 HTTPS 地址，不含密钥、参数或片段。本机可用 HTTP。");
            if (role == ServiceRole.Rerank)
            {
                if (url.AbsolutePath == "/")
                    throw new ArgumentException("请填入完整的重排请求地址，包括服务指定的路径。");
                return url.AbsoluteUri;
            }
            if (target.EndsWith("/chat/completions", StringComparison.OrdinalIgnoreCase) ||
                target.EndsWith("/embeddings", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("请填写服务根地址，去掉末尾的 /chat/completions 或 /embeddings。");
            return url.AbsoluteUri.TrimEnd('/');
        }

        internal static ModelService Off(ServiceRole role) => new ModelService { Role = role, Disabled = true };

        internal static ModelService Create(ServiceRole role, string endpoint, string models,
                                            string provided, ModelService previous = null, bool noKey = false)
        {
            if (!Enum.IsDefined(typeof(ServiceRole), role)) throw new ArgumentException("模型用途无效。");
            string address = ValidateEndpoint(role, endpoint);
            var names = (models ?? "").Split(new[] { '\r', '\n', ',', '，' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(x => x.Trim()).Where(x => x.Length > 0).Distinct(StringComparer.Ordinal).ToArray();
            if (names.Length == 0 || names.Length > 24 ||
                names.Any(name => name.Length > 120 || name.Any(char.IsControl)))
                throw new ArgumentException("请填写有效的模型名称，每个名称不超过 120 个字符，最多 24 个。");
            if (!Multiple(role) && names.Length != 1)
                throw new ArgumentException("这项服务只能填写一个模型名称。");
            string key = "";
            if (role != ServiceRole.Local)
            {
                bool local = Loopback(address);
                if (noKey && !local) throw new ArgumentException("只有本机服务可以不使用密钥。");
                if (!noKey)
                {
                    key = (provided ?? "").Trim();
                    if (key.Length == 0 && previous?.Role == role && previous.Endpoint == address)
                        key = previous.Key ?? "";
                }
                if ((key.Length == 0 && !local) || key.Length > 4096 || key.Any(c => c < 33 || c > 126))
                    throw new ArgumentException("请为此地址填写有效的密钥。更换服务或地址后需要重新填写。");
            }
            return new ModelService { Role = role, Endpoint = address, Models = names, Key = key };
        }

        internal void ApplyTo(StringDictionary env)
        {
            var json = new JavaScriptSerializer();
            // An explicit off overrides the corresponding .env entry; omitted roles inherit it.
            string url = Disabled ? "" : Endpoint;
            string name = Disabled ? "" : Models[0];
            string key = Disabled ? "" : Key;
            switch (Role)
            {
                case ServiceRole.Primary:
                    env["LLM_PROVIDER"] = "openai-compatible";
                    env["LLM_BASE_URL"] = url;
                    env["LLM_CHAT_MODEL"] = name;
                    env["LLM_EXTRA_MODELS"] = Disabled ? "[]" : json.Serialize(Models.Skip(1).ToArray());
                    env["LLM_API_KEY"] = key;
                    env["LLM_API_KEY_REQUIRED"] = Disabled || key.Length > 0 ? "true" : "false";
                    env["DEEPSEEK_API_KEY"] = "";
                    break;
                case ServiceRole.Secondary:
                    env["SECONDARY_LLM_BASE_URL"] = url;
                    env["SECONDARY_LLM_CHAT_MODEL"] = name;
                    env["SECONDARY_LLM_API_KEY"] = key;
                    break;
                case ServiceRole.Local:
                    env["LOCAL_LLM_BASE_URL"] = Disabled ? "http://127.0.0.1:8080/v1" : url;
                    env["LOCAL_LLM_MODELS"] = Disabled ? "[]" : json.Serialize(Models);
                    break;
                case ServiceRole.Embedding:
                    env["EMBEDDING_BASE_URL"] = url;
                    env["EMBEDDING_MODEL"] = name;
                    env["EMBEDDING_API_KEY"] = key;
                    break;
                case ServiceRole.Rerank:
                    env["RAG_RERANK_MODE"] = Disabled ? "local" : "api";
                    env["RAG_RERANK_URL"] = url;
                    env["RAG_RERANK_MODEL"] = name;
                    env["RAG_RERANK_API_KEY"] = key;
                    break;
                default: throw new ArgumentException("模型用途无效。");
            }
        }
    }
}
