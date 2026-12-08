using Eve.Application.Queries;
using Eve.Domain.Analytics;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>历史行情的 SQLite 查询。</summary>
/// <remarks>
/// <para>
/// **用 ORDER BY date ASC 取出再取尾部**：先按日期降序取 N 行再反转也能得到升序，
/// 但那样 SQL 的语义是「最近 N 天」而返回也得再处理一遍；
/// 直接用子查询取最近 N 天、外层再升序排，一条语句说清意图。
/// </para>
/// <para>
/// 371 万行的表上，(type_id, region_id, date) 是主键，这个查询走索引，实测毫秒级。
/// </para>
/// </remarks>
public sealed class SqlitePriceHistoryQuery : IPriceHistoryQuery
{
    private const string Sql =
        "SELECT average, volume, order_count FROM (" +
        "  SELECT date, average, volume, order_count FROM mkt.price_history " +
        "  WHERE type_id = $type AND region_id = $region " +
        "  ORDER BY date DESC LIMIT $days" +
        ") ORDER BY date ASC";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqlitePriceHistoryQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<PriceHistoryPoint> ListRecent(int typeId, int regionId, int days = 30)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
        using var command = scope.CreateCommand(Sql);
        command.Parameters.AddWithValue("$type", typeId);
        command.Parameters.AddWithValue("$region", regionId);
        command.Parameters.AddWithValue("$days", Math.Max(2, days));

        var points = new List<PriceHistoryPoint>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            points.Add(new PriceHistoryPoint(
                reader.IsDBNull(0) ? null : reader.GetDouble(0),
                reader.IsDBNull(1) ? 0 : reader.GetInt64(1),
                reader.IsDBNull(2) ? 0 : reader.GetInt64(2)));
        }

        return points;
    }
}
