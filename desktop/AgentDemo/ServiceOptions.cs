using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

namespace AgentDemo
{
    internal sealed class ServiceOptions
    {
        public string Id { get; set; } = "";
        public string Protocol { get; set; } = "";
        public string Auth { get; set; } = "auto";
        public bool Full { get; set; }
        public int MaxTokens { get; set; } = 4096;
        public string TokenParameter { get; set; } = "max_tokens";
        public string Temperature { get; set; } = "default";
        public string Version { get; set; } = "2026-10-21";
        public int Dimensions { get; set; } = 1536;
        public bool SendDimensions { get; set; }
        public int Limit { get; set; } = 5;
        public int Timeout { get; set; } = 10;
        public bool Rewrite { get; set; } = true;
        public bool Fetch { get; set; } = true;
        public bool Confirm { get; set; } = true;

        internal static string[] Protocols(ServiceRole role) => role switch {
            ServiceRole.Search => new[] { "http-json", "tavily", "brave", "searxng", "bing" },
            ServiceRole.Rerank => new[] { "jina", "cohere" },
            ServiceRole.Remote => new[] { "streamable-http" },
            ServiceRole.Mcp => new[] { "allowlist" },
            ServiceRole.Embedding => new[] { "embeddings" },
            _ => new[] { "chat-completions", "responses", "messages" },
        };

        internal static readonly string[] AuthModes = { "auto", "bearer", "x-api-key", "api-key" };
        internal static readonly string[] TokenParameters = { "max_tokens", "max_completion_tokens", "omit" };
        internal static bool IsName(string text) =>
            !string.IsNullOrEmpty(text) && Regex.IsMatch(text, @"\A[A-Za-z0-9_-]{1,40}\z");

        internal void Validate(ServiceRole role)
        {
            var protocols = Protocols(role);
            if (string.IsNullOrEmpty(Protocol)) Protocol = protocols[0];
            if (!protocols.Contains(Protocol) || !AuthModes.Contains(Auth) || !TokenParameters.Contains(TokenParameter)
                || (Version != "2026-10-21" && Version != "2023-06-01"))
                throw new ArgumentException("请检查接口类型与鉴权方式。");
            if (ModelService.Dynamic(role) && !IsName(Id))
                throw new ArgumentException("服务标识用英文字母、数字、横线或下划线，最长 40 个字符。");
            if (MaxTokens < 1 || MaxTokens > 131072)
                throw new ArgumentException("输出上限请填入 1 到 131072 的整数。");
            if (Temperature != "default" && Temperature != "omit" &&
                (!double.TryParse(Temperature, NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture,
                    out var temp) || double.IsNaN(temp) || temp < 0 || temp > 2))
                throw new ArgumentException("温度请填入 0 到 2 的数值，小数使用英文句点。");
            if (Dimensions < 1 || Dimensions > 1536)
                throw new ArgumentException("向量维度请填入 1 到 1536 的整数。");
            if (Limit < 1 || Limit > 20 || Timeout < 1 || Timeout > 20)
                throw new ArgumentException("结果条数和搜索超时请分别填入 1 到 20 的整数。");
            if (role == ServiceRole.Rerank || role == ServiceRole.Search || role == ServiceRole.Remote)
                Full = true;
        }

        internal bool SameDestination(ServiceOptions other) =>
            other != null && other.Id == Id && other.Full == Full && other.Auth == Auth &&
            other.Protocol == Protocol && (Protocol != "messages" || other.Version == Version);

        internal Dictionary<string, object> Chat()
        {
            var result = new Dictionary<string, object> {
                ["protocol"] = Protocol, ["auth"] = Auth, ["endpoint_mode"] = Full ? "full" : "base",
                ["max_output_tokens"] = MaxTokens, ["token_parameter"] = TokenParameter,
                ["anthropic_version"] = Version,
            };
            if (Temperature == "omit") result["temperature"] = null;
            else if (Temperature != "default")
                result["temperature"] = double.Parse(Temperature, CultureInfo.InvariantCulture);
            return result;
        }
    }
}
