using System;
using System.ComponentModel;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;

namespace AgentDemo
{
    public partial class MainWindow : Window
    {
        private readonly Workspace config;
        private readonly WorkspaceHost host;
        private readonly Tray tray;
        private readonly WindowPlacement placement;
        private readonly CancellationTokenSource lifetime = new CancellationTokenSource();
        private readonly DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(12) };
        private bool busy, exiting, disposed, ready, checking, hasPage, openWeb, webOnly, showSettings;
        private bool creatingView, replaceView, browserDisposed;
        private int missedProbes;
        private ModelWindow models;

        internal MainWindow(Workspace workspace, bool browserOnly)
        {
            config = workspace;
            host = new WorkspaceHost(workspace);
            InitializeComponent();
            placement = WindowPlacement.Restore(this, config.Profile);
            using (var resource = System.Drawing.Icon.ExtractAssociatedIcon(
                       System.Windows.Forms.Application.ExecutablePath))
            using (var logo = new System.Drawing.Icon(resource, 64, 64))
                Mark.Source = System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(
                    logo.Handle, Int32Rect.Empty, BitmapSizeOptions.FromEmptyOptions());
            webOnly = openWeb = browserOnly;
            tray = new Tray(FocusWindow, () => ActivateCommand("--web"), () => Retry(true),
                            Settings, OpenModels, Quit, workspace.Address);
            timer.Tick += async (_, __) => await MonitorAsync();
            ContentRendered += OnOpened;
            Closing += OnClosing;
            Closed += (_, __) => EndSession();
        }

        private async void OnOpened(object sender, EventArgs e)
        {
            ContentRendered -= OnOpened;
            await ConnectAsync();
        }

        internal void ActivateCommand(string command)
        {
            if (exiting) return;
            if (command == "--quit") { Quit(); return; }
            if (command == "--web")
            {
                if (ready) LaunchBrowser();
                else
                {
                    openWeb = true;
                    if (!busy) Retry(false);
                }
                return;
            }
            webOnly = false;
            FocusWindow();
            if (ready) _ = MonitorAsync();
        }

        private void FocusWindow()
        {
            if (exiting) return;
            webOnly = false;
            if (!IsVisible) Show();
            if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
            Activate();
            if (hasPage && ready) Browser.Focus();
            else if (ready && !busy) _ = ShowPageAsync();
        }

        private async void LaunchBrowser(string requested = null)
        {
            if (exiting) return;
            if (!await host.Probe.ReadyAsync())
            {
                if (!exiting) Error("DISCONNECTED");
                return;
            }
            if (exiting) return;
            string target = config.BrowserAddress(requested);
            if (!Workspace.OpenLink(target))
            {
                FocusWindow();
                MessageBox.Show(this, "请将这个本机地址粘贴到浏览器中打开。\n\n" + config.Address,
                    "未能打开默认浏览器", MessageBoxButton.OK, MessageBoxImage.Information);
            }
            else if (webOnly) HideToTray();
        }

        private void Settings()
        {
            showSettings = true;
            FocusWindow();
            if (ready && hasPage) NavigateSettings();
        }

        private async void OpenModels()
        {
            if (busy || exiting) return;
            if (models != null) { models.Activate(); return; }
            // Editing from the tray must not surface a hidden window, especially in browser-only mode.
            models = new ModelWindow(config, ready && host.OwnsProcess);
            if (IsVisible && WindowState != WindowState.Minimized) models.Owner = this;
            else models.WindowStartupLocation = WindowStartupLocation.CenterScreen;
            bool saved = models.ShowDialog() == true;
            bool restart = saved && models.Restart;
            models = null;
            if (!saved || exiting) return;
            if (!restart)
            {
                tray.Tip("模型设置已保存", "退出并重新打开工作区后生效。");
                if (!ready) Retry(true);
                return;
            }
            busy = true;
            ready = false;
            timer.Stop();
            Stage("RETRY");
            try
            {
                if (!await host.StopAsync()) { Error("BUSY"); return; }
            }
            finally { busy = false; }
            await ConnectAsync();
        }

        private void NavigateSettings()
        {
            showSettings = false;
            Browser.CoreWebView2.Navigate(config.Address + "#settings");
        }

        private async Task ConnectAsync()
        {
            if (busy || exiting) return;
            busy = true;
            ready = false;
            timer.Stop();
            Stage("CHECKING");
            try
            {
                await host.StartAsync(new Progress<string>(stage => {
                    if (stage == "OPEN_MODELS")
                    {
                        if (ready && !busy && !exiting && host.OwnsProcess) OpenModels();
                        return;
                    }
                    if (!exiting && busy && !ready) Stage(stage);
                }), lifetime.Token);
                if (exiting) return;
                ready = true;
                missedProbes = 0;
                tray.Update("本机工作区已就绪", true);
                timer.Start();
                if (openWeb) { openWeb = false; LaunchBrowser(); }
                if (!webOnly) await ShowPageAsync();
            }
            catch (OperationCanceledException) when (exiting) { }
            catch (LaunchFailure e) { if (!exiting) Error(e.Message); }
            catch (Exception) { if (!exiting) Error("CONFIG"); }
            finally { busy = false; }
        }

        private async Task ShowPageAsync()
        {
            if (exiting || !ready || webOnly || creatingView) return;
            if (hasPage) { Reveal(); return; }
            creatingView = true;
            try
            {
                Stage("DISPLAY");
                if (replaceView)
                {
                    LayoutRoot.Children.Remove(Browser);
                    Browser.Dispose();
                    Browser = new Microsoft.Web.WebView2.Wpf.WebView2 { Visibility = Visibility.Hidden };
                    LayoutRoot.Children.Insert(0, Browser);
                    replaceView = false;
                }
                if (Browser.CoreWebView2 == null)
                {
                    PrivateFolders.Create(config.Profile);
                    var environment = await CoreWebView2Environment.CreateAsync(null,
                        Path.Combine(config.Profile, "WebView2"));
                    if (exiting) return;
                    await Browser.EnsureCoreWebView2Async(environment);
                    if (exiting) return;
                    ConfigureBrowser(Browser.CoreWebView2);
                }
                if (!await host.Probe.ReadyAsync()) { Error("DISCONNECTED"); return; }
                if (!exiting) Browser.CoreWebView2.Navigate(config.Address);
            }
            catch (Exception)
            {
                replaceView = true;
                if (!exiting) Error("WEBVIEW", true);
            }
            finally { creatingView = false; }
        }

        private void ConfigureBrowser(CoreWebView2 core)
        {
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsBuiltInErrorPageEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.UserAgent += " AgentDemoDesktop/" + typeof(MainWindow).Assembly.GetName().Version.ToString(3);
            core.NavigationStarting += (_, e) => {
                if (!ready || !config.LocalPage(e.Uri)) e.Cancel = true;
            };
            core.FrameNavigationStarting += (_, e) => e.Cancel = true;
            core.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
            core.NewWindowRequested += (_, e) =>
            {
                e.Handled = true;
                if (!ready || !e.IsUserInitiated) return;
                if (e.Uri == config.Address + "#setup-models")
                    Dispatcher.BeginInvoke(new Action(OpenModels));
                else if (config.LocalPage(e.Uri)) LaunchBrowser(e.Uri);
                else Workspace.OpenLink(e.Uri);
            };
            core.NavigationCompleted += (_, e) =>
            {
                if (exiting || !ready || e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled) return;
                if (!e.IsSuccess || e.HttpStatusCode >= 400)
                {
                    hasPage = false;
                    Error("DISPLAY", true);
                    return;
                }
                hasPage = true;
                Reveal();
            };
            core.ProcessFailed += (_, e) =>
            {
                if (exiting) return;
                if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                    e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
                {
                    hasPage = false;
                    replaceView = true;
                    Error("DISPLAY", true);
                }
            };
        }

        private void Reveal()
        {
            if (exiting || !ready) return;
            Panel.Visibility = Visibility.Collapsed;
            Browser.Visibility = Visibility.Visible;
            if (showSettings) NavigateSettings();
            if (IsActive) Browser.Focus();
        }

        private async Task MonitorAsync()
        {
            if (busy || !ready || exiting || checking) return;
            checking = true;
            try
            {
                if (await host.Probe.ReadyAsync()) missedProbes = 0;
                else if (!exiting && !busy && ++missedProbes >= 2)
                    Error("DISCONNECTED");
            }
            finally { checking = false; }
        }

        private void Stage(string stage)
        {
            (string title, string detail, double value) = stage switch {
                "CHECKING" => ("正在检查本机工作区", "正在确认应用和本机服务的状态。", 12),
                "INITIALIZING" => ("正在准备个人空间", "首次打开需要创建本地数据库，完成后即可开始使用。", 28),
                "POSTGRES" => ("正在连接本地资料库", "对话、资料和记忆保存在这台电脑上。", 42),
                "MIGRATIONS" => ("正在整理数据表", "首次准备可能需要一分钟，请保持窗口打开。", 57),
                "WORKSPACE" => ("正在启动工作区", "正在载入对话、资料库和任务。", 78),
                "DISPLAY" => ("正在打开窗口", "本机工作区已就绪。", 94),
                "STOP" => ("正在安全退出", "正在结束本次启动的服务。", 85),
                "RETRY" => ("正在重新连接", "请稍等，已有的个人资料会保留。", 35),
                _ => ("", "", 0),
            };
            if (value == 0) return;
            Browser.Visibility = Visibility.Hidden;
            Panel.Visibility = Visibility.Visible;
            Progress.Visibility = Visibility.Visible;
            Progress.Value = value;
            Actions.Visibility = Visibility.Collapsed;
            Headline.Text = title;
            Detail.Text = detail;
            Footnote.Text = "个人工作区 · 仅限本机访问";
            if (!ready) tray.Update(title, false);
        }

        private void Error(string code, bool serviceAvailable = false)
        {
            if (exiting) return;
            ready = serviceAvailable;
            if (!ready) { timer.Stop(); tray.Update("工作区连接中断", false); }
            Browser.Visibility = Visibility.Hidden;
            Panel.Visibility = Visibility.Visible;
            Progress.Visibility = Visibility.Collapsed;
            Actions.Visibility = Visibility.Visible;
            OpenWeb.Visibility = ready ? Visibility.Visible : Visibility.Collapsed;
            RepairWebView.Visibility = code == "WEBVIEW" ? Visibility.Visible : Visibility.Collapsed;
            Headline.Text = ready ? "暂时无法显示桌面窗口" : "未能连接工作区";
            Detail.Text = code switch {
                "PORTS" => $"本机端口 {config.UiPort} 或 {config.ApiPort} 正被其他服务使用。请关闭冲突的服务后重试。",
                "PGPORT" => "本机数据库端口正被其他程序占用。请先关闭冲突的数据库服务，再重试。",
                "DATABASE" => "资料库暂时无法连接。请确认磁盘空间充足、数据目录可用，再重试。",
                "PROFILE" => "个人资料目录不完整。请检查原来的资料目录或从备份恢复。应用不会重建已有数据。",
                "SCHEMA" => "资料库版本与应用不匹配。请保留原目录并检查版本与升级步骤。",
                "ASSETS" or "MISSING" => "应用文件不完整。请检查工作区所在磁盘，或重新安装 AgentDemo。",
                "TIMEOUT" or "BUSY" => "工作区仍在准备。请稍后重试，或退出后重新打开。",
                "MODELS" => "无法读取已保存的模型设置。请在托盘菜单打开「模型设置」，重新填写或恢复原配置。",
                "WEBVIEW" => "请安装或修复 Microsoft Edge WebView2 运行时。现在也可以通过浏览器使用。",
                "DISPLAY" => "页面载入中断。请重试，或在浏览器中继续使用。",
                "DISCONNECTED" => "与本机服务的连接中断。请重试以恢复连接，应用不会重复发送上一条消息。",
                _ => "请检查个人目录的读写权限和本地设置。可以重试，或退出后重新打开。",
            };
            Footnote.Text = "AgentDemo  ·  " + code;
            if (webOnly || openWeb)
            {
                webOnly = openWeb = false;
                if (!IsVisible) Show();
                Activate();
            }
            else if (!IsVisible)
                tray.Tip(Headline.Text, "双击托盘图标查看原因并重试。");
        }

        private async void Retry(bool focus)
        {
            if (exiting || busy) return;
            if (focus) { webOnly = false; if (!IsVisible) Show(); Activate(); }
            busy = true;
            timer.Stop();
            Stage("RETRY");
            try
            {
                if (host.OwnsProcess && !await host.Probe.ReadyAsync())
                    await host.StopAsync();
            }
            finally { busy = false; }
            await ConnectAsync();
        }

        private void RetryClick(object sender, RoutedEventArgs e) => Retry(true);
        private void OpenWebClick(object sender, RoutedEventArgs e) => LaunchBrowser();
        private void RepairClick(object sender, RoutedEventArgs e) =>
            Workspace.OpenLink("https://developer.microsoft.com/microsoft-edge/webview2/#download-section");
        private void QuitClick(object sender, RoutedEventArgs e) => Quit();

        private void OnClosing(object sender, CancelEventArgs args)
        {
            if (disposed) return;
            args.Cancel = true;
            if (exiting) return;
            if (ready) HideToTray();
            else Quit();
        }

        private void HideToTray()
        {
            if (!IsVisible) return;
            Hide();
            if (placement.TrayExplained) return;
            placement.TrayExplained = true;
            tray.Tip("工作区仍在运行", "双击托盘图标恢复窗口，右键可打开网页版或退出。");
        }

        private async void Quit()
        {
            if (exiting) return;
            exiting = true;
            ready = false;
            timer.Stop();
            lifetime.Cancel();
            Stage("STOP");
            // Close WebView2 on its UI thread while the dispatcher is still pumping
            // messages during the existing service shutdown.
            ReleaseBrowser();
            try { await host.StopAsync(); }
            catch (Exception ex) { System.Diagnostics.Debug.WriteLine(ex.GetType().Name); }
            EndSession();
            Application.Current?.Shutdown();
        }

        private void ReleaseBrowser()
        {
            if (browserDisposed) return;
            TryRelease(() => {
                Browser.Dispose();
                browserDisposed = true;
            });
        }

        private static void TryRelease(Action release)
        {
            // One failing component must not prevent cleanup of the remaining resources.
            try { release(); }
            catch (Exception ex) { System.Diagnostics.Debug.WriteLine(ex.GetType().Name); }
        }

        internal void EndSession()
        {
            if (disposed) return;
            exiting = disposed = true;
            ready = false;
            timer.Stop();
            lifetime.Cancel();
            ReleaseBrowser(); // Also covers Windows session end without a prior Quit.
            placement.Save(this, config.Profile);
            TryRelease(tray.Dispose);
            TryRelease(host.Dispose);
            TryRelease(lifetime.Dispose);
        }
    }
}
