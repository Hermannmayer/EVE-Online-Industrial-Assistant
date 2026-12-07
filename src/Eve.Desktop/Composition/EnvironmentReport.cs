using System.Globalization;
using System.Runtime.InteropServices;
using Eve.Infrastructure;

namespace Eve.Desktop.Composition;

/// <summary>启动时生成的环境自检文本，用于确认这套工具链真的在跑。</summary>
internal static class EnvironmentReport
{
    public static IReadOnlyList<string> Build(AppPaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);

        var avalonia = typeof(Avalonia.Application).Assembly.GetName().Version;

        return
        [
            $"运行时：{RuntimeInformation.FrameworkDescription}",
            $"进程架构：{RuntimeInformation.ProcessArchitecture}",
            $"操作系统：{RuntimeInformation.OSDescription.Trim()}",
            $"Avalonia：{avalonia}",
            $"构建配置：{BuildConfiguration()}",
            $"启动时间：{DateTimeOffset.Now.ToString("yyyy-MM-dd HH:mm:ss zzz", CultureInfo.InvariantCulture)}",
            $"数据目录：{paths.DataRoot}",
            $"日志目录：{paths.LogsDirectory}",
            $"主题：EVE 夜航 · 深色（Fluent2 基底 + 自有语义 token）",
        ];
    }

    private static string BuildConfiguration()
    {
#if DEBUG
        return "Debug";
#else
        return "Release";
#endif
    }
}
