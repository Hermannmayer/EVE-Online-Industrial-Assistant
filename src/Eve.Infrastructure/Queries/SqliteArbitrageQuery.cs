using Eve.Application.Queries;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>跨星域套利扫描的 SQLite 实现。</summary>
/// <remarks>
/// <para>
/// 一条 SQL 完成两表自连接：<c>src</c> 是买入星域、<c>dst</c> 是卖出星域。
/// 毛利 = dst.buy_price − src.sell_price。
/// </para>
/// <para>
/// **过滤条件一条都不能少**：两侧价格都要 > 0（0 表示缺数据）、
/// 两侧挂单量都要 > 0（没量的价拿不到）、毛利要 > 0（亏本不算机会）。
/// 少任何一个都会让用户看到「有利润但根本做不到」的假机会。
/// </para>
/// </remarks>
public sealed class SqliteArbitrageQuery : IArbitrageQuery
{
    private const string Sql =
        "SELECT s.type_id, it.zh_name, it.en_name, " +
        "       s.sell_price, d.buy_price, s.sell_volume, d.buy_volume " +
        "FROM mkt.market_prices s " +
        "JOIN mkt.market_prices d ON d.type_id = s.type_id AND d.region_id = $sellRegion " +
        "LEFT JOIN ref.item it ON it.type_id = s.type_id " +
        "WHERE s.region_id = $buyRegion " +
        "  AND s.sell_price > 0 AND d.buy_price > 0 " +
        "  AND s.sell_volume > 0 AND d.buy_volume > 0 " +
        "  AND d.buy_price > s.sell_price";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteArbitrageQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<ArbitrageOpportunity> Scan(
        int buyRegionId,
        int sellRegionId,
        double minMarginPercent = 5.0,
        int limit = 100)
    {
        // 同一星域自比没有套利可言，直接返回空 —— 否则会算出一堆 0 利润的行。
        if (buyRegionId == sellRegionId)
        {
            return [];
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market, DatabaseAlias.Ref);
        using var command = scope.CreateCommand(Sql);
        command.Parameters.AddWithValue("$buyRegion", buyRegionId);
        command.Parameters.AddWithValue("$sellRegion", sellRegionId);

        var results = new List<ArbitrageOpportunity>();

        using (var reader = command.ExecuteReader())
        {
            while (reader.Read())
            {
                var typeId = reader.GetInt32(0);
                var zh = reader.IsDBNull(1) ? null : reader.GetString(1);
                var en = reader.IsDBNull(2) ? null : reader.GetString(2);
                var buyPrice = reader.GetDouble(3);
                var sellPrice = reader.GetDouble(4);
                var buyVolume = reader.IsDBNull(5) ? 0 : reader.GetInt64(5);
                var sellVolume = reader.IsDBNull(6) ? 0 : reader.GetInt64(6);

                var profitPerUnit = sellPrice - buyPrice;
                if (profitPerUnit <= 0 || buyPrice <= 0)
                {
                    continue;
                }

                var marginPercent = profitPerUnit / buyPrice * 100.0;
                if (marginPercent < minMarginPercent)
                {
                    continue;
                }

                // 可交易量取两侧较小值：买得到多少、也卖得掉多少。
                var volume = Math.Min(buyVolume, sellVolume);
                if (volume <= 0)
                {
                    continue;
                }

                results.Add(new ArbitrageOpportunity(
                    typeId,
                    string.IsNullOrWhiteSpace(zh)
                        ? (string.IsNullOrWhiteSpace(en) ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture) : en)
                        : zh,
                    buyRegionId,
                    sellRegionId,
                    buyPrice,
                    sellPrice,
                    profitPerUnit,
                    marginPercent,
                    volume,
                    profitPerUnit * volume));
            }
        }

        // 按总毛利降序：用户关心「哪笔赚最多」，不是「哪笔毛利率最高」。
        // 毛利率高的往往量极小，总利润反而不值一提。
        return results
            .OrderByDescending(item => item.ProfitTotal)
            .Take(Math.Max(1, limit))
            .ToList();
    }
}
