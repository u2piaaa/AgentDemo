using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace AgentDemo.Checks
{
    // Opt-in test for a desktop session. Never open the installed profile or contact a provider.
    internal static class SettingsWindowChecks
    {
        private static void Click(Button button) => button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));

        private static Button ButtonIn(DependencyObject node, string label)
        {
            if (node is Button b && b.Content as string == label) return b;
            for (int i = 0; i < VisualTreeHelper.GetChildrenCount(node); i++)
            {
                var found = ButtonIn(VisualTreeHelper.GetChild(node, i), label);
                if (found != null) return found;
            }
            return null;
        }

        private static ModelEditor Select(ModelWindow window, ServiceRole role)
        {
            var tabs = window.Services;
            tabs.SelectedItem = tabs.Items.Cast<TabItem>()
                .Single(item => ((ModelEditor)item.Content).Role == role);
            window.UpdateLayout();
            return (ModelEditor)tabs.SelectedContent;
        }

        private static void Capture(ModelWindow dialog, string output, string key)
        {
            if (output == null) return;
            // Fit a typical large desktop, including the confirmation and read checkboxes.
            dialog.Height = 1030;
            dialog.Width = 905;
            dialog.UpdateLayout();
            var content = (FrameworkElement)dialog.Content;
            var rect = new Rect(content.RenderSize);
            var surface = new DrawingVisual();
            using (var draw = surface.RenderOpen())
            {
                draw.DrawRectangle(Brushes.White, null, new Rect(0, 0, rect.Width + 48, rect.Height + 36));
                draw.DrawRectangle(new VisualBrush(content), null, new Rect(24, 18, rect.Width, rect.Height));
            }
            var image = new RenderTargetBitmap((int)Math.Ceiling(rect.Width + 48),
                (int)Math.Ceiling(rect.Height + 36), 96, 96, PixelFormats.Pbgra32);
            image.Render(surface);
            var png = new PngBitmapEncoder();
            png.Frames.Add(BitmapFrame.Create(image));
            using (var file = new FileStream(Path.Combine(output, key + ".png"), FileMode.CreateNew))
                png.Save(file);
        }

        private static bool? Open(Workspace config, Action<ModelWindow> action)
        {
            var window = new ModelWindow(config, true) {
                ShowActivated = false, ShowInTaskbar = false, Opacity = 0,
                WindowStartupLocation = WindowStartupLocation.Manual, Left = -32000, Top = -32000
            };
            Exception error = null;
            window.Dispatcher.BeginInvoke(DispatcherPriority.ApplicationIdle, new Action(() => {
                try { action(window); }
                catch (Exception ex) { error = ex; }
                finally { if (window.IsVisible) window.Close(); }
            }));
            var saved = window.ShowDialog();
            if (error != null) throw new InvalidOperationException("Settings check failed", error);
            return saved;
        }

        internal static void Run(Action<bool, string> expect, string output)
        {
            if (output != null) Directory.CreateDirectory(output);
            string root = Path.Combine(Path.GetTempPath(), "AgentDemo-settings-" + Guid.NewGuid().ToString("N"));
            var app = Directory.CreateDirectory(Path.Combine(root, "app"));
            try
            {
                File.WriteAllText(Path.Combine(app.FullName, "desktop.json"), "{\"Portable\":true}");
                var config = Workspace.Load(app.FullName);
                string path = Path.Combine(config.Profile, "models.dat");
                expect(config.Portable && config.Packaged && !File.Exists(path), "new portable profile");
                var key = Guid.NewGuid().ToString("N");
                var result = Open(config, w => {
                    expect(w.Services.Items.Count == 7 && !w.Restart, "built-in pages and deferred activation");
                    var main = Select(w, ServiceRole.Primary);
                    expect(main.Mode.SelectedIndex == 0 && main.ReadSelection() == null, "inherit primary");
                    main.Mode.SelectedIndex = 1;
                    main.Address.Text = "http://127.0.0.1:8080/v1";
                    main.ApiKey.Password = key;
                    main.Protocol.SelectedIndex = 1;
                    expect(main.ApiKey.Password == "" && main.TokenArea.Visibility == Visibility.Collapsed,
                           "clear credentials on protocol change");
                    Click(ButtonIn(w, "保存设置"));
                    expect(w.IsVisible && !string.IsNullOrWhiteSpace(w.Warning.Text) &&
                        !File.Exists(path), "invalid draft keeps the window open without writing");
                    main.Names.Text = "Orchid\nCedar";
                    main.ApiKey.Password = key;
                    main.Address.Text = "http://127.0.0.1:9100/v1";
                    expect(main.ApiKey.Password == "", "clear credentials on address change");
                    main.ApiKey.Password = key;
                    main.Auth.SelectedIndex = 3;
                    expect(main.ApiKey.Password == "", "clear credentials on authentication change");
                    Capture(w, output, "desktop-provider");
                    main.ApiKey.Password = key;
                    var search = Select(w, ServiceRole.Search);
                    search.Mode.SelectedIndex = 1;
                    search.Protocol.SelectedIndex = 3;
                    search.Address.Text = "http://127.0.0.1:9200/search";
                    search.Fetch.IsChecked = false;
                    search.AllowedDomains.Text = "example.org";
                    w.UpdateLayout();
                    expect(search.Confirm.IsChecked == true && !search.PageLimit.IsEnabled, "review and no reads");
                    Capture(w, output, "desktop-search");
                    var local = Select(w, ServiceRole.Local);
                    local.Mode.SelectedIndex = 1;
                    expect(local.Address.Text.StartsWith("http://127.0.0.1:") && !local.ApiKey.IsVisible &&
                           !local.Auth.IsVisible, "local endpoint and no key field");
                    local.Names.Text = "Local-Chat";
                    Capture(w, output, "desktop-local");
                    local.Mode.SelectedIndex = 2;
                    expect(local.ReadSelection().Disabled, "disabled local override");
                    var embedding = Select(w, ServiceRole.Embedding);
                    embedding.Mode.SelectedIndex = 1;
                    embedding.Address.Text = "http://127.0.0.1:9080/v1";
                    embedding.Names.Text = "Local-Embed";
                    embedding.Dimensions.Text = "768";
                    embedding.SendDimensions.IsChecked = true;
                    Capture(w, output, "desktop-embedding");
                    var ranking = Select(w, ServiceRole.Rerank);
                    ranking.Mode.SelectedIndex = 1;
                    ranking.Address.Text = "http://127.0.0.1:9020/v1/rerank";
                    ranking.Names.Text = "Local-Rank";
                    expect(ranking.ReadSelection().Options.Full, "reranker uses full endpoint");
                    Capture(w, output, "desktop-rerank");
                    var tools = Select(w, ServiceRole.Mcp);
                    tools.Mode.SelectedIndex = 1;
                    tools.Names.Text = "fetch\nresearch";
                    expect(!tools.Test.IsVisible && !tools.ApiKey.IsVisible, "tool filter has no credentials");
                    var add = ButtonIn(w, "＋ 对话服务");
                    Click(add);
                    var custom = (ModelEditor)w.Services.SelectedContent;
                    expect(custom.Role == ServiceRole.Custom && custom.ServiceId == "api-1", "add a provider");
                    custom.Identifier.Text = "illustration";
                    custom.Protocol.SelectedIndex = 2;
                    custom.Address.Text = "https://chat.example.org/v1";
                    custom.Names.Text = "Model-B";
                    custom.ApiKey.Password = key;
                    Click(add);
                    var other = (ModelEditor)w.Services.SelectedContent;
                    expect(other != custom && w.Services.Items.Count == 9, "second additional provider");
                    Click(other.Remove);
                    expect(w.Services.Items.Count == 8, "remove unsaved provider");
                    Click(ButtonIn(w, "＋ 远程 MCP"));
                    var remote = (ModelEditor)w.Services.SelectedContent;
                    expect(remote.Role == ServiceRole.Remote, "add remote MCP");
                    remote.Identifier.Text = "research";
                    remote.Address.Text = "https://research.example.org/mcp";
                    Capture(w, output, "desktop-mcp");
                    remote.ApiKey.Password = key;
                    w.Width = w.MinWidth;
                    w.Height = w.MinHeight;
                    w.UpdateLayout();
                    expect(remote.Scroll.ViewportHeight > 0 && remote.Scroll.ScrollableHeight > 0 &&
                        ButtonIn(w, "保存设置").IsVisible, "narrow settings are scrollable with save in reach");
                    w.ApplyNow.IsChecked = true;
                    expect(w.Restart && w.Timing.Text.Contains("重新连接"), "activation warning");
                    w.ApplyNow.IsChecked = false;
                    Click(ButtonIn(w, "保存设置"));
                    if (w.IsVisible) throw new InvalidOperationException(w.Warning.Text);
                });
                expect(result == true && File.Exists(path), "native save");
                var bytes = File.ReadAllBytes(path);
                var profile = ModelProfile.Read(config.Profile);
                var chat = profile.Find(ServiceRole.Primary);
                expect(chat.Options.Protocol == "responses" && chat.Options.Auth == "api-key" &&
                       chat.Key == key && chat.Models.SequenceEqual(new[] { "Orchid", "Cedar" }),
                       "saved provider and model list");
                var vector = profile.Find(ServiceRole.Embedding).Options;
                expect(vector.Dimensions == 768 && vector.SendDimensions, "saved embedding dimension");
                expect(profile.Find(ServiceRole.Local).Disabled, "saved disable");
                var web = profile.Find(ServiceRole.Search).Options;
                expect(web.Protocol == "searxng" && web.Confirm && !web.Fetch, "saved search controls");
                expect(profile.Added.Length == 2 && profile.Added.Any(s => s.Options.Id == "research") &&
                       profile.Added.Any(s => s.Options.Protocol == "messages"), "saved custom connections");
                var cancelled = Open(config, w => {
                    expect(w.Services.Items.Count == 9, "reload custom pages");
                    var primary = Select(w, ServiceRole.Primary);
                    expect(primary.ApiKey.Password == "" && primary.ReadSelection().Key == key,
                        "no plaintext key echoed and same destination reuse");
                    primary.Address.Text = "http://127.0.0.1:9210/v1";
                    expect(string.IsNullOrEmpty(primary.ReadSelection().Key), "new endpoint cannot use stored key");
                    var provider = Select(w, ServiceRole.Custom);
                    expect(provider.ApiKey.Password == "" && provider.ReadSelection().Key == key,
                           "custom provider key hidden and retained");
                    provider.Identifier.Text = "another";
                    bool blocked = false;
                    try { blocked = string.IsNullOrEmpty(provider.ReadSelection().Key); }
                    catch (ArgumentException) { blocked = true; }
                    expect(blocked, "new service identity cannot use stored key");
                    var button = ButtonIn(w, "＋ 远程 MCP");
                    for (int i = 0; i < 12; i++) Click(button);
                    expect(w.Services.Items.Count == 20 && w.Warning.Text.Contains("12"),
                           "per-kind connection cap includes existing services");
                    Click(ButtonIn(w, "取消"));
                });
                expect(cancelled == false && File.ReadAllBytes(path).SequenceEqual(bytes), "cancel preserves file");
            }
            finally
            {
                if (Directory.GetParent(root).FullName == new DirectoryInfo(Path.GetTempPath()).FullName.TrimEnd('\\')
                    && Path.GetFileName(root).StartsWith("AgentDemo-settings-", StringComparison.Ordinal))
                    Directory.Delete(root, true);
            }
        }
    }
}
