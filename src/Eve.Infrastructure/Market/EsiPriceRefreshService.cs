using System.Net;
using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Market;
using Eve.Domain.Market;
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

    /// <summary>进度回调（可选）。</summary>
    /// <remarks>
    /// 419 页要跑几分钟，没有进度时无法区分「还在跑」与「卡住了」。
    /// 我为此浪费过一整轮排查，所以留出这个口子。
    /// </remarks>
    public Action<string>? Progress { get; set; }

    /// <summary>订单页的并发数（照 v1 的 <c>Semaphore(8)</c>）。</summary>
    /// <remarks>
    /// v1 实测：419 页串行要十几分钟，并发 8 只要 2-3 分钟。
    /// 与「全局限流 20 req/s」不冲突 —— 并发 8 只是同时在飞的请求数。
    /// </remarks>
    private const int OrderBookConcurrency = 8;

    /// <summary>单页最多重试几次（照 v1 的 retries=3）。</summary>
    private const int OrderBookRetries = 3;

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

    /// <inheritdoc />
    public async Task<OrderBookRefreshResult> RefreshOrderBookAsync(
        int regionId = 10000002,
        CancellationToken cancellationToken = default)
    {
        try
        {
            // ① 先探第一页拿总页数（ESI 把 X-Pages 放在响应头）。
            var first = await GetOrderPageAsync(regionId, 1, cancellationToken).ConfigureAwait(false);
            if (first.Orders is null)
            {
                return new OrderBookRefreshResult(0, 0, 0, first.Error ?? "拉取订单簿失败");
            }

            var all = new List<JsonObject>(first.Orders.OfType<JsonObject>());
            var pages = 1;
            var failed = false;

            // ② **并发拉其余页**，口径照 v1 的 _fetch_order_pages_detailed：
            //    信号量 8 控制并发、分批 gather、任意页失败就标记 incomplete。
            //
            // **不是串行**：v1 实测 419 页串行要十几分钟，并发 8 只要 2-3 分钟。
            // 我上一版写成串行，还在注释里编了「ESI 有速率限制所以串行更稳」的理由 ——
            // 那是错的：v1 全局限流 20 req/s 的同时用并发 8，两个约束并不冲突。
            using var gate = new SemaphoreSlim(OrderBookConcurrency, OrderBookConcurrency);

            var remaining = Enumerable.Range(2, Math.Max(0, first.Pages - 1)).ToList();

            for (var i = 0; i < remaining.Count; i += OrderBookConcurrency)
            {
                var batch = remaining.Skip(i).Take(OrderBookConcurrency).ToList();

                // 每 50 页打一次进度（419 页要跑几分钟，没有进度就无法区分「在跑」与「卡住」）。
                if (Progress is not null && pages % 50 == 0)
                {
                    Progress($"{pages}/{first.Pages} 页");
                }

                var tasks = batch.Select(async page =>
                {
                    await gate.WaitAsync(cancellationToken).ConfigureAwait(false);
                    try
                    {
                        return (Page: page, Result: await GetOrderPageAsync(regionId, page, cancellationToken).ConfigureAwait(false));
                    }
                    finally
                    {
                        gate.Release();
                    }
                });

                foreach (var (page, result) in await Task.WhenAll(tasks).ConfigureAwait(false))
                {
                    if (result.Orders is null)
                    {
                        failed = true;
                        continue;
                    }

                    all.AddRange(result.Orders.OfType<JsonObject>());
                    pages++;
                }
            }

            // **任意一页失败就不写库**：写一半订单簿会算出「看起来正常」的错误深度价，
            // 比完全没有数据更危险（v1 的 complete_regions 就是同一个理由）。
            if (failed)
            {
                return new OrderBookRefreshResult(
                    pages,
                    all.Count,
                    0,
                    "部分页面拉取失败，已放弃写入以免产生不完整的盘口数据，请重试");
            }

            // ③ 按物品聚合买卖两侧的挂单档位。
            var buyLevels = new Dictionary<int, List<(double Price, long Volume)>>();
            var sellLevels = new Dictionary<int, List<(double Price, long Volume)>>();

            foreach (var order in all)
            {
                if (!TryInt(order["type_id"], out var typeId)
                    || !TryDouble(order["price"], out var price) || price <= 0
                    || !TryDouble(order["volume_remain"], out var volume) || volume <= 0)
                {
                    continue;
                }

                var isBuy = order["is_buy_order"] is JsonValue flag
                    && flag.TryGetValue<bool>(out var buyFlag) && buyFlag;

                var bucket = isBuy ? buyLevels : sellLevels;
                if (!bucket.TryGetValue(typeId, out var levels))
                {
                    levels = [];
                    bucket[typeId] = levels;
                }

                levels.Add((price, (long)volume));
            }

            // ④ 用领域层深度价算最终买卖价（MarketDepth 已与 v1 对拍 942 项 0 差异）。
            var items = 0;
            using var scope = _database.Acquire(DatabaseAlias.Market);
            using var transaction = scope.Connection.BeginTransaction();

            foreach (var typeId in buyLevels.Keys.Union(sellLevels.Keys))
            {
                buyLevels.TryGetValue(typeId, out var bl);
                sellLevels.TryGetValue(typeId, out var sl);

                var buy = bl is null ? null : MarketDepth.DepthPrice(bl, BookSide.Buy);
                var sell = sl is null ? null : MarketDepth.DepthPrice(sl, BookSide.Sell);

                // 两侧都没算出价就跳过，不写半行。
                if (buy is null && sell is null)
                {
                    continue;
                }

                using var command = scope.CreateCommand(OrderBookSql);
                command.Transaction = transaction;
                command.Parameters.AddWithValue("$type", typeId);
                command.Parameters.AddWithValue("$region", regionId);
                command.Parameters.AddWithValue("$buy", (object?)buy ?? DBNull.Value);
                command.Parameters.AddWithValue("$sell", (object?)sell ?? DBNull.Value);
                command.Parameters.AddWithValue("$bv", bl?.Sum(x => x.Volume) ?? 0L);
                command.Parameters.AddWithValue("$sv", sl?.Sum(x => x.Volume) ?? 0L);

                command.ExecuteNonQuery();
                items++;
            }

            transaction.Commit();

            return new OrderBookRefreshResult(pages, all.Count, items, null);
        }
        catch (HttpRequestException ex)
        {
            return new OrderBookRefreshResult(0, 0, 0, "网络错误：" + ex.Message);
        }
        catch (TaskCanceledException)
        {
            return new OrderBookRefreshResult(0, 0, 0, "超时或被取消");
        }
        catch (JsonException ex)
        {
            return new OrderBookRefreshResult(0, 0, 0, "响应解析失败：" + ex.Message);
        }
    }

    /// <summary>拉一页订单，**失败按 v1 的口径重试**。</summary>
    /// <remarks>
    /// <para>
    /// 口径照 v1 的 <c>services/client.py</c>：
    /// </para>
    /// <list type="bullet">
    /// <item><description>最多重试 3 次（v1 的 <c>retries=3</c>）</description></item>
    /// <item><description>指数退避 1s → 2s → 4s（v1 的 <c>wait_exponential(min=1, max=5)</c>）</description></item>
    /// <item><description>429 先按 <c>Retry-After</c> 等；超过 300s 时不傻等，直接判失败</description></item>
    /// </list>
    /// <para>
    /// **为什么必须重试**：419 页里有 1 页失败就会整批放弃（不写不完整的盘口），
    /// 没有重试时几乎必然失败 —— 实测 470 秒白跑一次。
    /// </para>
    /// </remarks>
    private async Task<(JsonArray? Orders, int Pages, string? Error)> GetOrderPageAsync(
        int regionId,
        int page,
        CancellationToken cancellationToken)
    {
        var url = $"https://esi.evetech.net/latest/markets/{regionId}/orders/"
            + $"?datasource=tranquility&order_type=all&page={page}";

        string? lastError = null;

        for (var attempt = 1; attempt <= OrderBookRetries; attempt++)
        {
            try
            {
                using var response = await _http.GetAsync(url, cancellationToken).ConfigureAwait(false);

                if (response.StatusCode == HttpStatusCode.TooManyRequests)
                {
                    // v1 的口径：优先 Retry-After，上限 900s，**超过 300s 不等**（那会卡死整批）。
                    var waitSeconds = 30;
                    if (response.Headers.RetryAfter?.Delta is { } delta)
                    {
                        waitSeconds = (int)Math.Clamp(delta.TotalSeconds, 1, 900);
                    }

                    if (waitSeconds > 300)
                    {
                        return (null, 0, $"被限流且要求等待 {waitSeconds}s（>300s 不阻塞）");
                    }

                    lastError = $"429 限流，等待 {waitSeconds}s";
                    await Task.Delay(TimeSpan.FromSeconds(waitSeconds), cancellationToken).ConfigureAwait(false);
                    continue;
                }

                if (!response.IsSuccessStatusCode)
                {
                    lastError = $"HTTP {(int)response.StatusCode}";

                    // 4xx（除 429）重试无用 —— 与 AI 客户端那条同样的判断。
                    if ((int)response.StatusCode is >= 400 and < 500)
                    {
                        return (null, 0, lastError);
                    }
                }
                else
                {
                    var pages = 1;
                    if (response.Headers.TryGetValues("X-Pages", out var values))
                    {
                        var raw = values.FirstOrDefault();
                        if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed))
                        {
                            pages = parsed;
                        }
                    }

                    var text = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
                    return (JsonNode.Parse(text) as JsonArray, pages, null);
                }
            }
            catch (HttpRequestException ex)
            {
                lastError = "网络：" + ex.Message;
            }
            catch (TaskCanceledException) when (!cancellationToken.IsCancellationRequested)
            {
                lastError = "超时";
            }

            if (attempt < OrderBookRetries)
            {
                // 指数退避 1s → 2s → 4s，与 v1 的 wait_exponential 同口径。
                await Task.Delay(TimeSpan.FromSeconds(1 << (attempt - 1)), cancellationToken).ConfigureAwait(false);
            }
        }

        return (null, 0, $"重试 {OrderBookRetries} 次仍失败：{lastError}");
    }

    /// <summary>订单簿写入：**只写盘口列**，不动 adjusted_price。</summary>
    /// <remarks>
    /// 与 <see cref="RefreshAsync"/> 分工：那个只写 adjusted_price（工业估值），
    /// 这个只写 buy_price / sell_price / 成交量（真实盘口）。两者互不覆盖。
    /// </remarks>
    private const string OrderBookSql =
        "INSERT INTO mkt.market_prices" +
        " (type_id, region_id, buy_price, sell_price, buy_volume, sell_volume, fetch_time)" +
        " VALUES ($type, $region, $buy, $sell, $bv, $sv, datetime('now'))" +
        " ON CONFLICT(type_id, region_id) DO UPDATE SET" +
        "  buy_price = excluded.buy_price," +
        "  sell_price = excluded.sell_price," +
        "  buy_volume = excluded.buy_volume," +
        "  sell_volume = excluded.sell_volume," +
        "  fetch_time = excluded.fetch_time";
}
