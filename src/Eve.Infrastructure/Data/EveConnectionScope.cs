using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Data;

/// <summary>
/// 一次数据库使用的范围。离手时：可写连接提交（异常则回滚），只读连接什么都不做，
/// **连接本身不关闭** —— 它归 <see cref="EveDatabase"/> 按线程复用。
/// </summary>
public sealed class EveConnectionScope : IDisposable
{
    private readonly bool _readOnly;
    private readonly Action? _onCommitted;
    private bool _completed;

    internal EveConnectionScope(
        SqliteConnection connection,
        DatabaseAlias primary,
        bool readOnly,
        Action? onCommitted = null)
    {
        Connection = connection;
        _readOnly = readOnly;
        Primary = primary;
        _onCommitted = onCommitted;
    }

    /// <summary>已打开且完成 PRAGMA 与 ATTACH 的连接。</summary>
    public SqliteConnection Connection { get; }

    /// <summary>本次作用域的主库。</summary>
    public DatabaseAlias Primary { get; }

    /// <summary>是否为只读作用域。</summary>
    public bool IsReadOnly => _readOnly;

    /// <summary>创建一个命令。</summary>
    /// <param name="sql">SQL 文本。</param>
    /// <returns>已绑定到本连接的命令；调用方负责 Dispose。</returns>
    /// <remarks>副作用：创建 SqliteCommand 对象。</remarks>
    public SqliteCommand CreateCommand(string sql)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sql);

        var command = Connection.CreateCommand();
        command.CommandText = sql;
        return command;
    }

    /// <summary>显式提交本作用域（可写时）。</summary>
    /// <remarks>副作用：提交事务。只读作用域调用无效。</remarks>
    public void Commit()
    {
        _completed = true;
    }

    /// <inheritdoc />
    public void Dispose()
    {
        if (_readOnly)
        {
            return;
        }

        // 连接是复用的：这里只处理事务边界。异常时回滚，正常时提交。
        if (_completed)
        {
            return;
        }

        try
        {
            using var command = Connection.CreateCommand();
            command.CommandText = "COMMIT";
            command.ExecuteNonQuery();
        }
        catch (SqliteException)
        {
            // 没有活动事务时 COMMIT 会报错，这在只读查询路径上是正常情况，不是故障。
            try
            {
                using var rollback = Connection.CreateCommand();
                rollback.CommandText = "ROLLBACK";
                rollback.ExecuteNonQuery();
            }
            catch (SqliteException)
            {
                // 连回滚都没有事务可回滚：连接仍是可用的，交给下一次使用。
            }
        }
        finally
        {
            // 无论走 COMMIT 分支，还是走「命令已自行提交、这里没有活动事务」的分支，
            // 都必须让缓存里的**只读**连接失效 —— 它们按线程复用并持有旧快照。
            // 不失效的话同进程内「写完再读」会读到旧数据：刚下线的计划在表里
            // 还显示待下线，用户会以为按钮没反应。
            _onCommitted?.Invoke();
        }
    }
}
