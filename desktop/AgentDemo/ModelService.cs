using System;
using System.Collections.Specialized;
using System.Linq;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    // Persisted numeric values. Do not reorder or reuse IDs.
    internal enum ServiceRole
    {
        Primary = 1, Secondary = 2, Local = 3, Embedding = 4, Rerank = 5,
        Search = 6, Mcp = 7, Custom = 8, Remote = 9
    }

    internal sealed class ModelService
    {
        public ServiceRole Role { get; set; }
        public bool Disabled { get; set; }
        public string Endpoint { get; set; }
        public string[] Models { get; set; }
        public string Key { get; set; }
        public ServiceOptions Options { get; set; } = new ServiceOptions();

        internal static string Label(ServiceRole role) => role switch {
            ServiceRole.Primary => "主对话",
            ServiceRole.Secondary => "第二对话",
            ServiceRole.Local => "本机模型",
            ServiceRole.Embedding => "向量化",
            ServiceRole.Rerank => "重排",
            ServiceRole.Search => "联网搜索",
            ServiceRole.Mcp => "MCP 工具",
            ServiceRole.Custom => "对话服务",
            ServiceRole.Remote => "远程 MCP",
            _ => throw new ArgumentException("无法识别服务用途。"),
        };

        internal static bool Dynamic(ServiceRole role) => role == ServiceRole.Custom || role == ServiceRole.Remote;
        internal static bool Chat(ServiceRole role) => role == ServiceRole.Primary || role == ServiceRole.Secondary
            || role == ServiceRole.Local || role == ServiceRole.Custom;
        internal static bool Multiple(ServiceRole role) => Chat(role) || role == ServiceRole.Mcp;
        internal static bool Loopback(string address) => Regex.IsMatch(address,
            @"^https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)*/?$",
            RegexOptions.CultureInvariant);

        internal static string ValidateEndpoint(ServiceRole role, string value, bool full = false)
        {
            var target = (value ?? "").Trim();
            full |= role == ServiceRole.Rerank || role == ServiceRole.Search || role == ServiceRole.Remote;
            if (!full) target = target.TrimEnd('/');
            var local = Loopback(target);
            if (!local && role == ServiceRole.Local)
                throw new ArgumentException("本机模型请使用 127.0.0.1、localhost 或 [::1]。");
            if (target.Length > 1024 || (!local && !Regex.IsMatch(target,
                    @"^https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9._~-]*)*/?$")) ||
                !Uri.TryCreate(target, UriKind.Absolute, out var url) || url.Port < 1 ||
                url.UserInfo != "" || (!local && url.IsLoopback))
                throw new ArgumentException("请填写 HTTPS 地址，不含密钥、参数或片段。本机可用 HTTP。");
            if (full)
            {
                if (role == ServiceRole.Rerank && url.AbsolutePath == "/")
                    throw new ArgumentException("请填入完整的重排请求地址，包括服务指定的路径。");
                return url.AbsoluteUri;
            }
            if (new[] { "/chat/completions", "/embeddings", "/messages", "/responses" }
                    .Any(path => target.EndsWith(path, StringComparison.OrdinalIgnoreCase)))
                throw new ArgumentException("这是请求路径。请选择「完整地址」，或去掉末尾的接口路径。");
            return url.AbsoluteUri.TrimEnd('/');
        }

        internal static ModelService Off(ServiceRole role) => new ModelService { Role = role, Disabled = true };
        internal static bool OptionalKey(ServiceRole role, ServiceOptions options, string address) =>
            role == ServiceRole.Remote || (role == ServiceRole.Search
                ? options.Protocol == "http-json" || options.Protocol == "searxng" : Loopback(address));

        internal static ModelService Create(ServiceRole role, string endpoint, string models,
                string provided, ModelService previous = null, bool noKey = false, ServiceOptions options = null)
        {
            if (!Enum.IsDefined(typeof(ServiceRole), role)) throw new ArgumentException("服务用途无效。");
            options ??= new ServiceOptions();
            options.Validate(role);
            string address = role == ServiceRole.Mcp ? "" : ValidateEndpoint(role, endpoint, options.Full);
            var names = (models ?? "").Split(new[] { '\r', '\n', ',', '，' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(x => x.Trim()).Where(x => x.Length > 0).Distinct(StringComparer.Ordinal).ToArray();
            if (role == ServiceRole.Search || role == ServiceRole.Remote) names = Array.Empty<string>();
            else if (role == ServiceRole.Mcp)
            {
                if (names.Length == 0 || names.Length > 64 || names.Any(n => !ServiceOptions.IsName(n)))
                    throw new ArgumentException("请填写 1 到 64 个允许连接的 MCP 服务名，每行一个。");
            }
            else if (names.Length == 0 || names.Length > 24 ||
                names.Any(name => name.Length > 120 || name.Any(char.IsControl)))
                throw new ArgumentException("请填写模型名称，每个名称最长 120 个字符，最多 24 个。");
            else if (!Multiple(role) && names.Length != 1)
                throw new ArgumentException("这项服务只能填写一个模型名称。");
            string key = "";
            if (role != ServiceRole.Local && role != ServiceRole.Mcp)
            {
                bool optional = OptionalKey(role, options, address);
                if (noKey && !optional) throw new ArgumentException("此项服务需要密钥。");
                if (!noKey)
                {
                    key = (provided ?? "").Trim();
                    if (key.Length == 0 && previous?.Role == role && previous.Endpoint == address
                        && options.SameDestination(previous.Options))
                        key = previous.Key ?? "";
                }
                if ((key.Length == 0 && !optional) || key.Length > 4096 || key.Any(c => c < 33 || c > 126))
                    throw new ArgumentException("请为此接口填写有效的密钥。更换地址、协议或鉴权方式后需重新填写。");
            }
            return new ModelService { Role = role, Endpoint = address, Models = names, Key = key, Options = options };
        }

        internal void ApplyTo(StringDictionary env)
        {
            var json = new JavaScriptSerializer();
            string url = Disabled ? "" : Endpoint;
            string name = Disabled ? "" : Models.FirstOrDefault() ?? "";
            string key = Disabled ? "" : Key;
            var opt = Options;
            if (Chat(Role))
            {
                string prefix = Role == ServiceRole.Secondary ? "SECONDARY_LLM_" :
                    Role == ServiceRole.Local ? "LOCAL_LLM_" : "LLM_";
                env[prefix + "OPTIONS"] = Disabled ? "{}" : json.Serialize(opt.Chat());
                if (Role == ServiceRole.Local)
                {
                    env["LOCAL_LLM_BASE_URL"] = Disabled ? "http://127.0.0.1:8080/v1" : url;
                    env["LOCAL_LLM_MODELS"] = Disabled ? "[]" : json.Serialize(Models);
                    return;
                }
                env[prefix + "BASE_URL"] = url;
                env[prefix + "CHAT_MODEL"] = name;
                env[prefix + "EXTRA_MODELS"] = Disabled ? "[]" : json.Serialize(Models.Skip(1).ToArray());
                env[prefix + "API_KEY"] = key;
                if (Role != ServiceRole.Secondary)
                {
                    env["LLM_PROVIDER"] = "openai-compatible";
                    env["LLM_API_KEY_REQUIRED"] = Disabled || key.Length > 0 ? "true" : "false";
                    env["DEEPSEEK_API_KEY"] = "";
                }
                return;
            }
            switch (Role)
            {
                case ServiceRole.Embedding:
                    env["EMBEDDING_BASE_URL"] = url;
                    env["EMBEDDING_MODEL"] = name;
                    env["EMBEDDING_API_KEY"] = key;
                    env["EMBEDDING_ENDPOINT_MODE"] = opt.Full ? "full" : "base";
                    env["EMBEDDING_AUTH"] = opt.Auth;
                    env["EMBEDDING_DIMENSIONS"] = opt.Dimensions.ToString();
                    env["EMBEDDING_SEND_DIMENSIONS"] = opt.SendDimensions.ToString();
                    break;
                case ServiceRole.Rerank:
                    env["RAG_RERANK_MODE"] = Disabled ? "local" : "api";
                    env["RAG_RERANK_URL"] = url;
                    env["RAG_RERANK_MODEL"] = name;
                    env["RAG_RERANK_API_KEY"] = key;
                    env["RAG_RERANK_AUTH"] = opt.Auth;
                    env["RAG_RERANK_PROTOCOL"] = Disabled ? "jina" : opt.Protocol;
                    break;
                case ServiceRole.Search:
                    env["WEB_SEARCH_PROVIDER"] = Disabled ? "disabled" : opt.Protocol;
                    env["WEB_SEARCH_BASE_URL"] = url;
                    env["WEB_SEARCH_API_KEY"] = key;
                    env["WEB_SEARCH_AUTH"] = opt.Auth;
                    env["WEB_SEARCH_MAX_RESULTS"] = opt.Limit.ToString();
                    env["WEB_SEARCH_TIMEOUT_SECONDS"] = opt.Timeout.ToString();
                    env["WEB_SEARCH_REQUIRE_CONFIRMATION"] = opt.Confirm.ToString();
                    env["WEB_SEARCH_REWRITE_QUERY"] = opt.Rewrite.ToString();
                    env["WEB_SEARCH_FETCH_RESULTS"] = opt.Fetch.ToString();
                    env["WEB_SEARCH_FETCH_MAX_PAGES"] = opt.Pages.ToString();
                    env["WEB_SEARCH_REWRITE_TIMEOUT_SECONDS"] = opt.RewriteTimeout.ToString();
                    env["WEB_SEARCH_ALLOW_DOMAINS"] = opt.AllowedDomains;
                    env["WEB_SEARCH_BLOCK_DOMAINS"] = opt.BlockedDomains;
                    break;
                case ServiceRole.Mcp:
                    env["MCP_CLIENT_ENABLED"] = (!Disabled).ToString();
                    env["MCP_SERVER_NAMES"] = Disabled ? "[]" : json.Serialize(Models);
                    break;
                case ServiceRole.Remote:
                    env["DESKTOP_MCP_SERVICES"] = json.Serialize(new[] { RemoteEntry() });
                    break;
                default: throw new ArgumentException("服务用途无效。");
            }
        }

        internal object RemoteEntry() => new { name = Options.Id, url = Endpoint, api_key = Key, auth = Options.Auth };
        internal object ChatEntry() => new {
            id = Options.Id, base_url = Endpoint, models = Models, api_key = Key, options = Options.Chat(),
        };
    }
}
