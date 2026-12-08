using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Data;

/// <summary>用户库的启动期优化（索引）。</summary>
/// <remarks>
/// <para>
/// **user.db 是唯一可写的库，所以索引可以在这里加**；ref / mkt / bp 三个只读库不行
/// （架构护栏会拦，而且下次 SDE 导入会把表重建掉）。
/// </para>
/// <para>
/// **必须直连 user.db 文件，不能走 EveDatabase 的连接作用域**。
/// 原因：EveDatabase 是「内存主库 + ATTACH 各真实库」的架构，而 SQLite 的
/// `CREATE INDEX` **不支持 schema 前缀**（实测 `ON user.user_blueprints` 直接语法错误），
/// 不写前缀又会解析到内存主库（`no such table: main.user_blueprints`）。
/// 两条路都堵死，所以这里单独开一条连到文件的连接。
/// </para>
/// <para>
/// 实测依据（性能排查）：`user_blueprints` 只有主键、**零二级索引**，
/// 每查询一次 SQLite 都要现建 AUTOMATIC PARTIAL COVERING INDEX ——
/// 首次 ListAll 61.6ms，之后 6.0ms。加索引后省掉首次那 55ms。
/// </para>
/// </remarks>
public static class UserDbOptimizer
{
    /// <summary>需要的索引。</summary>
    /// <remarks>
    /// 只加**确实被查询用到**的列。每多一个索引就多一份写放大，
    /// 而 user 库的写操作（计划保存、资产同步）并不罕见。
    /// </remarks>
    private static readonly string[] Statements =
    [
        // 可开工反查与蓝图经济性都要按 blueprint_type_id 聚合/过滤。
        "CREATE INDEX IF NOT EXISTS idx_user_bp_type ON user_blueprints(blueprint_type_id)",

        // 库存按机库取，是最常见的过滤条件。
        "CREATE INDEX IF NOT EXISTS idx_inv_hangar ON inventory_items(hangar_id)",
    ];

    /// <summary>确保索引存在。</summary>
    /// <param name="userDatabasePath">user.db 的文件路径。</param>
    /// <returns>实际执行成功的语句数。</returns>
    /// <remarks>
    /// 副作用：写 user 库的结构（建索引）。
    /// **单条失败不影响其余**：一个索引建不上（比如表被用户删了）不该连带另一个也不建。
    /// 失败不抛异常 —— 索引只影响首次查询速度，不影响正确性。
    /// </remarks>
    public static int EnsureIndexes(string userDatabasePath)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(userDatabasePath);

        if (!File.Exists(userDatabasePath))
        {
            return 0;
        }

        var executed = 0;

        // 用普通的读写连接直连文件：CREATE INDEX 只能这样建。
        using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = userDatabasePath,
            Mode = SqliteOpenMode.ReadWrite,
        }.ToString());

        connection.Open();

        foreach (var sql in Statements)
        {
            try
            {
                using var command = connection.CreateCommand();
                command.CommandText = sql;
                command.ExecuteNonQuery();
                executed++;
            }
            catch (SqliteException)
            {
                // 表不存在（用户拿了个不完整的库）或介质只读 —— 单条跳过，不影响其余。
            }
        }

        return executed;
    }
}
