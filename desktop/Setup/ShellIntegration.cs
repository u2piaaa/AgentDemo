using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace AgentDemo.Setup
{
    internal sealed class ShellIntegration
    {
        private const string RegistryPath =
            @"Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentDemo.PersonalWorkspace";
        private readonly string directory;
        private readonly string exe;
        internal ShellIntegration(string app)
        {
            directory = app;
            exe = Path.Combine(app, "AgentDemo.exe");
        }

        internal static string Version => Assembly.GetExecutingAssembly().GetName().Version.ToString(3);

        private static IEnumerable<(string Link, bool Web)> Links(bool desktop)
        {
            string path = desktop ? Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "AgentDemo");
            yield return (Path.Combine(path, "AgentDemo.lnk"), false);
            yield return (Path.Combine(path, "AgentDemo 网页版.lnk"), true);
        }

        private void Shortcuts(bool desktop, bool create, bool dryRun = false)
        {
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
            try
            {
                foreach (var item in Links(desktop))
                {
                    var folder = Path.GetDirectoryName(item.Link);
                    if (!File.Exists(item.Link) && !create) continue;
                    if (create && !dryRun) Directory.CreateDirectory(folder);
                    dynamic shortcut = shell.CreateShortcut(item.Link);
                    try
                    {
                        if (File.Exists(item.Link) &&
                            !string.Equals(shortcut.TargetPath, exe, StringComparison.OrdinalIgnoreCase))
                        {
                            if (create) throw new SetupFailure("LINK");
                            continue;
                        }
                        if (dryRun) continue;
                        if (create)
                        {
                            shortcut.TargetPath = exe;
                            shortcut.WorkingDirectory = directory;
                            shortcut.IconLocation = exe + ",0";
                            shortcut.Arguments = item.Web ? "--web" : "";
                            shortcut.Description = item.Web ? "启动本机工作区并在浏览器打开" : "打开个人记忆工作区";
                            shortcut.Save();
                        }
                        else File.Delete(item.Link);
                    }
                    finally { Marshal.FinalReleaseComObject(shortcut); }
                    if (!desktop && !create && Directory.Exists(folder)
                        && Directory.GetFileSystemEntries(folder).Length == 0) Directory.Delete(folder);
                }
            }
            finally { Marshal.FinalReleaseComObject(shell); }
        }

        internal void Check(bool desktop)
        {
            using (var key = Registry.CurrentUser.OpenSubKey(RegistryPath))
                if (key != null && !string.Equals((string)key.GetValue("InstallLocation"), directory,
                        StringComparison.OrdinalIgnoreCase))
                    throw new SetupFailure("LOCATION");
            Shortcuts(false, true, true);
            if (desktop) Shortcuts(true, true, true);
        }

        internal void Install(bool desktop)
        {
            Shortcuts(false, true);
            Shortcuts(true, desktop);
            using (var key = Registry.CurrentUser.CreateSubKey(RegistryPath))
            {
                key.SetValue("DisplayName", "AgentDemo");
                key.SetValue("DisplayVersion", Version);
                key.SetValue("Publisher", "AgentDemo");
                key.SetValue("InstallLocation", directory);
                key.SetValue("DisplayIcon", exe + ",0");
                key.SetValue("UninstallString", "\"" + Path.Combine(directory, "Uninstall.exe") + "\" --uninstall");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        internal void Remove()
        {
            Shortcuts(true, false);
            Shortcuts(false, false);
            using (var key = Registry.CurrentUser.OpenSubKey(RegistryPath))
                if (key == null || !string.Equals((string)key.GetValue("InstallLocation"), directory,
                        StringComparison.OrdinalIgnoreCase))
                    return;
            Registry.CurrentUser.DeleteSubKey(RegistryPath, false);
        }
    }
}
