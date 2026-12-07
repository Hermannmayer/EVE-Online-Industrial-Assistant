namespace Eve.Kernel;

/// <summary>时间由外部注入，Domain 不读系统时钟（架构文档 §4.1）。</summary>
public interface IClock
{
    DateTimeOffset UtcNow { get; }
}

public sealed class SystemClock : IClock
{
    public DateTimeOffset UtcNow => DateTimeOffset.UtcNow;
}
