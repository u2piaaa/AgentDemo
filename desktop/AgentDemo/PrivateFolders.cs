using System.IO;
using System.Security.AccessControl;
using System.Security.Principal;

namespace AgentDemo
{
    internal static class PrivateFolders
    {
        // Keep WebView2 state and cluster credentials inside the local Windows account.
        // Use an explicit user SID: pg_ctl runs initdb and postgres under a restricted token.
        internal static void Create(string path)
        {
            if (Directory.Exists(path)) return;
            using (var user = WindowsIdentity.GetCurrent())
            {
                var security = new DirectorySecurity();
                security.SetAccessRuleProtection(true, false);
                var principals = new[] {
                    user.User,
                    new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null),
                    new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null)
                };
                foreach (var principal in principals)
                    security.AddAccessRule(new FileSystemAccessRule(principal, FileSystemRights.FullControl,
                        InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
                        PropagationFlags.None, AccessControlType.Allow));
                Directory.CreateDirectory(path, security);
            }
        }
    }
}
