using System;
using System.Windows;
using System.Windows.Controls;

namespace AgentDemo
{
    public partial class ModelWindow : Window
    {
        private readonly string folder;
        private readonly ModelProfile previous;
        internal bool Restart => ApplyNow.IsChecked == true;

        internal ModelWindow(string folder, bool owned)
        {
            this.folder = folder;
            InitializeComponent();
            MaxHeight = SystemParameters.WorkArea.Height;
            try { previous = ModelProfile.Read(folder); }
            catch (Exception)
            {
                Warning.Text = "无法读取保存的模型设置。请重新填写，或保存「沿用工作区原有配置」恢复。";
            }
            Mode.SelectedIndex = previous == null ? 0 : previous.Local ? 1 : 2;
            ApplyNow.Visibility = owned ? Visibility.Visible : Visibility.Collapsed;
            ApplyNow.Checked += (_, __) => Timing.Text = "保存后重新连接";
            ApplyNow.Unchecked += (_, __) => Timing.Text = "下次启动工作区时生效";
        }

        private void SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            bool local = Mode.SelectedIndex == 1;
            Fields.Visibility = Mode.SelectedIndex > 0 ? Visibility.Visible : Visibility.Collapsed;
            Secret.Visibility = local ? Visibility.Collapsed : Visibility.Visible;
            Hint.Text = Mode.SelectedIndex switch {
                1 => "请先启动本机的 OpenAI 兼容服务。下次连接后，可在对话的模型菜单里选择这些本机模型。不会向它发送 API 密钥。",
                2 => "使用支持 Chat Completions 的 HTTPS 服务。首个名称作为默认模型。使用时，提问和选中的上下文会发送给该服务。",
                _ => "保留原工作区的模型服务。未配置服务时，导入资料、检索原文与本地摘录也可以离线使用。"
                    + (previous == null ? "" : " 保存此选项会清除客户端单独保存的模型设置。"),
            };
            bool reuse = previous != null && previous.Local == local;
            Address.Text = reuse ? previous.Endpoint : local ? "http://127.0.0.1:8080/v1" : "https://";
            Names.Text = reuse ? string.Join(Environment.NewLine, previous.Models) : "";
            ApiKey.Clear();
            SecretHint.Text = reuse
                ? "地址不变时，留空可沿用已保存的密钥。更换服务地址后需要重新填写。"
                : "密钥使用当前 Windows 账号加密保存，不会显示给浏览器。";
        }

        private void Save(object sender, RoutedEventArgs e)
        {
            Warning.Text = "";
            try
            {
                var profile = Mode.SelectedIndex == 0 ? null :
                    ModelProfile.Create(Mode.SelectedIndex == 1, Address.Text, Names.Text, ApiKey.Password, previous);
                ModelProfile.Save(folder, profile);
                ApiKey.Clear();
                DialogResult = true;
            }
            catch (ArgumentException ex) { Warning.Text = ex.Message; }
            catch (Exception)
            {
                Warning.Text = "无法保存模型设置。请检查个人目录的写入权限，再重试。";
            }
        }
    }
}
