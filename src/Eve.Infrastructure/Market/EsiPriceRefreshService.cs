using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Market;

/// <summary>从 ESI 拉基础价格并写库。</summary>
/// <remarks>
/// <para>
/// **只写 <c>adjusted_price</c>，绝不写 buy_price / sell_price**。
/// </para>
/// <para>
/// `/markets/prices/` 给的是三个**不同概念**的数字，把它们混进盘口列就是数据污染：
/// </para>
/// <list type="bullet">
/// <item><description><c>average_price</c> 是**成交均价**，不是买价。写进 buy_price 会让
/// 「买价」这一列变成历史均值，而买价应当是当前最高买单价。</description></item>
/// <item><description><c>adjusted_price</c> 是 CCP 用于工业作业成本（EIV）的**估值**，
/// 不是可成交卖价，且约 45% 为 0。</description></item>
/// <item><description>真正的买/卖价只能来自**区域订单簿**（`/markets/{region}/orders/`），
/// 那是另一条链，本服务不负责。</description></item>
/// </list>
/// <para>
/// **这一条是踩过坑才写死的**：第一版把 average_price 写进 buy_price、
/// adjusted_price 写进 sell_price，结果 20,224 行 Jita 数据里出现 **4,895 行卖价低于买价**
/// （物理上不可能），且 8,477 行 sell_price 与 adjusted_price 完全相同。
/// 而 12-01 那批（v1 遗留的订单簿数据）倒挂为 **0** —— 对比之下污染非常明显。
/// </para>
/// <para>
/// 写 adjusted_price 本身是有价值的：EIV（工业作业成本）与安装费都要用它，
/// 而这一列此前从未被更新过。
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
                // 拿不到就明确返回全 0，不写半份数据。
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

            // adjusted 为 0 表示 CCP 没有给这个物品估值 —— **不写**，
            // 而不是写 0 把已有的估值抹掉。EIV 会因此归零，安装费也算不出来。
            if (adjusted <= 0)
            {
                skipped++;
                continue;
            }

            adjustedCount++;

            // 行不存在时就地插一行（buy/sell 留 NULL 表示「还没有订单簿数据」），
            // 存在时**只更新 adjusted_price**，一个盘口列都不碰。
            using var command = scope.CreateCommand(Sql);
            command.Transaction = transaction;
            command.Parameters.AddWithValue("$type", typeId);
            command.Parameters.AddWithValue("$region", regionId);
            command.Parameters.AddWithValue("$adj", adjusted);

            command.ExecuteNonQuery();
            updated++;
        }

        transaction.Commit();

        return new PriceRefreshResult(updated, adjustedCount, 0, skipped);
    }

    /// <summary>只更新 adjusted_price。</summary>
    /// <remarks>
    /// **ON CONFLICT 的 SET 里刻意只有两个列**：多写一个 buy_price 或 sell_price
    /// 就会把订单簿拉来的真实盘口覆盖成估值，那正是第一版的错误。
    /// </remarks>
    private const string Sql =
        "INSERT INTO mkt.market_prices (type_id, region_id, adjusted_price, fetch_time)" +
        " VALUES ($type, $region, $adj, datetime('now'))" +
        " ON CONFLICT(type_id, region_id) DO UPDATE SET" +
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
