using Eve.Application.Schema;

namespace Eve.Infrastructure.Schema;

/// <summary>用独占文件句柄实现的单实例锁。</summary>
/// <remarks>
/// <para>
/// 用 `FileShare.None` 打开锁文件：Windows 上第二个进程会拿到 IOException，
/// 这是内核级的互斥，不依赖「先读文件看有没有」那种有竞态的做法。
/// </para>
/// <para>
/// **进程崩溃后锁会自动释放**（操作系统回收文件句柄），不需要手动清理，
/// 也不会出现「上次崩溃了这次打不开」的死锁 —— 那正是不用 PID 文件的理由。
/// </para>
/// </remarks>
public sealed class FileSingleInstanceLock : ISingleInstanceLock
{
    private readonly string _path;
    private FileStream? _stream;
    private bool _acquired;

    /// <summary>创建锁。</summary>
    /// <param name="dataRoot">数据根目录（锁文件放在这里）。</param>
    public FileSingleInstanceLock(string dataRoot)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(dataRoot);
        _path = Path.Combine(dataRoot, "eve-merchant.lock");
    }

    /// <inheritdoc />
    public string LockPath => _path;

    /// <inheritdoc />
    public bool TryAcquire()
    {
        if (_acquired)
        {
            return true;
        }

        try
        {
            var directory = Path.GetDirectoryName(_path);
            if (!string.IsNullOrEmpty(directory))
            {
                Directory.CreateDirectory(directory);
            }

            _stream = new FileStream(
                _path,
                FileMode.OpenOrCreate,
                FileAccess.ReadWrite,
                FileShare.None,
                bufferSize: 1,
                FileOptions.DeleteOnClose);

            _acquired = true;
            return true;
        }
        catch (IOException)
        {
            // 文件被另一个进程独占 —— 已有实例在跑。
            return false;
        }
        catch (UnauthorizedAccessException)
        {
            // 没权限建锁文件：宁可放行也不要把程序锁死，
            // 因为拿不到锁不代表数据一定冲突（比如只读介质上的配置问题）。
            return true;
        }
    }

    /// <inheritdoc />
    public void Dispose()
    {
        _stream?.Dispose();
        _stream = null;
        _acquired = false;
    }
}
