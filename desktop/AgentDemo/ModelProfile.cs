using System;
using System.Collections.Specialized;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    internal sealed class ModelProfile
    {
        // Keep the original entropy for existing installations. Version the encrypted payload.
        private static readonly byte[] Entropy = Encoding.UTF8.GetBytes("AgentDemo.ModelProfile.1");
        private static string FileName(string folder) => Path.Combine(folder, "models.dat");
        private const int MaxBytes = 512 * 1024;
        private readonly ModelService[] services;

        private sealed class Stored
        {
            public int Version { get; set; }
            public ModelService[] Services { get; set; }
            // Before 1.3 the file contained a single override, with no version field.
            public bool? Local { get; set; }
            public string Endpoint { get; set; }
            public string[] Models { get; set; }
            public string Key { get; set; }
        }

        internal ModelProfile(params ModelService[] entries)
        {
            services = entries.Where(entry => entry != null).ToArray();
            if (services.Any(s => !Enum.IsDefined(typeof(ServiceRole), s.Role)))
                throw new InvalidDataException();
            foreach (var group in services.GroupBy(s => s.Role))
            {
                if (ModelService.Dynamic(group.Key))
                {
                    if (group.Count() > 12 || group.Any(s => s.Disabled || !ServiceOptions.IsName(s.Options.Id))
                        || group.Select(s => s.Options.Id).Distinct(StringComparer.OrdinalIgnoreCase).Count() != group.Count())
                        throw new ArgumentException("新增的同类服务标识不能重复，每类最多添加 12 项。");
                }
                else if (group.Count() != 1) throw new InvalidDataException();
            }
        }

        internal ModelService[] Added => services.Where(s => ModelService.Dynamic(s.Role)).ToArray();

        internal ModelService Find(ServiceRole role) => services.SingleOrDefault(s => s.Role == role);

        internal static ModelProfile Read(string folder)
        {
            var file = FileName(folder);
            if (!File.Exists(file)) return null;
            if (new FileInfo(file).Length > MaxBytes) throw new InvalidDataException();
            var data = ProtectedData.Unprotect(File.ReadAllBytes(file), Entropy, DataProtectionScope.CurrentUser);
            try
            {
                var saved = new JavaScriptSerializer().Deserialize<Stored>(Encoding.UTF8.GetString(data));
                if (saved == null) throw new InvalidDataException();
                if (saved.Version == 0 && saved.Local.HasValue && saved.Services == null)
                {
                    var role = saved.Local.Value ? ServiceRole.Local : ServiceRole.Primary;
                    return new ModelProfile(ModelService.Create(role, saved.Endpoint,
                        string.Join("\n", saved.Models), saved.Key));
                }
                if ((saved.Version != 2 && saved.Version != 3) || saved.Services == null || saved.Services.Any(s => s == null))
                    throw new InvalidDataException();
                return new ModelProfile(saved.Services.Select(s => s.Disabled ? ModelService.Off(s.Role) :
                    ModelService.Create(s.Role, s.Endpoint, string.Join("\n", s.Models), s.Key,
                                        options: s.Options)).ToArray());
            }
            finally { Array.Clear(data, 0, data.Length); }
        }

        internal static void Save(string folder, ModelProfile profile)
        {
            var path = FileName(folder);
            if (profile == null || profile.services.Length == 0)
            {
                if (File.Exists(path)) File.Delete(path);
                return;
            }
            PrivateFolders.Create(folder);
            profile.ApplyTo(new StringDictionary()); // Validate the per-variable Windows size limit before saving.
            var payload = new { Version = 3, Services = profile.services };
            var json = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(payload));
            string pending = path + "." + Guid.NewGuid().ToString("N");
            try
            {
                var cipher = ProtectedData.Protect(json, Entropy, DataProtectionScope.CurrentUser);
                if (cipher.Length > MaxBytes) throw new InvalidDataException();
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
            foreach (var service in services.Where(s => !ModelService.Dynamic(s.Role))) service.ApplyTo(env);
            foreach (var group in Added.GroupBy(s => s.Role))
            {
                bool chat = group.Key == ServiceRole.Custom;
                string name = chat ? "DESKTOP_CHAT_SERVICES" : "DESKTOP_MCP_SERVICES";
                string data = new JavaScriptSerializer().Serialize(group.Select(s =>
                    chat ? s.ChatEntry() : s.RemoteEntry()).ToArray());
                if (data.Length >= 32000) throw new ArgumentException("新增服务配置过长，请减少模型或服务数量。");
                env[name] = data;
            }
        }
    }
}
