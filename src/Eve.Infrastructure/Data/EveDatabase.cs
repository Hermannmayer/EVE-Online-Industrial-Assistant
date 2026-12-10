using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Data;

/// <summary>
/// 多库连接工厂。**设计要点：主连接是一个空的内存库，四个真实库全部 ATTACH。**
/// </summary>
/// <remarks>
/// <para>
/// 为什么不用「把某个真实库当主库」（v1 的做法）：SQLite 里主库的 schema 名恒为 <c>main</c>，
/// 被 ATTACH 的库才用自己的别名。于是 v1 出现了一类隐蔽缺陷——同一段 SQL 写 <c>user.xxx</c>，
/// 在「user 是主库」的连接上会报 <c>no such table</c>，在「user 是被 ATTACH 的库」的连接上却正常。
/// v1 的 <c>services/plan_decompose.py</c> 就带着这个地雷：它写 <c>user.user_blueprints</c>，
/// 而调用方 <c>services/bom_expander.py</c> 恰恰是用 <c>connect("user", "bp", "ref")</c>
/// 把 user 当主库连的。
/// </para>
/// <para>
/// 用内存库当主库后，四个库**全部**以别名出现，<c>ref.</c> / <c>mkt.</c> / <c>user.</c> / <c>bp.</c>
/// 在任何调用上都成立，与「谁先打开」无关。
/// 注意不能用「把主库再 ATTACH 一次同名别名」来达到同样效果——自挂载在读上是通的，
/// 但跨 <c>main</c> 与别名的同一个文件做事务会立刻 <c>database is locked</c>。
/// </para>
/// <para>
/// 连接按线程复用：同一线程内相同（读/写模式、辅助库集合）配置只打开一次。
/// **调用方不要 Dispose 拿到的连接**，它归工厂所有。
/// </para>
/// </remarks>
public sealed class EveDatabase : IDisposable
{
    private readonly EveDatabasePaths _paths;
    private readonly ThreadLocal<Dictionary<string, SqliteConnection>> _cache = new(() => new Dictionary<string, SqliteConnection>(StringComparer.Ordinal));
    private readonly object _disposeGate = new();
    private bool _disposed;

    /// <summary>创建连接工厂。</summary>
    /// <param name="paths">四个库的物理路径。</param>
    public EveDatabase(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);
        _paths = paths;
    }

    /// <summary>获取一个可写连接作用域，只挂载实际要用的库。</summary>
    /// <param name="primary">调用方主要打交道的库（用于诊断与缓存键，不影响 SQL 写法）。</param>
    /// <param name="attach">额外需要挂载的库。</param>
    /// <returns>连接作用域。</returns>
    /// <remarks>副作用：首次调用会打开内存主库、ATTACH 各真实库、写 PRAGMA。</remarks>
    public EveConnectionScope Acquire(DatabaseAlias primary, params DatabaseAlias[] attach)
    {
        ObjectDisposedException.ThrowIf(_disposed, this);

        var connection = GetOrCreate(primary, attach, readOnly: false);

        // 提交后让按线程缓存的只读连接失效：它们持有旧快照，
        // 不失效会让「写完再读」读到旧数据（下线成功但表格还显示待下线）。
        return new EveConnectionScope(connection, primary, readOnly: false, ReleaseThreadConnections);
    }

    /// <summary>获取一个只读连接作用域；所有库都以 <c>mode=ro</c> 挂载，写入会被 SQLite 拒绝。</summary>
    /// <param name="primary">调用方主要打交道的库。</param>
    /// <param name="attach">额外需要挂载的库。</param>
    /// <returns>只读连接作用域。</returns>
    /// <remarks>副作用：首次调用会打开内存主库并 ATTACH 各真实库。</remarks>
    public EveConnectionScope AcquireReadOnly(DatabaseAlias primary, params DatabaseAlias[] attach)
    {
        ObjectDisposedException.ThrowIf(_disposed, this);

        var connection = GetOrCreate(primary, attach, readOnly: true);
        return new EveConnectionScope(connection, primary, readOnly: true);
    }

    /// <summary>关闭当前线程持有的连接。**只应在线程退出前调用**。</summary>
    /// <remarks>副作用：释放连接资源。</remarks>
    public void ReleaseThreadConnections()
    {
        if (!_cache.IsValueCreated)
        {
            return;
        }

        foreach (var connection in _cache.Value!.Values)
        {
            connection.Dispose();
        }

        _cache.Value.Clear();
    }

    /// <inheritdoc />
    public void Dispose()
    {
        lock (_disposeGate)
        {
            if (_disposed)
            {
                return;
            }

            _disposed = true;
        }

        if (_cache.IsValueCreated)
        {
            foreach (var connection in _cache.Value!.Values)
            {
                connection.Dispose();
            }
        }

        _cache.Dispose();
    }

    private SqliteConnection GetOrCreate(DatabaseAlias primary, DatabaseAlias[] attach, bool readOnly)
    {
        var aliases = new[] { primary }.Concat(attach).Distinct().ToArray();
        var key = CacheKey(aliases, readOnly);
        var cache = _cache.Value!;

        if (cache.TryGetValue(key, out var cached))
        {
            return cached;
        }

        var builder = new SqliteConnectionStringBuilder
        {
            // 内存主库：它本身不存数据，只为给四个真实库一个统一的 ATTACH 容器。
            //
            // **不要设 Mode = SqliteOpenMode.Memory**：那个标志会让整条连接进入
            // 内存模式，连 ATTACH 进来的文件库也被当成空内存库（实测：ATTACH 成功、
            // 但 PRAGMA database_list 的 file 列为空、查表报 no such table）。
            // 用 SQLite 原生的 ":memory:" 数据源即可，ATTACH 的文件库正常打开。
            DataSource = ":memory:",
            // 桌面应用不需要连接池：连接本来就按线程复用。
            Pooling = false,
        };

        var connection = new SqliteConnection(builder.ToString());
        connection.Open();

        ApplyConnectionPragmas(connection);
        foreach (var alias in aliases.OrderBy(alias => alias))
        {
            Attach(connection, alias);
        }

        if (readOnly)
        {
            EnableQueryOnly(connection);
        }

        cache[key] = connection;
        return connection;
    }

    /// <summary>缓存键：挂载的库集合（排序）+ 读写模式。</summary>
    private static string CacheKey(DatabaseAlias[] aliases, bool readOnly)
    {
        var names = aliases.OrderBy(alias => alias).Select(EveDatabasePaths.SchemaName);
        return $"{string.Join(',', names)}:{(readOnly ? "ro" : "rw")}";
    }

    /// <summary>
    /// 连接级 PRAGMA。cache_size / busy_timeout / foreign_keys 都是连接级的，只需设一次。
    /// </summary>
    /// <remarks>
    /// 与 v1 的差异：v1 给用户库 4MB 缓存、其余 8MB（因为每条连接只管一个库）；
    /// 本设计里一条连接挂四个库，缓存无法按库分配，统一取 8MB。
    /// <c>foreign_keys</c> 在 v1 只对用户库开，这里连接级开启——只有写操作才触发外键检查，
    /// 而只有用户库会被写，行为等价。
    /// </remarks>
    private static void ApplyConnectionPragmas(SqliteConnection connection)
    {
        using var command = connection.CreateCommand();
        command.CommandText = "PRAGMA cache_size=-8000; PRAGMA busy_timeout=30000; PRAGMA foreign_keys=ON;";
        command.ExecuteNonQuery();
    }

    /// <summary>把一个库 ATTACH 到连接上。</summary>
    /// <param name="connection">已打开的连接。</param>
    /// <param name="alias">库别名，同时作为 SQL 里的 schema 名。</param>
    /// <remarks>副作用：ATTACH 数据库并把它的日志模式设为 WAL。</remarks>
    private void Attach(SqliteConnection connection, DatabaseAlias alias)
    {
        var schema = EveDatabasePaths.SchemaName(alias);
        var path = ToAttachPath(_paths.For(alias));

        using var command = connection.CreateCommand();

        // ATTACH 不支持参数绑定，路径只能拼进 SQL —— 必须按 SQLite 单引号字面量规则转义，
        // 否则路径里的单引号会把整条语句变成注入点。
        command.CommandText = $"ATTACH DATABASE '{EscapeLiteral(path)}' AS {schema}";
        command.ExecuteNonQuery();

        // 每个 ATTACH 进来的库有独立的日志模式，必须按 schema 逐个设置。
        using var journal = connection.CreateCommand();
        journal.CommandText = $"PRAGMA {schema}.journal_mode=WAL;";
        journal.ExecuteNonQuery();
    }

    /// <summary>把整条连接切到只读：此后任何写入都会被 SQLite 拒绝。</summary>
    /// <param name="connection">已打开并完成 ATTACH 的连接。</param>
    /// <remarks>
    /// 为什么用 <c>query_only</c> 而不是 ATTACH 时的 <c>?mode=ro</c> URI：
    /// URI 文件名需要连接带 <c>SQLITE_OPEN_URI</c> 标志，而 Microsoft.Data.Sqlite 的
    /// 连接串没有对应开关，ATTACH 会把它当成普通文件名（实测报
    /// <c>unable to open database: ...?mode=ro</c>）。
    /// <c>query_only</c> 是 SQLite 官方为此提供的开关，实测写入报
    /// <c>SQLITE_READONLY</c>、读取正常，且对 ATTACH 进来的所有 schema 一并生效。
    /// </remarks>
    private static void EnableQueryOnly(SqliteConnection connection)
    {
        using var command = connection.CreateCommand();
        command.CommandText = "PRAGMA query_only=ON;";
        command.ExecuteNonQuery();
    }

    /// <summary>把 Windows 反斜杠转成正斜杠，SQLite 在两种平台都能识别。</summary>
    private static string ToAttachPath(string path) => path.Replace('\\', '/');

    /// <summary>按 SQLite 字面量规则转义单引号（'' 表示一个 '）。</summary>
    private static string EscapeLiteral(string value) => value.Replace("'", "''", StringComparison.Ordinal);
}
