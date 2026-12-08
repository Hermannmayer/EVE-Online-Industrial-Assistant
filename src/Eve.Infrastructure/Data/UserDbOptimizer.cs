using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Data;

/// <summary>用户库的启动期优化（索引）。</summary>
/// <remarks>
/// <para>
/// **user.db 是唯一可写的库，所以索引可以在这里加**；ref / mkt / bp 三个只读库不行。
/// 必须直连 user.db 文件：EveDatabase 是「内存主库 + ATTACH」架构，
/// 而 SQLite 的 `CREATE INDEX` 不支持 schema 前缀（`ON user.x` 语法错误，
/// 不带前缀又会解析到内存主库报 no such table）。
/// </para>
/// <para>
/// **索引不是越多越好，每加一个都要有实测依据**。下面是两个索引的取舍记录：
/// </para>
/// <list type="bullet">
/// <item><description>
/// <b>idx_user_bp_type 保留</b>：`user_blueprints` 1,368 行，
/// StartableQuery 的 GROUP BY blueprint_type_id 路径实测 0.295 → 0.224ms（省 25%），
/// 且省掉了 USE TEMP B-TREE。
/// **注意**：它不能加速蓝图库的 ListAll —— 那条 SQL 对 user_blueprints 是全表扫，
/// 没有 blueprint_type_id 的过滤或排序。实测 2.46 vs 2.47ms，属噪声。
/// </description></item>
/// <item><description>
/// <b>idx_inv_hangar 已移除</b>：`inventory_items` 只有 149 行，
/// 全表扫比走索引更便宜。实测 SELECT 无差别（0.011ms），
/// 而资产同步的 DELETE by hangar **反而慢了 0.017ms**（维护索引的成本）。
/// 读收益为零、写有成本 —— 等库存到几万行再加不迟。
/// </description></item>
/// </list>
/// <para>
/// 这些数字来自 perf-verify 的实测（每项 20 次取中位数 + EXPLAIN QUERY PLAN 交叉验证）。
/// **原先注释里「省掉首次 ListAll 那 55ms」的归因是错的**：
/// EXPLAIN 显示那个 AUTOMATIC PARTIAL COVERING INDEX 建在 bp.blueprint_products 上
/// （join 侧），不是 user_blueprints，本索引消除不了它。
/// </para>
/// </remarks>
public static class UserDbOptimizer
{
    /// <summary>需要的索引。</summary>
    /// <remarks>只放**有实测收益**的项，理由见类型注释。</remarks>
    private static readonly string[] Statements =
    [
        // 可开工反查的 GROUP BY 路径实测省 25%。
        "CREATE INDEX IF NOT EXISTS idx_user_bp_type ON user_blueprints(blueprint_type_id)",
    ];

    /// <summary>要清掉的历史索引。</summary>
    /// <remarks>
    /// 留在这里而不是直接忘掉：老版本已经把这些索引建进用户库里了，
    /// 不显式删掉它们会一直拖慢写入。
    /// </remarks>
    private static readonly string[] Obsolete =
    [
        // 149 行的表上净负收益（见类型注释），已证伪。
        "DROP INDEX IF EXISTS idx_inv_hangar",
    ];

    /// <summary>确保索引与目标状态一致。</summary>
    /// <param name="userDatabasePath">user.db 的文件路径。</param>
    /// <returns>成功执行的语句数。</returns>
    /// <remarks>
    /// 副作用：写 user 库的结构（建需要的索引、删已证伪的索引）。
    /// **单条失败不影响其余**：一个索引建不上（比如表被用户删了）不该连带另一个也不建。
    /// 失败不抛异常 —— 索引只影响查询速度，不影响正确性。
    /// </remarks>
    public static int EnsureIndexes(string userDatabasePath)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(userDatabasePath);

        if (!File.Exists(userDatabasePath))
        {
            return 0;
        }

        var executed = 0;

        using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = userDatabasePath,
            Mode = SqliteOpenMode.ReadWrite,
        }.ToString());

        connection.Open();

        foreach (var sql in Statements.Concat(Obsolete))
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
                // 表不存在（用户拿了个不完整的库）或介质只读 —— 单条跳过。
            }
        }

        return executed;
    }
}
