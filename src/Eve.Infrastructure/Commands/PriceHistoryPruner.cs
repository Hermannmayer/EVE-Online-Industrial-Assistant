using Eve.Domain.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Commands;

/// <summary>历史行情裁剪。执行 <see cref="HistoryRetention.PruneAllSql"/>，即**全库**范围删除。</summary>
/// <remarks>
/// 与 v1 的区别就在这个「全库」上：v1 只裁本轮抓到的物品，
/// 于是掉出抓取列表的物品历史永远留着（BL-017）。
/// </remarks>
public sealed class PriceHistoryPruner
{
    private readonly EveDatabase _database;

    /// <summary>创建裁剪器。</summary>
    /// <param name="database">连接工厂。</param>
    public PriceHistoryPruner(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>按保留天数裁剪全库历史。</summary>
    /// <param name="now">当前时刻。</param>
    /// <param name="keepDays">保留天数；≤0 用默认 180，并夹到 [90, 730]。</param>
    /// <returns>删除的行数。</returns>
    /// <remarks>副作用：删除 mkt.price_history 中早于截止日的行。</remarks>
    public int Prune(DateTimeOffset now, int keepDays = HistoryRetention.DefaultKeepDays)
    {
        var cutoff = HistoryRetention.CutoffDateFor(now, keepDays);

        // 写 mkt 库需要可写连接；注意这里**不能**用 AcquireReadOnly。
        using var scope = _database.Acquire(DatabaseAlias.Market);
        using var command = scope.CreateCommand(HistoryRetention.PruneAllSql);
        command.Parameters.AddWithValue("$cutoff", cutoff);
        return command.ExecuteNonQuery();
    }
}
