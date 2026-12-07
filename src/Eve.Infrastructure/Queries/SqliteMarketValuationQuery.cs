using Eve.Application.Queries;
using Eve.Domain.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>市场估值的 SQLite 实现。**只读**。</summary>
/// <remarks>
/// 卖价可信度直接调 <see cref="MarketDepth.SellPriceReliable"/>，
/// 不在这里重写判据 —— 那条口径（卖侧够厚、或相对买侧够比例）有实测证据支撑，
/// 抄第二份就等于埋一颗「两处判得不一样」的雷。
/// </remarks>
public sealed class SqliteMarketValuationQuery : IMarketValuationQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteMarketValuationQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyDictionary<int, MarketValuation> GetValuations(
        IEnumerable<int> typeIds,
        int regionId)
    {
        ArgumentNullException.ThrowIfNull(typeIds);

        var ids = typeIds.Distinct().ToArray();
        var result = new Dictionary<int, MarketValuation>();
        if (ids.Length == 0)
        {
            return result;
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);

        // 列名照 market_prices 的**实际**结构：buy_price / sell_price / buy_volume / sell_volume。
        // 这张表没有 average_price / max_price / min_price（别照邻表推断）。
        using var command = scope.CreateCommand(
            "SELECT type_id, sell_price, buy_price, sell_volume, buy_volume " +
            "FROM mkt.market_prices " +
            "WHERE region_id = $region AND type_id IN (" +
            string.Join(", ", Enumerable.Range(0, ids.Length).Select(i => "$t" + i)) + ")");
        command.Parameters.AddWithValue("$region", regionId);
        for (var i = 0; i < ids.Length; i++)
        {
            command.Parameters.AddWithValue("$t" + i, ids[i]);
        }

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var typeId = reader.GetInt32(0);

            // 0 折算成 null：库里 0 表示「没有这一侧的挂单」，
            // 当真值传进去会把「无买盘」误判成「买价 0」。
            var snapshot = new MarketSnapshot(
                SellPrice: reader.IsDBNull(1) ? null : PositiveOrNull(reader.GetDouble(1)),
                BuyPrice: reader.IsDBNull(2) ? null : PositiveOrNull(reader.GetDouble(2)),
                SellVolume: reader.IsDBNull(3) ? null : reader.GetDouble(3),
                BuyVolume: reader.IsDBNull(4) ? null : reader.GetDouble(4));

            result[typeId] = new MarketValuation(
                typeId, snapshot, MarketDepth.SellPriceReliable(snapshot));
        }

        return result;
    }

    /// <summary>把库里的 0 折算成 null（0 表示「这一侧没有挂单」，不是「价格为 0」）。</summary>
    /// <param name="value">库里的原始值。</param>
    /// <returns>大于 0 时返回原值，否则 null。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    private static double? PositiveOrNull(double value) => value > 0 ? value : null;
}
