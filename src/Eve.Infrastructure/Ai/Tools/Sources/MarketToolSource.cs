using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Domain.Analytics;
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
    private readonly IPriceHistoryQuery? _history;
    private readonly IMarketChainQuery? _chain;

    /// <summary>创建来源。</summary>
    /// <param name="prices">行情查询。</param>
    /// <param name="items">物品查询（取中文名）。</param>
    /// <param name="history">历史行情查询；null 表示趋势分析工具不可用。</param>
    public MarketToolSource(
        IMarketPriceQuery prices,
        IItemQuery items,
        IPriceHistoryQuery? history = null,
        IMarketChainQuery? chain = null)
    {
        _chain = chain;
        ArgumentNullException.ThrowIfNull(prices);
        ArgumentNullException.ThrowIfNull(items);
        _prices = prices;
        _items = items;
        _history = history;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build()
    {
        var specs = BaseSpecs();

        // 趋势分析依赖历史行情；没有它时不注册 —— 注册一个只会返回
        // 「历史不足 3 天」的工具，会让模型以为这个物品真的没数据。
        if (_history is not null)
        {
            specs.Add(AnalyzeSpec());
        }

        if (_chain is not null)
        {
            specs.Add(ChainSpec());
        }

        return specs;
    }

    /// <summary>传导链的规格。</summary>
    private ToolSpec ChainSpec() => new(
        "market.chain",
        "BOM 成本传导链：逐级材料的用量、成本占比、30/90/180 天涨跌，以及「未跟涨度」。用户问「原料涨了没」「现在做还来得及吗」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["depth"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1, ["maximum"] = 4 },
                ["region_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            },
            ["required"] = new JsonArray("type_id"),
        },
        args => Chain(args),
        120,
        ["bp.blueprint_materials", "mkt.price_history", "ref.item"]);

    /// <summary>传导链。</summary>
    private object Chain(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var depth = args.TryGetValue("depth", out var depthRaw) && depthRaw is not null
            ? (int)ToLong(depthRaw)
            : 2;
        var regionId = args.TryGetValue("region_id", out var regionRaw) && regionRaw is not null
            ? (int)ToLong(regionRaw)
            : DefaultRegionId;

        var rows = _chain!.Build(typeId, depth, regionId);

        if (rows.Count == 0)
        {
            return new
            {
                type_id = typeId,
                name = ResolveName(typeId),
                note = "这个物品没有可展开的配方（可能本身就是原材料）",
                rows = new List<object>(),
            };
        }

        return new
        {
            type_id = typeId,
            name = ResolveName(typeId),
            depth,
            region_id = regionId,
            // 解释未跟涨度的含义：模型不懂它就会照着念数字而不给结论。
            not_caught_up_note = "正值 = 父项涨得比原料多（原料还没跟上，现在做来得及）；"
                + "负值 = 原料涨得比父项多（利润在被挤压）",
            rows = rows.Select(row => new
            {
                level = row.Level,
                parent_type_id = row.ParentTypeId,
                type_id = row.TypeId,
                name = row.Name,
                quantity = row.Quantity,
                price = row.Price,
                cost_share = row.CostShare,
                change_30 = row.Change30,
                change_90 = row.Change90,
                change_180 = row.Change180,
                not_caught_up = row.NotCaughtUp,
                occurs = row.Occurs,
            }).Cast<object>().ToList(),
        };
    }

    private List<ToolSpec> BaseSpecs() =>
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

    /// <summary>趋势分析的规格（需要历史行情）。</summary>
    private ToolSpec AnalyzeSpec() => new(
        "market.analyze",
        "把逐日行情压成趋势 / 波动 / 流动性 / 竞争度四组结论。用户问「这个在涨还是跌」「流动性好不好」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["region_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["days"] = new JsonObject { ["type"] = "integer", ["minimum"] = 3, ["maximum"] = 365 },
            },
            ["required"] = new JsonArray("type_id"),
        },
        args => Analyze(args),
        ToolSpec.DefaultMaxRows,
        ["mkt.price_history", "mkt.market_prices"]);

    /// <summary>趋势分析。</summary>
    private object Analyze(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var regionId = args.TryGetValue("region_id", out var raw) && raw is not null
            ? (int)ToLong(raw)
            : DefaultRegionId;
        var days = args.TryGetValue("days", out var daysRaw) && daysRaw is not null
            ? (int)ToLong(daysRaw)
            : 30;

        // 历史点必须升序（查询层已保证）。降序会让斜率反号，而且不报错。
        var points = _history!.ListRecent(typeId, regionId, days);

        // 竞争度需要当前挂单量，领域层会在有值时算「挂单是日成交的几倍」。
        var quote = _prices.Find(typeId, regionId);
        var orderVolume = quote is null ? (double?)null : quote.SellVolume;

        var analysis = MarketAnalyzer.Analyze(points, orderVolume, days);

        if (!analysis.Ok)
        {
            return new
            {
                type_id = typeId,
                name = ResolveName(typeId),
                ok = false,
                // 明确说「数据不够」而不是给一个看起来正常的横盘结论。
                reason = analysis.Reason,
                points = analysis.Points,
                requested_days = days,
            };
        }

        return new
        {
            type_id = typeId,
            name = ResolveName(typeId),
            ok = true,
            points = analysis.Points,
            price = new
            {
                last = analysis.LastPrice,
                average = analysis.AveragePrice,
                change_percent = analysis.ChangePercent,
            },
            trend = new
            {
                label = analysis.TrendLabel,
                slope_percent_per_day = analysis.SlopePercentPerDay,
            },
            volatility = new
            {
                percent = analysis.VolatilityPercent,
                label = analysis.VolatilityLabel,
            },
            liquidity = new
            {
                avg_volume = analysis.AverageVolume,
                label = analysis.LiquidityLabel,
            },
            competition = analysis.Competition,
            verdict = analysis.Verdict,
        };
    }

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
