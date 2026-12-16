using System;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace AgentDemo
{
    public partial class ModelEditor : UserControl
    {
        private readonly ModelService previous;
        private readonly TextBlock state;
        private readonly ServiceRole role;
        private CancellationTokenSource checking;
        internal event Action Edited;
        internal bool RemovesOverride => previous != null && !previous.Disabled && Mode.SelectedIndex != 1;
        internal string Label => ModelService.Label(role);

        internal ModelEditor(ServiceRole role, ModelService previous, TextBlock state)
        {
            this.role = role;
            this.previous = previous;
            this.state = state;
            InitializeComponent();
            Heading.Content = Label + "服务";
            Hint.Text = role switch {
                ServiceRole.Primary => "负责生成回答和对话摘要。提问、历史和选中的资料会发给此服务。第一个模型为默认选项。",
                ServiceRole.Secondary => "用于切换服务或并排比较回答。选中后也会收到同一份问题和上下文，不会自动接管主对话。",
                ServiceRole.Local => "先在本机启动兼容服务。这里只接受回环地址，始终不发送 API 密钥。对话时在模型菜单选择。",
                ServiceRole.Embedding => "可选的 1536 维向量服务。勾选向量索引或语义检索后，会收到资料分段或问题。换模型后可重新建立索引。",
                _ => "可选的 Jina 兼容重排服务。启用语义检索后会收到问题和候选片段。停用后仍有本地排序。",
            };
            AddressLabel.Content = role == ServiceRole.Rerank ? "重排请求地址" : "服务根地址";
            AddressHint.Text = role switch {
                ServiceRole.Local => "使用 127.0.0.1、localhost 或 [::1]，按服务要求填写端口和路径。",
                ServiceRole.Rerank => "填写完整的 POST 地址，包含重排路径。本机可用 HTTP，远程需 HTTPS。",
                ServiceRole.Embedding => "保留所需的 /v1 等路径，程序会追加 /embeddings。远程需 HTTPS。",
                _ => "填写 OpenAI 兼容地址，程序会追加 /chat/completions。远程需 HTTPS。",
            };
            if (ModelService.Multiple(role))
            {
                NamesLabel.Content = "模型名称，每行一个";
                Names.AcceptsReturn = true;
                Names.MinHeight = 58;
                Names.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            }
            if (role == ServiceRole.Local) Secret.Visibility = Visibility.Collapsed;
            Address.Text = previous?.Endpoint ?? (role == ServiceRole.Local ? "http://127.0.0.1:8080/v1" : "");
            Names.Text = previous?.Models == null ? "" : string.Join(Environment.NewLine, previous.Models);
            Address.TextChanged += (_, __) => AddressChanged();
            Names.TextChanged += (_, __) => ResetCheck();
            ApiKey.PasswordChanged += (_, __) => ResetCheck();
            Mode.SelectionChanged += (_, __) => UpdateMode();
            RemoveKey.Checked += (_, __) => { ApiKey.Clear(); ApiKey.IsEnabled = false; ResetCheck(); };
            RemoveKey.Unchecked += (_, __) => { ApiKey.IsEnabled = true; ResetCheck(); };
            Mode.SelectedIndex = previous == null ? 0 : previous.Disabled ? 2 : 1;
            AddressChanged();
        }

        private void UpdateMode()
        {
            bool custom = Mode.SelectedIndex == 1, off = Mode.SelectedIndex == 2;
            state.Text = custom ? "自定义" : off ? "已停用" : "沿用工作区";
            state.Foreground = custom ? Brushes.DarkSlateBlue : Brushes.DimGray;
            ResetCheck();
            Fields.Visibility = Test.Visibility = custom ? Visibility.Visible : Visibility.Collapsed;
            Defaults.Visibility = custom ? Visibility.Collapsed : Visibility.Visible;
            DefaultTitle.Text = off ? "停用这项服务" : "沿用此工作区的设置";
            DefaultHint.Text = (off
                ? "即便原工作区已配置这项服务，也不会使用它。其他服务照常工作。"
                : "没有原配置时，此项保持关闭。选择「自定义服务」可单独填写。") +
                (RemovesOverride ? " 保存将清除此项在客户端单独保存的地址、模型和密钥。" : "") +
                "工作区的配置文件不会被改写。";
        }

        private void AddressChanged()
        {
            // A draft key, just like a saved one, must not follow an address change.
            ApiKey.Clear();
            ResetCheck();
            RemoveKey.IsChecked = false;
            string address = Address.Text.Trim();
            try { address = ModelService.ValidateEndpoint(role, address); }
            catch (ArgumentException) { /* A partial address is validated when saving. */ }
            bool reuse = previous?.Endpoint == address && !string.IsNullOrEmpty(previous?.Key);
            bool local = ModelService.Loopback(address);
            RemoveKey.Visibility = local && reuse ? Visibility.Visible : Visibility.Collapsed;
            SecretHint.Text = reuse
                ? "此地址已有加密密钥。留空沿用，填写新值可替换。更换地址后需重新填写。"
                : (local ? "本机服务无需鉴权时可以留空。" : "") +
                  "密钥由当前 Windows 账号加密保存，不会传给浏览器。";
        }

        internal ModelService ReadSelection() => Mode.SelectedIndex switch {
            0 => null,
            2 => ModelService.Off(role),
            _ => ModelService.Create(role, Address.Text, Names.Text, ApiKey.Password, previous,
                                     RemoveKey.IsChecked == true),
        };

        private void ResetCheck()
        {
            checking?.Cancel();
            checking = null;
            Test.IsEnabled = true;
            Test.Content = "测试连接";
            CheckResult.Foreground = Brushes.DimGray;
            CheckResult.Text = (ModelService.Multiple(role) ? "测试首个模型。" : "") +
                "测试只发送固定示例，不包含个人资料。";
            Edited?.Invoke();
        }

        private async void TestConnection(object sender, RoutedEventArgs e)
        {
            ResetCheck();
            ModelService service;
            try { service = ReadSelection(); }
            catch (ArgumentException ex)
            {
                CheckResult.Foreground = Brushes.Firebrick;
                CheckResult.Text = ex.Message;
                return;
            }
            if (service == null || service.Disabled) return;
            using (var pending = new CancellationTokenSource())
            {
                checking = pending;
                Test.IsEnabled = false;
                Test.Content = "测试中…";
                CheckResult.Text = "正在向已填写的地址发送测试示例，最长等待 20 秒。";
                string message;
                bool success = false;
                try
                {
                    await ModelProbe.CheckAsync(service, pending.Token);
                    success = true;
                    message = role switch {
                        ServiceRole.Embedding => "连接成功，收到了 1536 维向量。",
                        ServiceRole.Rerank => "连接成功，收到了两条相关性分数。",
                        _ => "连接成功，收到了首个模型的流式回答。",
                    };
                }
                catch (ModelProbe.Failure ex) { message = ex.Message; }
                catch (OperationCanceledException) { message = "等待超时，请确认服务正在运行后重试。"; }
                catch (Exception) { message = "无法连接，请检查地址、网络和服务状态。"; }
                if (checking != pending) return;
                checking = null;
                Test.IsEnabled = true;
                Test.Content = "测试连接";
                CheckResult.Foreground = success ? Brushes.DarkGreen : Brushes.Firebrick;
                CheckResult.Text = message;
            }
        }

        internal void ClearSecret()
        {
            ResetCheck();
            ApiKey.Clear();
        }
    }
}
