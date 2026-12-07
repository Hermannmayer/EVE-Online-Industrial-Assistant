using System.Globalization;
using System.Text;
using Avalonia.Threading;
using Eve.Infrastructure;
using Microsoft.Extensions.Logging;

namespace Eve.Desktop.Diagnostics;

/// <summary>
/// 三类未处理异常统一写崩溃文件并记日志，杜绝静默退出（架构文档 §2 第 10 项、§4.7）。
/// 可见对话框在 P0 收尾时补：崩溃路径要先保证一定落盘。
/// </summary>
internal static class CrashReporter
{
    private static readonly Lock Gate = new();

    public static void Install(AppPaths paths, ILogger logger)
    {
        ArgumentNullException.ThrowIfNull(paths);
        ArgumentNullException.ThrowIfNull(logger);

        AppDomain.CurrentDomain.UnhandledException += (_, e) =>
            Write(paths, logger, "AppDomain.UnhandledException", e.ExceptionObject as Exception);

        TaskScheduler.UnobservedTaskException += (_, e) =>
        {
            Write(paths, logger, "TaskScheduler.UnobservedTaskException", e.Exception);
            e.SetObserved();
        };

        Dispatcher.UIThread.UnhandledException += (_, e) =>
            Write(paths, logger, "Dispatcher.UnhandledException", e.Exception);
    }

    private static void Write(AppPaths paths, ILogger logger, string source, Exception? exception)
    {
        try
        {
            Directory.CreateDirectory(paths.CrashDirectory);
            var stamp = DateTimeOffset.Now;
            var file = Path.Combine(
                paths.CrashDirectory,
                string.Create(CultureInfo.InvariantCulture, $"crash-{stamp:yyyyMMdd-HHmmss}-{Environment.ProcessId}.txt"));

            var text = new StringBuilder()
                .AppendLine(string.Create(CultureInfo.InvariantCulture, $"时间：{stamp:yyyy-MM-dd HH:mm:ss.fff zzz}"))
                .AppendLine($"来源：{source}")
                .AppendLine(string.Create(CultureInfo.InvariantCulture, $"进程：{Environment.ProcessId}"))
                .AppendLine()
                .AppendLine(exception?.ToString() ?? "(无异常对象)")
                .ToString();

            lock (Gate)
            {
                File.WriteAllText(file, text);
            }

            logger.LogCritical(exception, "未处理异常（{Source}），崩溃文件：{File}", source, file);
        }
        catch (IOException writeFailure)
        {
            logger.LogError(writeFailure, "写崩溃文件失败，来源 {Source}", source);
        }
        catch (UnauthorizedAccessException writeFailure)
        {
            logger.LogError(writeFailure, "写崩溃文件被拒绝，来源 {Source}", source);
        }
    }
}
