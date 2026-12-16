using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;

namespace AgentDemo
{
    public partial class ModelWindow : Window
    {
        private readonly Workspace workspace;
        private readonly List<string> removedServices = new List<string>();
        private readonly string folder;
        private readonly bool unreadable;
        private readonly List<ModelEditor> editors = new List<ModelEditor>();
        internal bool Restart => ApplyNow.IsChecked == true;

        internal ModelWindow(Workspace config, bool owned)
        {
            workspace = config;
            folder = config.Profile;
            InitializeComponent();
            MaxHeight = SystemParameters.WorkArea.Height;
            MaxWidth = SystemParameters.WorkArea.Width;
            ModelProfile previous = null;
            try { previous = ModelProfile.Read(folder); }
            catch (Exception)
            {
                unreadable = true;
                Warning.Text = "无法读取保存的模型设置。取消可保留原文件，保存将替换原设置。";
            }
            foreach (ServiceRole role in Enum.GetValues(typeof(ServiceRole)))
                if (!ModelService.Dynamic(role)) AddEditor(role, previous?.Find(role));
            if (previous != null)
                foreach (var item in previous.Added) AddEditor(item.Role, item);
            Services.SelectedIndex = 0;
            Services.SelectionChanged += (_, __) => { if (!unreadable) Warning.Text = ""; };
            ApplyNow.Visibility = owned ? Visibility.Visible : Visibility.Collapsed;
            ApplyNow.Checked += (_, __) => Timing.Text = "保存后重新连接";
            ApplyNow.Unchecked += (_, __) => Timing.Text = "下次启动工作区时生效";
            Closed += (_, __) => { foreach (var editor in editors) editor.ClearSecret(); };
        }

        private void AddChatService(object sender, RoutedEventArgs e) => Add(ServiceRole.Custom);
        private void AddMcpService(object sender, RoutedEventArgs e) => Add(ServiceRole.Remote);

        private void Add(ServiceRole role)
        {
            if (editors.Count(item => item.Role == role) >= 12)
            {
                Warning.Text = "每类最多添加 12 项。";
                return;
            }
            string prefix = role == ServiceRole.Remote ? "mcp" : "api";
            string name = Enumerable.Range(1, 24).Select(i => prefix + "-" + i)
                .First(id => editors.All(item => !id.Equals(item.ServiceId, StringComparison.OrdinalIgnoreCase)));
            AddEditor(role, null, name);
            Services.SelectedIndex = editors.Count - 1;
            var tab = (TabItem)Services.SelectedItem;
            tab.BringIntoView();
            tab.Focus();
        }

        private void AddEditor(ServiceRole role, ModelService previous, string initialId = "")
        {
            var label = new TextBlock { Text = ModelService.Label(role), FontWeight = FontWeights.SemiBold };
            var state = new TextBlock { FontSize = 12, LineHeight = 18, TextTrimming = TextTrimming.CharacterEllipsis,
                                        TextWrapping = TextWrapping.NoWrap, MaxWidth = 107 };
            var editor = new ModelEditor(workspace, role, previous, state, initialId);
            var tab = new TabItem {
                Header = new StackPanel { Children = { label, state } }, Content = editor
            };
            AutomationProperties.SetName(tab, label.Text);
            editor.Edited += () => { if (!unreadable) Warning.Text = ""; };
            editor.Deleted += () => {
                if (previous != null) removedServices.Add(previous.Options.Id);
                editor.ClearSecret();
                editors.Remove(editor);
                Services.Items.Remove(tab);
                Services.SelectedIndex = 0;
            };
            Services.Items.Add(tab);
            editors.Add(editor);
        }

        private void Cancel(object sender, RoutedEventArgs e) => DialogResult = false;

        private void Save(object sender, RoutedEventArgs e)
        {
            var entries = new List<ModelService>();
            foreach (var editor in editors)
            {
                try { entries.Add(editor.ReadSelection()); }
                catch (ArgumentException ex)
                {
                    Services.SelectedIndex = editors.IndexOf(editor);
                    Warning.Text = editor.Label + " · " + ex.Message;
                    return;
                }
            }
            var removed = editors.Where(item => item.RemovesOverride).Select(item => item.Label)
                .Concat(removedServices).ToArray();
            if (unreadable || removed.Length > 0)
            {
                string warning = unreadable ? "无法读取的旧设置会被替换。" :
                    "将清除客户端保存的" + string.Join("、", removed) + "设置。";
                if (MessageBox.Show(this, warning + "工作区配置文件会保留。要继续吗？", "保存模型设置",
                    MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes)
                    return;
            }
            try
            {
                ModelProfile.Save(folder, new ModelProfile(entries.ToArray()));
                DialogResult = true;
            }
            catch (ArgumentException ex)
            {
                Warning.Text = ex.Message;
            }
            catch (Exception)
            {
                Warning.Text = "无法保存模型设置。请检查个人目录的写入权限，再重试。";
            }
        }
    }
}
