using System;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace AgentDemo
{
    public partial class ModelEditor : UserControl
    {
        private readonly ModelService previous;
        private readonly Workspace workspace;
        private readonly TextBlock state;
        private readonly ServiceRole role;
        private readonly string[] protocols;
        private CancellationTokenSource checking;
        internal event Action Edited;
        internal event Action Deleted;
        internal bool RemovesOverride => previous != null && !previous.Disabled && Mode.SelectedIndex != 1;
        internal string Label => ModelService.Label(role);
        internal ServiceRole Role => role;
        internal string ServiceId => Identifier.Text.Trim();
        private string ProtocolId => protocols[Math.Max(0, Protocol.SelectedIndex)];

        internal ModelEditor(Workspace workspace, ServiceRole role, ModelService previous, TextBlock state,
                             string initialId = "")
        {
            this.workspace = workspace;
            this.role = role;
            this.previous = previous;
            this.state = state;
            InitializeComponent();
            var options = previous?.Options ?? new ServiceOptions();
            bool added = ModelService.Dynamic(role), chat = ModelService.Chat(role);
            bool search = role == ServiceRole.Search, mcp = role == ServiceRole.Mcp;
            bool remote = role == ServiceRole.Remote, embedding = role == ServiceRole.Embedding;
            Heading.Content = Label;
            Hint.Text = role switch {
                ServiceRole.Primary => "负责生成回答和对话摘要。提问、历史和选中的资料会发给此服务，第一个模型为默认选项。",
                ServiceRole.Secondary or ServiceRole.Custom => "选中后会收到问题和上下文。多个模型可切换或对照，自动选择仅在同一服务内进行。",
                ServiceRole.Local => "只接受本机服务，不发送 API 密钥。请先启动推理服务，再在对话中选择模型。",
                ServiceRole.Embedding => "开启向量索引或语义检索时，服务会收到资料分段或问题。停用后仍可使用内置中文检索。",
                ServiceRole.Rerank => "语义检索时，服务会收到问题和候选资料片段。停用后仍有本地排序。",
                ServiceRole.Search => "只向所选服务发送搜索词。可以要求逐次确认。关闭原文读取后，使用标题、摘要和链接回答。",
                ServiceRole.Mcp => "管理工作区和新增的 MCP 服务。可限制启动时发现的服务，或停用全部。联网搜索单独设置。",
                _ => "使用 Streamable HTTP 接入可信的 MCP 服务。启用后会发现工具，执行时发送工具参数。若有允许名单，请同时加入此标识。",
            };
            if (added)
            {
                Identity.Visibility = Remove.Visibility = Visibility.Visible;
                Mode.Visibility = Visibility.Collapsed;
                Identifier.Text = previous?.Options.Id ?? initialId;
            }
            if (mcp)
            {
                ((ComboBoxItem)Mode.Items[1]).Content = "只连接指定服务";
                ((ComboBoxItem)Mode.Items[2]).Content = "停用全部 MCP";
                NamesLabel.Content = "允许的服务名，每行一个";
                Selectors.Visibility = AddressArea.Visibility = Visibility.Collapsed;
            }
            if (mcp || role == ServiceRole.Local) Secret.Visibility = AuthArea.Visibility = Visibility.Collapsed;
            if (!mcp && ModelService.Multiple(role)) NamesLabel.Content = "模型名称，每行一个";
            if (ModelService.Multiple(role))
            {
                Names.AcceptsReturn = true;
                Names.MinHeight = 58;
                Names.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            }
            ModelArea.Visibility = Show(!search && !remote);
            SearchArea.Visibility = Show(search);
            EmbeddingArea.Visibility = Show(embedding);
            Advanced.Visibility = Show(chat);
            Full.Visibility = Show(chat || embedding);
            Full.IsChecked = options.Full;
            protocols = ServiceOptions.Protocols(role);
            Protocol.ItemsSource = protocols.Select(ProtocolName).ToArray();
            Protocol.SelectedIndex = Math.Max(0, Array.IndexOf(protocols, options.Protocol));
            Protocol.IsEnabled = protocols.Length > 1;
            Auth.ItemsSource = new[] { "按协议自动", "Bearer", "x-api-key", "api-key" };
            Auth.SelectedIndex = Math.Max(0, Array.IndexOf(ServiceOptions.AuthModes, options.Auth));
            TokenParameter.ItemsSource = new[] { "max_tokens", "max_completion_tokens", "不发送上限" };
            TokenParameter.SelectedIndex = Array.IndexOf(ServiceOptions.TokenParameters, options.TokenParameter);
            Version.ItemsSource = new[] { "2026-10-21", "2023-06-01" };
            Version.SelectedItem = options.Version;
            Temperature.ItemsSource = new[] { "默认", "不发送", "0", "0.3", "0.7", "1" };
            Temperature.Text = options.Temperature switch { "default" => "默认", "omit" => "不发送", _ => options.Temperature };
            ContextMaxChars.Text = options.ContextMaxChars.ToString();
            MaxTokens.Text = options.MaxTokens.ToString();
            Dimensions.Text = options.Dimensions.ToString();
            SendDimensions.IsChecked = options.SendDimensions;
            Limit.Text = options.Limit.ToString();
            TimeoutSeconds.Text = options.Timeout.ToString();
            PageLimit.Text = options.Pages.ToString();
            RewriteSeconds.Text = options.RewriteTimeout.ToString();
            AllowedDomains.Text = options.AllowedDomains;
            BlockedDomains.Text = options.BlockedDomains;
            Confirm.IsChecked = options.Confirm;
            Rewrite.IsChecked = options.Rewrite;
            Fetch.IsChecked = options.Fetch;
            Address.Text = previous?.Endpoint ?? (role == ServiceRole.Local ? "http://127.0.0.1:8080/v1" : "");
            Names.Text = previous?.Models == null ? (mcp ? "fetch" : "") : string.Join(Environment.NewLine, previous.Models);
            foreach (var item in new[] { Names, Limit, TimeoutSeconds, ContextMaxChars, MaxTokens, Dimensions,
                                         PageLimit, RewriteSeconds, AllowedDomains, BlockedDomains })
                item.TextChanged += (_, __) => ResetCheck();
            Address.TextChanged += (_, __) => AddressChanged();
            Identifier.TextChanged += (_, __) => { AddressChanged(); UpdateMode(); };
            Protocol.SelectionChanged += (_, __) => {
                if (search) Address.Text = ProtocolId switch {
                    "tavily" => "https://api.tavily.com/search",
                    "brave" => "https://api.search.brave.com/res/v1/web/search",
                    _ => "",
                };
                AddressChanged();
            };
            Auth.SelectionChanged += (_, __) => AddressChanged();
            Version.SelectionChanged += (_, __) => AddressChanged();
            TokenParameter.SelectionChanged += (_, __) => ResetCheck();
            Temperature.AddHandler(TextBox.TextChangedEvent, new TextChangedEventHandler((_, __) => ResetCheck()));
            Full.Checked += (_, __) => AddressChanged();
            Full.Unchecked += (_, __) => AddressChanged();
            foreach (var item in new[] { Confirm, Fetch, Rewrite, SendDimensions })
            {
                item.Checked += (_, __) => ResetCheck();
                item.Unchecked += (_, __) => ResetCheck();
            }
            ApiKey.PasswordChanged += (_, __) => { ResetCheck(); ClearChoices(); };
            Mode.SelectionChanged += (_, __) => { UpdateMode(); AddressChanged(); };
            RemoveKey.Checked += (_, __) => { ApiKey.Clear(); ApiKey.IsEnabled = false; ResetCheck(); };
            RemoveKey.Unchecked += (_, __) => { ApiKey.IsEnabled = true; ResetCheck(); };
            Choices.SelectionChanged += (_, __) => {
                if (Choices.SelectedItem is not string selected) return;
                string current = Names.Text.Trim();
                if (ModelService.Multiple(role) && current.Length > 0)
                {
                    if (!current.Split('\r', '\n', ',', '，').Contains(selected))
                        Names.Text = current + Environment.NewLine + selected;
                }
                else Names.Text = selected;
                Choices.SelectedIndex = -1;
                Names.ScrollToEnd();
            };
            Mode.SelectedIndex = added ? 1 : previous == null ? 0 : previous.Disabled ? 2 : 1;
        }

        private static Visibility Show(bool value) => value ? Visibility.Visible : Visibility.Collapsed;
        private static string ProtocolName(string code) => code switch {
            "chat-completions" => "Chat Completions",
            "responses" => "OpenAI Responses",
            "messages" => "Anthropic Messages",
            "http-json" => "自定义 HTTP JSON",
            "searxng" => "SearXNG",
            "tavily" => "Tavily",
            "brave" => "Brave Search",
            "bing" => "Bing 兼容接口",
            "jina" => "Jina Rerank",
            "cohere" => "Cohere Rerank",
            "streamable-http" => "Streamable HTTP",
            _ => "Embeddings",
        };

        private void UpdateMode()
        {
            bool custom = Mode.SelectedIndex == 1, off = Mode.SelectedIndex == 2;
            state.Text = ModelService.Dynamic(role) ? ServiceId : custom ? "自定义" : off ? "已停用" : "沿用工作区";
            state.Foreground = custom ? Brushes.DarkSlateBlue : Brushes.DimGray;
            ResetCheck();
            Fields.Visibility = Show(custom);
            Test.Visibility = Show(custom && role != ServiceRole.Mcp);
            Defaults.Visibility = Show(!custom);
            DefaultTitle.Text = off ? "停用这项服务" : "沿用此工作区的设置";
            DefaultHint.Text = (off
                ? "保存并生效后，即便原工作区已配置这项服务，也不会使用它。"
                : role == ServiceRole.Mcp
                    ? "沿用工作区中已启用的服务。独立安装默认提供 fetch。服务名与允许名单严格匹配。"
                    : "没有原配置时，此项保持关闭。选择「自定义服务」可单独填写。") +
                (RemovesOverride ? " 保存将清除此项在客户端单独保存的设置。" : "") +
                "工作区的配置文件不会被改写。";
        }

        private void ClearChoices()
        {
            Choices.ItemsSource = null;
            Choices.Visibility = Visibility.Collapsed;
        }

        private ServiceOptions Options() => new ServiceOptions {
            Id = ServiceId, Protocol = ProtocolId, Auth = ServiceOptions.AuthModes[Auth.SelectedIndex],
            Full = Full.IsChecked == true || role == ServiceRole.Rerank || role == ServiceRole.Search ||
                   role == ServiceRole.Remote,
            ContextMaxChars = string.IsNullOrWhiteSpace(ContextMaxChars.Text) ? null : Number(ContextMaxChars),
            MaxTokens = Number(MaxTokens), TokenParameter = ServiceOptions.TokenParameters[TokenParameter.SelectedIndex],
            Temperature = Temperature.Text.Trim() switch {
                "默认" or "" => "default", "不发送" => "omit", _ => Temperature.Text.Trim(),
            },
            Version = (string)Version.SelectedItem,
            Dimensions = Number(Dimensions), SendDimensions = SendDimensions.IsChecked == true,
            Confirm = Confirm.IsChecked == true, Rewrite = Rewrite.IsChecked == true,
            Fetch = Fetch.IsChecked == true, Limit = Number(Limit), Timeout = Number(TimeoutSeconds),
            Pages = Number(PageLimit), RewriteTimeout = Number(RewriteSeconds),
            AllowedDomains = AllowedDomains.Text, BlockedDomains = BlockedDomains.Text,
        };
        private static int Number(TextBox box) => int.TryParse(box.Text.Trim(), out int value) ? value : 0;

        private void AddressChanged()
        {
            ApiKey.Clear();
            ResetCheck();
            ClearChoices();
            RemoveKey.IsChecked = false;
            var options = Options();
            bool chat = ModelService.Chat(role);
            string id = options.Protocol;
            TokenArea.Visibility = Show(id == "chat-completions");
            VersionArea.Visibility = Show(id == "messages");
            TemperatureArea.Visibility = Show(id != "messages");
            Discover.Visibility = Show(!options.Full && (chat || role == ServiceRole.Embedding));
            AddressLabel.Content = options.Full ? "完整请求地址" : "服务根地址";
            AddressHint.Text = options.Full
                ? "按所填写的完整路径请求。远程使用 HTTPS，不含密钥、查询参数或片段。"
                : "保留服务要求的 /v1 等路径，程序会追加 /" +
                    (id == "chat-completions" ? "chat/completions" : id) + "。";
            string address = Address.Text.Trim();
            try { address = ModelService.ValidateEndpoint(role, address, options.Full); }
            catch (ArgumentException) { /* Partial typing. Save validates again. */ }
            bool reuse = previous?.Endpoint == address && options.SameDestination(previous.Options)
                         && !string.IsNullOrEmpty(previous.Key);
            bool optional = ModelService.OptionalKey(role, options, address);
            RemoveKey.Visibility = Show(optional && reuse);
            SecretHint.Text = reuse
                ? "已有加密密钥。留空沿用，填写新值可替换。更换目标后需重新填写。"
                : (optional ? "无需鉴权时可以留空。" : "") + "使用当前 Windows 账号加密，不传给浏览器。";
        }

        internal ModelService ReadSelection(bool models = false) => Mode.SelectedIndex switch {
            0 => null,
            2 => ModelService.Off(role),
            _ => ModelService.Create(role, Address.Text, models ? "discover" : Names.Text,
                                     ApiKey.Password, previous, RemoveKey.IsChecked == true, Options()),
        };

        private void ResetCheck()
        {
            checking?.Cancel();
            checking = null;
            Test.IsEnabled = Discover.IsEnabled = true;
            Test.Content = "测试连接";
            Discover.Content = "获取模型";
            CheckResult.Foreground = Brushes.DimGray;
            CheckResult.Text = role switch {
                ServiceRole.Remote => "测试仅连接并获取工具列表，不会执行工具。",
                ServiceRole.Mcp => "例如 fetch、github。未列出的服务不会连接，已禁用项不会被强制启用。",
                ServiceRole.Search => "测试仅发送搜索词 AgentDemo，不会打开结果网页。",
                _ => (ModelService.Chat(role) ? "测试首个模型。" : "") + "使用固定示例，不含工作区内容。",
            };
            Edited?.Invoke();
        }

        private void RemoveService(object sender, RoutedEventArgs e) => Deleted?.Invoke();
        private async void TestConnection(object sender, RoutedEventArgs e) => await Check(false);
        private async void ListModels(object sender, RoutedEventArgs e) => await Check(true);

        private async Task Check(bool models)
        {
            ResetCheck();
            if (models) ClearChoices();
            ModelService service;
            try { service = ReadSelection(models); }
            catch (ArgumentException ex)
            {
                CheckResult.Foreground = Brushes.Firebrick;
                CheckResult.Text = ex.Message;
                Scroll.ScrollToTop();
                return;
            }
            if (service == null || service.Disabled) return;
            using (var pending = new CancellationTokenSource())
            {
                checking = pending;
                Test.IsEnabled = Discover.IsEnabled = false;
                if (models) Discover.Content = "正在获取…";
                else Test.Content = "测试中…";
                CheckResult.Text = models ? "正在请求 /models，最长等待 20 秒。" : "正在向所选服务发送测试请求，最长等待 20 秒。";
                string message;
                string[] list = null;
                bool success = false;
                try
                {
                    list = await ModelProbe.CheckAsync(workspace, service, models, pending.Token);
                    success = true;
                    message = models ? $"读取到 {list.Length} 个模型，选择后加入下方列表。" : role switch {
                        ServiceRole.Embedding => $"连接成功，收到了 {service.Options.Dimensions} 维向量。",
                        ServiceRole.Rerank => "连接成功，收到了两条相关性分数。",
                        ServiceRole.Search => "连接成功，搜索响应格式正确。",
                        ServiceRole.Remote => "连接成功，已读取工具目录。",
                        _ => "连接成功，收到了首个模型的完整流式回答。",
                    };
                }
                catch (ModelProbe.Failure ex) { message = ex.Message; }
                catch (OperationCanceledException) { message = "等待超时，请确认服务正在运行后重试。"; }
                catch (Exception) { message = "无法连接，请检查地址、网络和服务状态。"; }
                if (checking != pending) return;
                checking = null;
                ResetCheck();
                CheckResult.Foreground = success ? Brushes.DarkGreen : Brushes.Firebrick;
                CheckResult.Text = message;
                if (success && models)
                {
                    Choices.ItemsSource = list;
                    Choices.Visibility = Visibility.Visible;
                    Choices.BringIntoView();
                    Choices.Focus();
                    Choices.IsDropDownOpen = true;
                }
                else Scroll.ScrollToTop();
            }
        }

        internal void ClearSecret()
        {
            ResetCheck();
            ApiKey.Clear();
        }
    }
}
