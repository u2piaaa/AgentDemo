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
        private readonly string folder;
        private readonly bool unreadable;
        private readonly List<ModelEditor> editors = new List<ModelEditor>();
        internal bool Restart => ApplyNow.IsChecked == true;

        internal ModelWindow(string folder, bool owned)
        {
            this.folder = folder;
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
            {
                var label = new TextBlock { Text = ModelService.Label(role), FontWeight = FontWeights.SemiBold };
                var state = new TextBlock { FontSize = 12, LineHeight = 18 };
                var editor = new ModelEditor(role, previous?.Find(role), state);
                var tab = new TabItem {
                    Header = new StackPanel { Children = { label, state } }, Content = editor
                };
                AutomationProperties.SetName(tab, label.Text);
                editor.Edited += () => { if (!unreadable) Warning.Text = ""; };
                Services.Items.Add(tab);
                editors.Add(editor);
            }
            Services.SelectedIndex = 0;
            Services.SelectionChanged += (_, __) => { if (!unreadable) Warning.Text = ""; };
            ApplyNow.Visibility = owned ? Visibility.Visible : Visibility.Collapsed;
            ApplyNow.Checked += (_, __) => Timing.Text = "保存后重新连接";
            ApplyNow.Unchecked += (_, __) => Timing.Text = "下次启动工作区时生效";
            Closed += (_, __) => { foreach (var editor in editors) editor.ClearSecret(); };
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
            var removed = editors.Where(item => item.RemovesOverride).Select(item => item.Label).ToArray();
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
            catch (Exception)
            {
                Warning.Text = "无法保存模型设置。请检查个人目录的写入权限，再重试。";
            }
        }
    }
}
