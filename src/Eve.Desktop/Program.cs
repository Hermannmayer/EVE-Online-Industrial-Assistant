using System;
using Avalonia;

namespace Eve.Desktop;

internal static class Program
{
    /// <summary>进程启动参数，App 建窗时用于选择初始页面（如 --page spike）。</summary>
    public static string[] StartupArguments { get; private set; } = [];

    // Avalonia 初始化完成前不要调用任何 Avalonia 或依赖同步上下文的 API。
    [STAThread]
    public static void Main(string[] args)
    {
        StartupArguments = args;
        BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
    }

    // 可视化设计器也会调用此方法，不要删除。
    public static AppBuilder BuildAvaloniaApp()
        => AppBuilder.Configure<App>()
            .UsePlatformDetect()
            .LogToTrace();

    /// <summary>从启动参数里取 --page &lt;key&gt;，缺省返回 null（回到第一个导航项）。</summary>
    public static string? InitialPageKey()
    {
        for (var i = 0; i < StartupArguments.Length - 1; i++)
        {
            if (string.Equals(StartupArguments[i], "--page", StringComparison.OrdinalIgnoreCase))
            {
                return StartupArguments[i + 1];
            }
        }

        return null;
    }
}
