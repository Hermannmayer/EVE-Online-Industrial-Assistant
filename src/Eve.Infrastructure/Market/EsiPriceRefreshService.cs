using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Market;

/// <summary>从 ESI 拉基础价格并写库。</summary>
/// <remarks>
/// <para>
/// 这是 v2 第一个**写** mkt 库的业务代码。mkt 是只读库，
/// 写它需要在架构测试的例外表里登记（与 HistoryRetention 同性质）。
/// </para>
/// <para>
/// 只写 market_prices，不碰订单簿：订单簿是另一条链（orders），
/// 而这一条的目标是让「界面上的数字不再过期」，不是做完整的市场抓取。
/// </para>
/// </remarks>
public sealed class EsiPriceRefreshService : IPriceRefreshService
{
    /// <summary>ESI 基址。</summary>
    private const string PricesUrl = "https://esi.evetech.net/latest/markets/prices/?datasource=tranquility";

    private readonly HttpClient _http;
    private readonly EveDatabase _database;

    /// <summary>创建服务。</summary>
    /// <param name="http">HTTP 客户端。</param>
    /// <param name="database">连接工厂。</param>
    public EsiPriceRefreshService(HttpClient http, EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(database);
        _http = http;
        _database = database;
    }

    /// <inheritdoc />
    public async Task<PriceRefreshResult> RefreshAsync(
        int regionId = 10000002,
        CancellationToken cancellationToken = default)
    {
        JsonArray? payload;
        try
        {
            using var response = await _http.GetAsync(PricesUrl, cancellationToken).ConfigureAwait(false);
            if (!response.IsSuccessStatusCode)
            {
                // 拿不到就明确返回全 0，不写半份数据 —— 写一半会让部分物品更新、
                // 部分陈旧，而用户看不出来哪些是新的。
                return new PriceRefreshResult(0, 0, 0, 0);
            }

            var text = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
            payload = JsonNode.Parse(text) as JsonArray;
        }
        catch (HttpRequestException)
        {
            return new PriceRefreshResult(0, 0, 0, 0);
        }
        catch (TaskCanceledException)
        {
            return new PriceRefreshResult(0, 0, 0, 0);
        }
        catch (JsonException)
        {
            return new PriceRefreshResult(0, 0, 0, 0);
        }

        if (payload is null)
        {
            return new PriceRefreshResult(0, 0, 0, 0);
        }

        var updated = 0;
        var adjustedCount = 0;
        var fallbackCount = 0;
        var skipped = 0;

        using var scope = _database.Acquire(DatabaseAlias.Market);
        using var transaction = scope.Connection.BeginTransaction();

        foreach (var node in payload)
        {
            if (node is not JsonObject item || !TryInt(item["type_id"], out var typeId))
            {
                continue;
            }

            var adjusted = TryDouble(item["adjusted_price"], out var a) ? a : 0.0;
            var average = TryDouble(item["average_price"], out var v) ? v : (double?)null;

            // **绝不把 0 写进 sell_price**：0 在本程序里意味着「没有数据」，
            // 用 0 冒充会让下游把「有价」判成「无价」，估值直接归零。
            var sell = adjusted > 0 ? adjusted : average;

            if (adjusted > 0)
            {
                adjustedCount++;
            }
            else if (average is > 0)
            {
                fallbackCount++;
            }
            else
            {
                // 两侧都没有有效价 —— 跳过整条，不去污染已有的行。
                skipped++;
                continue;
            }

            using var command = scope.CreateCommand(Sql);
            command.Transaction = transaction;
            command.Parameters.AddWithValue("$type", typeId);
            command.Parameters.AddWithValue("$region", regionId);
            command.Parameters.AddWithValue("$buy", (object?)average ?? DBNull.Value);
            command.Parameters.AddWithValue("$sell", sell ?? (object)DBNull.Value);
            command.Parameters.AddWithValue("$adj", adjusted);

            command.ExecuteNonQuery();
            updated++;
        }

        transaction.Commit();

        return new PriceRefreshResult(updated, adjustedCount, fallbackCount, skipped);
    }

    /// <summary>写一行价格。</summary>
    /// <remarks>
    /// **不覆盖已有成交量**：`/markets/prices/` 不提供盘口量，
    /// 用 0 覆盖会把「有量」变成「无量」，直接影响 sell_price 可信度判定。
    /// 所以 upsert 时只更新三个价格列与时间，量列保持原值。
    /// </remarks>
    private const string Sql =
        "INSERT INTO mkt.market_prices" +
        " (type_id, region_id, buy_price, sell_price, adjusted_price, fetch_time)" +
        " VALUES ($type, $region, $buy, $sell, $adj, datetime('now'))" +
        " ON CONFLICT(type_id, region_id) DO UPDATE SET" +
        "  buy_price = excluded.buy_price," +
        "  sell_price = excluded.sell_price," +
        "  adjusted_price = excluded.adjusted_price," +
        "  fetch_time = excluded.fetch_time";

    private static bool TryInt(JsonNode? node, out int value)
    {
        value = 0;
        return node is not null
            && int.TryParse(node.ToJsonString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }

    private static bool TryDouble(JsonNode? node, out double value)
    {
        value = 0;
        return node is not null
            && double.TryParse(node.ToJsonString(), NumberStyles.Float, CultureInfo.InvariantCulture, out value);
    }
}
