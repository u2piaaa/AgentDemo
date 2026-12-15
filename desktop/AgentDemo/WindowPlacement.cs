using System;
using System.IO;
using System.Web.Script.Serialization;
using System.Windows;

namespace AgentDemo
{
    internal sealed class WindowPlacement
    {
        public double Width { get; set; }
        public double Height { get; set; }
        public double X { get; set; }
        public double Y { get; set; }
        public bool Maximized { get; set; }
        public bool TrayExplained { get; set; }

        internal static WindowPlacement Restore(Window window, string profile)
        {
            var area = SystemParameters.WorkArea;
            var state = new WindowPlacement();
            try
            {
                string file = Path.Combine(profile, "window.json");
                if (File.Exists(file))
                    state = new JavaScriptSerializer().Deserialize<WindowPlacement>(File.ReadAllText(file)) ?? state;
            }
            catch (Exception) { /* Preferences can be recreated. */ }
            var bounds = new Rect(SystemParameters.VirtualScreenLeft, SystemParameters.VirtualScreenTop,
                                SystemParameters.VirtualScreenWidth, SystemParameters.VirtualScreenHeight);
            window.Width = Math.Min(window.Width, area.Width);
            window.Height = Math.Min(window.Height, area.Height);
            if (state.Width >= window.MinWidth && state.Height >= window.MinHeight
                && state.Width <= bounds.Width && state.Height <= bounds.Height
                && bounds.Contains(new Point(state.X + 50, state.Y + 12))
                && bounds.Contains(new Point(state.X + state.Width - 50, state.Y + 12)))
            {
                window.WindowStartupLocation = WindowStartupLocation.Manual;
                window.Left = state.X;
                window.Top = state.Y;
                window.Width = state.Width;
                window.Height = state.Height;
            }
            if (state.Maximized) window.WindowState = WindowState.Maximized;
            return state;
        }

        internal void Save(Window window, string profile)
        {
            try
            {
                var rect = window.RestoreBounds;
                if (rect.IsEmpty) return;
                Width = rect.Width;
                Height = rect.Height;
                X = rect.X;
                Y = rect.Y;
                if (window.WindowState != WindowState.Minimized)
                    Maximized = window.WindowState == WindowState.Maximized;
                Directory.CreateDirectory(profile);
                File.WriteAllText(Path.Combine(profile, "window.json"), new JavaScriptSerializer().Serialize(this));
            }
            catch (Exception) { /* Saving window geometry must never prevent shutdown. */ }
        }
    }
}
