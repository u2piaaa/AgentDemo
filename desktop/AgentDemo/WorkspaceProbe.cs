using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace AgentDemo
{
    internal sealed class WorkspaceProbe : IDisposable
    {
        private readonly Workspace config;
        private readonly HttpClient client = new HttpClient(new HttpClientHandler {
            AllowAutoRedirect = false, UseProxy = false, UseCookies = false
        }) { Timeout = TimeSpan.FromSeconds(3), MaxResponseContentBufferSize = 4096 };

        internal WorkspaceProbe(Workspace workspace) => config = workspace;

        internal static bool Occupied(int port)
        {
            return IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners().Any(
                endpoint => endpoint.Port == port &&
                    (endpoint.Address.Equals(IPAddress.Loopback) || endpoint.Address.Equals(IPAddress.Any)));
        }

        internal static bool Matches(byte[] key, int port, string challenge, string response)
        {
            if (key.Length != 32 || response.Length != 64) return false;
            using (var mac = new HMACSHA256(key))
            {
                var data = Encoding.ASCII.GetBytes($"AgentDemo/1/{port}/{challenge}");
                string expected = Workspace.Hex(mac.ComputeHash(data));
                int diff = 0;
                for (int i = 0; i < expected.Length; i++) diff |= expected[i] ^ response[i];
                return diff == 0;
            }
        }

        private async Task<bool> VerifyAsync(byte[] key, int port)
        {
            var random = new byte[32];
            using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(random);
            string nonce = Workspace.Hex(random);
            var url = $"http://127.0.0.1:{port}/api/health/desktop?challenge={nonce}";
            return Matches(key, port, nonce, await client.GetStringAsync(url));
        }

        internal async Task<bool> AuthenticatedAsync()
        {
            try
            {
                if (!File.Exists(config.KeyFile)) return false;
                var key = File.ReadAllBytes(config.KeyFile);
                if (key.Length != 32) return false;
                var results = await Task.WhenAll(VerifyAsync(key, config.UiPort), VerifyAsync(key, config.ApiPort));
                return results[0] && results[1];
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException
                || ex is HttpRequestException || ex is TaskCanceledException) { return false; }
        }

        internal async Task<bool> ReadyAsync()
        {
            if (!await AuthenticatedAsync()) return false;
            try
            {
                string data = await client.GetStringAsync(config.Address + "api/health/ready");
                var status = new JavaScriptSerializer().Deserialize<Dictionary<string, string>>(data);
                return status != null
                    && status.TryGetValue("status", out var ready) && ready == "ready"
                    && status.TryGetValue("database", out var database) && database == "ok"
                    && status.TryGetValue("schema", out var schema) && schema == "ok";
            }
            catch (Exception ex) when (ex is HttpRequestException || ex is TaskCanceledException
                || ex is ArgumentException || ex is InvalidOperationException) { return false; }
        }

        public void Dispose() => client.Dispose();
    }
}
