using System;
using System.Drawing;
using System.Windows;
using Forms = System.Windows.Forms;

namespace AgentDemo
{
    internal sealed class Tray : IDisposable
    {
        private readonly Forms.NotifyIcon icon;
        private readonly Forms.ContextMenuStrip menu;
        private readonly Forms.ToolStripItem status;
        private readonly Forms.ToolStripItem copy;
        private readonly Forms.ToolStripItem web;
        private readonly Icon logo;
        internal Tray(Action show, Action open, Action restart, Action settings, Action models, Action quit, string address)
        {
            logo = Icon.ExtractAssociatedIcon(Forms.Application.ExecutablePath);
            menu = new Forms.ContextMenuStrip { ShowImageMargin = false };
            status = menu.Items.Add("正在启动");
            status.Enabled = false;
            menu.Items.Add(new Forms.ToolStripSeparator());
            var focus = menu.Items.Add("打开 AgentDemo", null, (_, __) => show());
            focus.Font = new Font(menu.Font, System.Drawing.FontStyle.Bold);
            web = menu.Items.Add("在浏览器中打开", null, (_, __) => open());
            copy = menu.Items.Add("复制网页地址", null, (_, __) =>
            {
                try { Clipboard.SetText(address); Tip("已复制网页地址", address); }
                catch (System.Runtime.InteropServices.ExternalException) { Tip("网页地址", address); }
            });
            menu.Items.Add(new Forms.ToolStripSeparator());
            menu.Items.Add("工作区设置", null, (_, __) => settings());
            menu.Items.Add("模型设置", null, (_, __) => models());
            menu.Items.Add("重新连接", null, (_, __) => restart());
            menu.Items.Add(new Forms.ToolStripSeparator());
            menu.Items.Add("退出 AgentDemo", null, (_, __) => quit());
            icon = new Forms.NotifyIcon { Text = "AgentDemo", Icon = logo, ContextMenuStrip = menu, Visible = true };
            icon.MouseDoubleClick += (_, e) => { if (e.Button == Forms.MouseButtons.Left) show(); };
            Update("正在启动", false);
        }

        internal void Update(string title, bool ready)
        {
            status.Text = title;
            icon.Text = "AgentDemo · " + title;
            copy.Enabled = web.Enabled = ready;
        }

        internal void Tip(string title, string text) =>
            icon.ShowBalloonTip(3500, title, text, Forms.ToolTipIcon.Info);

        public void Dispose()
        {
            icon.Visible = false;
            icon.Dispose();
            menu.Dispose();
            logo.Dispose();
        }
    }
}
