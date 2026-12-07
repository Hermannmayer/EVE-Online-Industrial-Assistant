using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Domain.Market;
using Eve.Infrastructure.Ai.Tools;

namespace Eve.Infrastructure.Ai.Tools.Sources;

/// <summary>市场行情类工具。</summary>
/// <remarks>
/// <para>
/// **缺价一律表达成 null，绝不用 0 冒充**：0 在 EVE 里是合法价格（理论上），
/// 而在本程序里它意味着「没数据」。用 0 冒充会让模型算出「成本 0、利润 100%」这种结论，
/// 用户照着买就亏了。这条口径与 <see cref="IMarketPriceQuery"/> 的契约一致。
/// </para>
/// </remarks>
public sealed class MarketToolSource : IAiToolSource
{
    /// <summary>吉他（The Forge）。</summary>
    public const int DefaultRegionId = 10000002;

    private readonly IMarketPriceQuery _prices;
    private readonly IItemQuery _items;

    /// <summary>创建来源。</summary>
    /// <param name="prices">行情查询。</param>
    /// <param name="items">物品查询（取中文名）。</param>
    public MarketToolSource(IMarketPriceQuery prices, IItemQuery items)
    {
        ArgumentNullException.ThrowIfNull(prices);
        ArgumentNullException.ThrowIfNull(items);
        _prices = prices;
        _items = items;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build() =>
    [
        new ToolSpec(
            "market.price",
            "某物品在指定星域的买价 / 卖价 / 买卖挂单量与快照时间。用户问「这个值多少钱」时用。",
            TypeAndRegionParams(),
            args => Price(args),
            ToolSpec.DefaultMaxRows,
            ["mkt.market_prices"]),

        new ToolSpec(
            "market.advice",
            "单个物品「挂单还是直接吃单」的判定，含 verdict 与理由。",
            TypeAndRegionParams(),
            args => Advice(args),
            ToolSpec.DefaultMaxRows,
            ["mkt.market_prices", "mkt.price_history"]),
    ];

    private static JsonObject TypeAndRegionParams() => new()
    {
        ["type"] = "object",
        ["properties"] = new JsonObject
        {
            ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            ["region_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
        },
        ["required"] = new JsonArray("type_id"),
    };

    /// <summary>取行情。</summary>
    private object Price(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var regionId = args.TryGetValue("region_id", out var raw) && raw is not null
            ? (int)ToLong(raw)
            : DefaultRegionId;

        var row = _prices.Find(typeId, regionId);
        if (row is null)
        {
            // 空列表而不是 null：模型看到 [] 会懂「没这个物品的行情」，
            // 看到 null 常会当成调用出错然后重试。
            return new List<object>();
        }

        var name = ResolveName(typeId);

        return new List<object>
        {
            new
            {
                type_id = typeId,
                name,
                buy_price = row.BuyPrice,
                sell_price = row.SellPrice,
                buy_volume = row.BuyVolume,
                sell_volume = row.SellVolume,
                // 卖价可信度要带给模型：不可信的卖价（挂单太少）会让「吃单」建议不准。
                sell_price_reliable = row.SellPriceReliable,
                fetch_time = row.FetchTime.ToString("yyyy-MM-dd HH:mm:ss", System.Globalization.CultureInfo.InvariantCulture),
            },
        };
    }

    /// <summary>给出「挂单还是吃单」的判定。</summary>
    private object Advice(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var regionId = args.TryGetValue("region_id", out var raw) && raw is not null
            ? (int)ToLong(raw)
            : DefaultRegionId;

        var row = _prices.Find(typeId, regionId);
        var name = ResolveName(typeId);

        if (row is null)
        {
            return new
            {
                type_id = typeId,
                name,
                verdict = "no_data",
                reason = $"没有 {typeId} 在星域 {regionId} 的行情数据",
            };
        }

        // 直接复用领域层的可信度判据，不另写一套阈值 ——
        // 两套阈值意味着界面说「不可信」而 AI 说「可信」，那是最难解释的分歧。
        var reliable = MarketDepth.SellPriceReliable(
            new MarketSnapshot(row.SellPrice, row.BuyPrice, row.SellVolume, row.BuyVolume));

        var (verdict, reason) = reliable switch
        {
            false => ("avoid_thin",
                $"卖单只有 {row.SellVolume} 份，价格不可信；挂单风险大，建议先看历史成交量"),
            true when row.SellVolume >= 10 && row.BuyVolume > 0 => ("two_sided",
                $"双边都有量（卖 {row.SellVolume} / 买 {row.BuyVolume}），挂单等成交"),
            true when row.SellVolume >= 10 => ("take_orders",
                $"卖单充足（{row.SellVolume} 份）且买方稀薄，直接吃单更快成交"),
            _ => ("no_data", "买卖挂单量都不足，无法给出可靠建议"),
        };

        return new
        {
            type_id = typeId,
            name,
            verdict,
            reason,
            sell_price = row.SellPrice,
            buy_price = row.BuyPrice,
            sell_volume = row.SellVolume,
            buy_volume = row.BuyVolume,
            sell_price_reliable = reliable,
        };
    }

    /// <summary>取中文名，回落英文名，再回落 id。**空串要当没有**：库里空名很常见。</summary>
    /// <param name="typeId">类型 id。</param>
    /// <returns>显示名。</returns>
    /// <remarks>纯函数（除查询外无副作用）。</remarks>
    private string ResolveName(int typeId)
    {
        var item = _items.Find(typeId);
        if (item is null)
        {
            return typeId.ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        // NULLIF(zh_name,'') 的口径：空串与 null 都要回落到下一级。
        if (!string.IsNullOrWhiteSpace(item.ZhName))
        {
            return item.ZhName;
        }

        return string.IsNullOrWhiteSpace(item.EnName)
            ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
            : item.EnName;
    }

    private static long ToLong(object? value) => value switch
    {
        long l => l,
        int i => i,
        double d => (long)d,
        _ => 0,
    };
}
