using System;
using System.Diagnostics;
using System.Threading;
using System.Windows;
using System.Windows.Threading;

namespace AgentDemo
{
    internal static class Program
    {
        [STAThread]
        public static int Main(string[] args)
        {
            try
            {
                var workspace = Workspace.Load(AppDomain.CurrentDomain.BaseDirectory);
                string command = args.Length == 1 ? args[0] : "";
                using (var instance = new Instance(workspace.Id))
                {
                    if (!instance.First) return instance.Activate(command) ? 0 : 1;
                    if (command == "--quit") return 0;
                    var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
                    var window = new MainWindow(workspace, command == "--web");
                    app.MainWindow = window;
                    instance.Listen(app.Dispatcher, window.ActivateCommand);
                    app.SessionEnding += (_, __) => window.EndSession();
                    return app.Run(window);
                }
            }
            catch (Exception ex)
            {
                Debug.WriteLine(ex.GetType().Name);
                MessageBox.Show("无法打开 AgentDemo。请检查安装目录与 desktop.json，或重新运行安装程序。"
                    + "\n重新安装会保留个人资料。", "AgentDemo", MessageBoxButton.OK, MessageBoxImage.Warning);
                return 1;
            }
        }
    }

    internal sealed class Instance : IDisposable
    {
        private readonly Mutex mutex;
        private readonly EventWaitHandle[] signals = new EventWaitHandle[3];
        private readonly RegisteredWaitHandle[] waits = new RegisteredWaitHandle[3];
        private static readonly string[] Commands = { "", "--web", "--quit" };
        internal bool First { get; }

        internal Instance(string id)
        {
            var name = @"Local\AgentDemo." + id;
            for (int i = 0; i < signals.Length; i++)
                signals[i] = new EventWaitHandle(false, EventResetMode.AutoReset, name + "." + i);
            mutex = new Mutex(true, name, out bool created);
            First = created;
        }

        internal void Listen(Dispatcher dispatcher, Action<string> action)
        {
            for (int i = 0; i < signals.Length; i++)
            {
                string command = Commands[i];
                waits[i] = ThreadPool.RegisterWaitForSingleObject(signals[i], (_, __) =>
                    dispatcher.BeginInvoke(new Action(() => action(command))), null, -1, false);
            }
        }

        internal bool Activate(string command) => signals[Math.Max(0, Array.IndexOf(Commands, command))].Set();

        public void Dispose()
        {
            foreach (var wait in waits) wait?.Unregister(null);
            foreach (var signal in signals) signal.Dispose();
            if (First) mutex.ReleaseMutex();
            mutex.Dispose();
        }
    }
}
