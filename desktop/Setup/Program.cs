using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows;

namespace AgentDemo.Setup
{
    internal sealed class Options
    {
        internal string Sandbox;
        internal string Linked;
        internal bool GitHub, Silent, Remove;
        internal int UiPort = 5173, ApiPort = 8000;

        internal static Options Parse(string[] args)
        {
            var options = new Options();
            for (int i = 0; i < args.Length; i++)
            {
                switch (args[i])
                {
                    case "--sandbox": options.Sandbox = Path.GetFullPath(args[++i]).TrimEnd('\\'); break;
                    case "--link": options.Linked = Path.GetFullPath(args[++i]).TrimEnd('\\'); break;
                    case "--github-cli": options.GitHub = true; break;
                    case "--quiet": options.Silent = true; break;
                    case "--uninstall": options.Remove = true; break;
                    case "--ports":
                        options.UiPort = int.Parse(args[++i]);
                        options.ApiPort = int.Parse(args[++i]);
                        break;
                    default: throw new SetupFailure("ARGS");
                }
            }
            if ((options.Sandbox != null && !Workspace.IsLocalFolder(options.Sandbox))
                || (options.Linked != null && !Workspace.IsLocalFolder(options.Linked))
                || (options.Remove && options.Sandbox == null && options.Silent)
                || options.UiPort < 1 || options.UiPort > 65535 || options.ApiPort < 1
                || options.ApiPort > 65535 || options.UiPort == options.ApiPort)
                throw new SetupFailure("ARGS");
            return options;
        }
    }

    internal static class Program
    {
        [STAThread]
        internal static int Main(string[] args)
        {
            string path = Assembly.GetExecutingAssembly().Location;
            bool silent = Array.IndexOf(args, "--quiet") >= 0;
            try
            {
                if (!silent && Path.GetFileName(path).Equals("Uninstall.exe", StringComparison.OrdinalIgnoreCase))
                {
                    // Run the confirmation dialog outside the install tree, so Windows can remove the stub.
                    var folder = Path.Combine(Path.GetTempPath(), "AgentDemo-" + Guid.NewGuid().ToString("N"));
                    string expected = Path.Combine(Environment.GetFolderPath(
                        Environment.SpecialFolder.LocalApplicationData), "Programs", "AgentDemo", "app", "Uninstall.exe");
                    if (!string.Equals(path, expected, StringComparison.OrdinalIgnoreCase))
                        throw new SetupFailure("LOCATION");
                    PrivateFolders.Create(folder);
                    var copy = Path.Combine(folder, "AgentDemo-Remove.exe");
                    File.Copy(path, copy);
                    Process.Start(new ProcessStartInfo(copy, "--uninstall") {
                        WorkingDirectory = folder, UseShellExecute = true
                    });
                    return 0;
                }
                var options = Options.Parse(args);
                var installer = new Installer(options, path);
                if (options.Silent)
                {
                    installer.Run(_ => { });
                    return 0;
                }
                return new Application().Run(new SetupWindow(installer));
            }
            catch (Exception e)
            {
                if (silent)
                {
                    // Diagnostics must never contain filesystem paths or profile contents.
                    var code = e is SetupFailure failure ? failure.Message : e.GetType().Name;
                    Console.Error.WriteLine($"AGENTDEMO_SETUP {code} {e.HResult:X8}");
                }
                else MessageBox.Show(SetupMessage(e), "AgentDemo", MessageBoxButton.OK, MessageBoxImage.Warning);
                return e is InvalidDataException ? 2 : e is SetupFailure ? 3 : 1;
            }
        }

        internal static string SetupMessage(Exception error) => error switch {
            InvalidDataException => "安装包校验未通过。请重新获取完整的安装文件。",
            UnauthorizedAccessException => "无法写入程序目录。请先从托盘退出 AgentDemo，稍后重试，并检查个人文件夹权限。",
            IOException => "有文件正在使用，或磁盘空间不足。请从托盘退出 AgentDemo，检查可用空间后重试。",
            SetupFailure problem => problem.Message switch {
                "ACTIVE" => "AgentDemo 正在运行。请先在系统托盘中右键选择「退出 AgentDemo」，再重试。",
                "BUSY" => "已有一个安装或卸载程序在运行。请等待它完成。",
                "EXTRA" => "程序目录内有安装清单之外的文件。请先将它们移到个人文件夹，再重试。",
                "LINK" => "桌面或开始菜单有指向其他程序的同名快捷方式。请先将它改名。",
                "LOCATION" => "安装位置已有其他文件，或安装记录不完整。请检查目录后重试。",
                "MISSING" => "找不到原工作区配置。请检查它所在的磁盘，已有数据会保留。",
                "PROFILE" => "本机已有不同的个人工作区。请保留原来的安装配置。",
                "SPACE" => "安装和首次启动需要至少 768 MiB 的可用空间。请释放空间后重试。",
                _ => "请直接双击完整的 AgentDemo 安装包。",
            },
            _ => "暂时无法完成操作。请检查程序目录和个人文件夹的读写权限，再重试。",
        };
    }
}
