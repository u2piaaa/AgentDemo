using System;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media.Imaging;

namespace AgentDemo.Setup
{
    public partial class SetupWindow : Window
    {
        private readonly Installer installer;
        private bool busy, complete;

        internal SetupWindow(Installer installer)
        {
            this.installer = installer;
            InitializeComponent();
            using (var logo = System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location))
                Mark.Source = System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(
                    logo.Handle, Int32Rect.Empty, BitmapSizeOptions.FromEmptyOptions());
            Version.Text = "Windows  ·  " + ShellIntegration.Version;
            if (installer.Removing)
            {
                Title = "卸载 AgentDemo";
                Heading.Text = "要卸载 AgentDemo 吗？";
                Caption.Text = "将移除应用程序、桌面和开始菜单中的入口。";
                Subhead.Text = "个人工作区会保留";
                Explanation.Text = "账号、对话、资料和设置仍保存在这台电脑上。重新安装即可继续使用。";
                Shortcuts.Visibility = Visibility.Collapsed;
                Confirm.Content = "确认卸载";
                Cancel.IsDefault = true;
                Confirm.IsDefault = false;
            }
            else
            {
                bool update = installer.Exists;
                Title = update ? "更新 AgentDemo" : "安装 AgentDemo";
                Heading.Text = update ? "更新或修复工作区" : "把个人工作区装到这台电脑";
                Caption.Text = "双击即可使用，无需注册。客户端和本机浏览器共享对话、资料和记忆。";
                Subhead.Text = update ? "保留现有资料与设置" : "只为当前 Windows 用户安装";
                Explanation.Text = update ? "请先从系统托盘退出 AgentDemo。升级后可在「账号与启动」关联原账号，继续使用原有资料。"
                    : "内置本地数据库，无需另装开发工具。双击启动，仅限本机访问。";
                Shortcuts.IsChecked = installer.Desktop;
                Confirm.Content = update ? "更新或修复" : "安装 AgentDemo";
            }
            Closing += (_, e) => e.Cancel = busy;
        }

        private void Dismiss(object sender, RoutedEventArgs e) => Close();

        private async void Accept(object sender, RoutedEventArgs e)
        {
            if (busy) return;
            if (complete)
            {
                if (!installer.Removing) installer.Launch();
                Close();
                return;
            }
            busy = true;
            installer.Desktop = Shortcuts.IsChecked == true;
            Shortcuts.Visibility = Buttons.Visibility = Visibility.Collapsed;
            Progress.Visibility = Visibility.Visible;
            Subhead.Text = installer.Removing ? "正在移除程序文件" : "正在校验安装包";
            Explanation.Text = "请稍等，完成后即可关闭窗口。";
            IProgress<int> change = new Progress<int>(value =>
            {
                if (!busy) return;
                Progress.Value = value;
                if (!installer.Removing) Subhead.Text = value < 90 ? "正在安装程序与运行环境" : "正在创建本机入口";
            });
            try
            {
                await Task.Run(() => installer.Run(change.Report));
                complete = true;
                Heading.Text = installer.Removing ? "已卸载 AgentDemo" : "个人工作区已安装";
                Caption.Text = installer.Removing ? "程序已移除，个人资料仍在原来的位置。"
                    : "双击 AgentDemo 打开客户端，或用「AgentDemo 网页版」启动浏览器。";
                Subhead.Text = installer.Removing ? "重新安装" : "窗口与托盘";
                Explanation.Text = installer.Removing ? "以后双击安装包就可以再次使用。"
                    : "关闭窗口后，工作区会留在托盘供网页访问。右键托盘图标可彻底退出。";
                Confirm.Content = installer.Removing ? "完成" : "立即打开";
                Cancel.Content = "稍后打开";
                if (installer.Removing) Cancel.Visibility = Visibility.Collapsed;
                Confirm.IsDefault = true;
            }
            catch (Exception ex)
            {
                Subhead.Text = "操作未完成";
                Explanation.Text = Program.SetupMessage(ex);
                Confirm.Content = "重试";
            }
            finally
            {
                busy = false;
                Progress.Visibility = Visibility.Collapsed;
                Buttons.Visibility = Visibility.Visible;
            }
        }
    }
}
