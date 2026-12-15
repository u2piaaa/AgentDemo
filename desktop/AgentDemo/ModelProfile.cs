using System;
using System.Collections.Specialized;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    internal sealed class ModelProfile
    {
        public bool Local { get; set; }
        public string Endpoint { get; set; }
        public string[] Models { get; set; }
        public string Key { get; set; }

        private static readonly byte[] Entropy = Encoding.UTF8.GetBytes("AgentDemo.ModelProfile.1");
        private static string FileName(string folder) => Path.Combine(folder, "models.dat");

        internal static string ValidateEndpoint(bool local, string value)
        {
            var target = value.Trim().TrimEnd('/');
            if (local)
            {
                if (!Regex.IsMatch(target,
                    @"^https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)*/?$",
                    RegexOptions.CultureInvariant))
                    throw new ArgumentException("本机服务请使用 127.0.0.1、localhost 或 [::1]。");
            }
            else if (!Regex.IsMatch(target, @"^https://[a-zA-Z0-9.-]+(?::\d{1,5})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9._~-]*)*$"))
                throw new ArgumentException("服务地址需要使用 HTTPS，不能包含密钥、参数或片段。");
            if (!Uri.TryCreate(target, UriKind.Absolute, out var url) || url.Port < 1 ||
                (!local && url.IsLoopback) || url.UserInfo != "" ||
                target.EndsWith("/chat/completions", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("请填写服务根地址，不要包含 /chat/completions。");
            return url.AbsoluteUri.TrimEnd('/');
        }

        internal static ModelProfile Create(bool local, string endpoint, string models,
                                            string provided, ModelProfile previous)
        {
            string address = ValidateEndpoint(local, endpoint);
            var names = models.Split(new[] { '\r', '\n', ',', '，' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(x => x.Trim()).Where(x => x.Length > 0).Distinct(StringComparer.Ordinal).ToArray();
            if (names.Length == 0 || names.Length > 24 ||
                names.Any(name => name.Length > 120 || name.Any(char.IsControl)))
                throw new ArgumentException("请输入 1 至 24 个模型名称，每个名称最多 120 个字符。");
            string key = "";
            if (!local)
            {
                key = provided.Trim();
                if (key.Length == 0 && previous?.Local == false && previous.Endpoint == address) key = previous.Key;
                if (string.IsNullOrEmpty(key) || key.Length > 4096 || key.Any(c => c < 33 || c > 126))
                    throw new ArgumentException("请为此地址输入有效的密钥。更换地址后需要重新填写。");
            }
            return new ModelProfile { Local = local, Endpoint = address, Models = names, Key = key };
        }

        internal static ModelProfile Read(string folder)
        {
            var file = FileName(folder);
            if (!File.Exists(file)) return null;
            if (new FileInfo(file).Length > 65536) throw new InvalidDataException();
            var data = ProtectedData.Unprotect(File.ReadAllBytes(file), Entropy, DataProtectionScope.CurrentUser);
            try
            {
                var profile = new JavaScriptSerializer().Deserialize<ModelProfile>(Encoding.UTF8.GetString(data));
                return Create(profile.Local, profile.Endpoint, string.Join("\n", profile.Models), profile.Key, null);
            }
            finally { Array.Clear(data, 0, data.Length); }
        }

        internal static void Save(string folder, ModelProfile profile)
        {
            var path = FileName(folder);
            if (profile == null) { if (File.Exists(path)) File.Delete(path); return; }
            PrivateFolders.Create(folder);
            var json = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(profile));
            string pending = path + "." + Guid.NewGuid().ToString("N");
            try
            {
                var cipher = ProtectedData.Protect(json, Entropy, DataProtectionScope.CurrentUser);
                File.WriteAllBytes(pending, cipher);
                if (File.Exists(path)) File.Replace(pending, path, null);
                else File.Move(pending, path);
            }
            finally
            {
                Array.Clear(json, 0, json.Length);
                File.Delete(pending);
            }
        }

        internal void ApplyTo(StringDictionary env)
        {
            var json = new JavaScriptSerializer();
            if (Local)
            {
                env["LOCAL_LLM_BASE_URL"] = Endpoint;
                env["LOCAL_LLM_MODELS"] = json.Serialize(Models);
                return;
            }
            env["LLM_PROVIDER"] = "openai-compatible";
            env["LLM_BASE_URL"] = Endpoint;
            env["LLM_CHAT_MODEL"] = Models[0];
            env["LLM_EXTRA_MODELS"] = json.Serialize(Models.Skip(1).ToArray());
            env["LLM_API_KEY"] = Key;
            env["LLM_API_KEY_REQUIRED"] = "true";
        }
    }
}
