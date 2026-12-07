using System.Globalization;
using Microsoft.Extensions.Logging;

namespace Eve.Infrastructure.Logging;

/// <summary>
/// 最小可用的滚动文件日志：按天一个文件，进程内串行写入。
/// 预留结构给后续替换成正式实现（架构文档 §4.3「日志」）。
/// </summary>
public sealed class FileLoggerProvider : ILoggerProvider
{
    private readonly AppPaths _paths;
    private readonly Lock _gate = new();
    private StreamWriter? _writer;
    private DateOnly _currentDate;
    private bool _disposed;

    public FileLoggerProvider(AppPaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);
        _paths = paths;
        Directory.CreateDirectory(_paths.LogsDirectory);
    }

    public string LogFilePath { get { lock (_gate) { return Path.Combine(_paths.LogsDirectory, FileNameFor(_currentDate == default ? DateOnly.FromDateTime(DateTime.Now) : _currentDate)); } } }

    public ILogger CreateLogger(string categoryName) => new FileLogger(this, categoryName);

    internal void Write(LogLevel level, string category, string message, Exception? exception)
    {
        var now = DateTimeOffset.Now;
        var line = string.Create(
            CultureInfo.InvariantCulture,
            $"[{now:yyyy-MM-dd HH:mm:ss.fff}] [{LevelText(level)}] {category}: {message}");

        lock (_gate)
        {
            if (_disposed)
            {
                return;
            }

            var today = DateOnly.FromDateTime(now.LocalDateTime);
            if (_writer is null || today != _currentDate)
            {
                _writer?.Dispose();
                _currentDate = today;
                var path = Path.Combine(_paths.LogsDirectory, FileNameFor(today));
                _writer = new StreamWriter(new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.ReadWrite))
                {
                    AutoFlush = true,
                };
            }

            _writer.WriteLine(line);
            if (exception is not null)
            {
                _writer.WriteLine(exception.ToString());
            }
        }
    }

    public void Dispose()
    {
        lock (_gate)
        {
            if (_disposed)
            {
                return;
            }

            _disposed = true;
            _writer?.Dispose();
            _writer = null;
        }
    }

    private static string FileNameFor(DateOnly date)
        => string.Create(CultureInfo.InvariantCulture, $"eve-{date:yyyyMMdd}.log");

    private static string LevelText(LogLevel level) => level switch
    {
        LogLevel.Trace => "TRC",
        LogLevel.Debug => "DBG",
        LogLevel.Information => "INF",
        LogLevel.Warning => "WRN",
        LogLevel.Error => "ERR",
        LogLevel.Critical => "CRT",
        _ => "???",
    };

    private sealed class FileLogger(FileLoggerProvider provider, string category) : ILogger
    {
        public IDisposable? BeginScope<TState>(TState state)
            where TState : notnull
            => null;

        public bool IsEnabled(LogLevel logLevel) => logLevel != LogLevel.None;

        public void Log<TState>(
            LogLevel logLevel,
            EventId eventId,
            TState state,
            Exception? exception,
            Func<TState, Exception?, string> formatter)
        {
            if (!IsEnabled(logLevel))
            {
                return;
            }

            ArgumentNullException.ThrowIfNull(formatter);
            provider.Write(logLevel, category, formatter(state, exception), exception);
        }
    }
}
