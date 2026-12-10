using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Domain.Analytics;
using Eve.Domain.Market;
using Eve.Infrastructure.Ai.Tools;
using Eve.Infrastructure.Queries;

namespace Eve.Infrastructure.Ai.Tools.Sources;

/// <summary>资产估价与投资分析类工具。</summary>
/// <remarks>
/// <para>
/// 全部走领域层的 <see cref="AiMetrics"/>，不在这里重算：那些函数已经与 v1 对拍过
/// （8 场景 × 231 比对点 0 差异），重算必然在某些分支上不同。
/// </para>
/// <para>
/// **卖价可信度必须传下去**：不可信的卖价（挂单太少）会把估价算虚高，
/// 而用户看到的就是「我值 XX 亿」。领域层的 <c>appraise</c> 会把它单独剔出来统计，
/// 这里只要如实传 <c>reliable</c> 即可。
/// </para>
/// </remarks>
public sealed class AnalyticsToolSource : IAiToolSource
{
    private const int RegionId = 10000002;

    private readonly IInventoryQuery _inventory;
    private readonly IMarketPriceQuery _prices;
    private readonly IItemQuery _items;
    private readonly IStartableQuery? _startable;
    private readonly IBlueprintEconomicsQuery? _economics;
    private readonly Eve.Application.Settings.IAppSettingsStore? _settingsStore;
    private readonly IBlueprintLibraryQuery? _blueprints;
    private readonly IResearchCostQuery? _research;

    /// <summary>创建来源。</summary>
    /// <param name="inventory">库存查询。</param>
    /// <param name="prices">行情查询。</param>
    /// <param name="items">物品查询（取分类与名称）。</param>
    /// <param name="startable">可开工反查；null 表示该工具不可用。</param>
    public AnalyticsToolSource(
        IInventoryQuery inventory,
        IMarketPriceQuery prices,
        IItemQuery items,
        IStartableQuery? startable = null,
        IBlueprintEconomicsQuery? economics = null,
        IBlueprintLibraryQuery? blueprints = null,
        IResearchCostQuery? research = null,
        Eve.Application.Settings.IAppSettingsStore? settingsStore = null)
    {
        _economics = economics;
        _settingsStore = settingsStore;
        _blueprints = blueprints;
        _research = research;
        ArgumentNullException.ThrowIfNull(inventory);
        ArgumentNullException.ThrowIfNull(prices);
        ArgumentNullException.ThrowIfNull(items);
        _inventory = inventory;
        _prices = prices;
        _items = items;
        _startable = startable;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build()
    {
        var specs = new List<ToolSpec> { AppraiseSpec(), SummarySpec() };

        // 可开工反查依赖 IStartableQuery；没有它就不注册该工具 ——
        // 注册一个「永远返回空」的工具比不注册更糟：模型会以为「真的做不了」。
        if (_startable is not null)
        {
            specs.Add(StartableSpec());
        }

        if (_research is not null)
        {
            specs.Add(ResearchSpec());
        }

        if (_economics is not null)
        {
            specs.Add(InvestmentSpec());

            // 蓝图排行同时依赖蓝图库（拿用户拥有的蓝图）与经济学查询（算指标）——
            // 两者缺一都不注册，避免给出「0 条结果」这种误导性输出。
            if (_blueprints is not null)
            {
                specs.Add(BlueprintsSpec());
            }
        }

        return specs;
    }

    /// <summary>单物品投资建议的规格。</summary>
    private ToolSpec InvestmentSpec() => new(
        "analytics.investment",
        "单个物品的投资判定：建仓 / 持有 / 清仓，以及依据。用户问「这个能不能囤」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            },
            ["required"] = new JsonArray("type_id"),
        },
        args => Investment(args),
        ToolSpec.DefaultMaxRows,
        ["mkt.market_prices", "mkt.price_history"]);

    /// <summary>单物品投资判定。</summary>
    private object Investment(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var quote = _prices.Find(typeId, RegionId);

        // 利润率要用「卖价相对买价」算：这是「我现在挂单能赚多少」的口径。
        //
        // **单位必须是小数，不是百分数**：领域层的 ScoreInvestment 文档写明
        // 「0.15 = 15%」，内部还会再乘 100 去显示。传 2.86（本意 2.86%）会被它
        // 当成 286%，于是依据文案写成「利润率 285.7%」而界面上显示 2.86 —— 
        // 这种「同一个字段两个数」的自相矛盾比单纯算错更难发现。
        double? marginRatio = null;
        if (quote is { SellPrice: > 0, BuyPrice: > 0 })
        {
            marginRatio = (quote.SellPrice.Value - quote.BuyPrice.Value) / quote.BuyPrice.Value;
        }

        // 日成交量暂缺（需要 price_history 聚合），传 null 让领域层按「不知道」处理 ——
        // 绝不能用 0 冒充，那会让判定直接变成「卖不掉」。
        var score = AiMetrics.ScoreInvestment(
            marginRatio,
            dayVolume: null,
            orderVolume: quote?.SellVolume is { } sellVolume ? sellVolume : null);

        return new
        {
            type_id = typeId,
            name = ResolveName(typeId),
            verdict = score.Verdict,
            reasons = score.Reasons.Cast<object>().ToList(),
            sell_price = quote?.SellPrice,
            buy_price = quote?.BuyPrice,
            // 对外显示百分数：与依据文案里的「利润率 X%」是同一个口径。
            margin_percent = marginRatio is null ? (double?)null : Math.Round(marginRatio.Value * 100.0, 2),
            // 说明这一项为什么是 null：模型据此能说「没有历史成交量数据」而不是「没人买」。
            day_volume = (double?)null,
            day_volume_note = "未接入历史成交量聚合，判定不含流动性依据",
        };
    }

    /// <summary>蓝图经济性的规格。</summary>
    private ToolSpec BlueprintsSpec() => new(
        "analytics.blueprints",
        "蓝图库的经济性排行：成本、收入、利润、利润率。用户问「哪些蓝图赚钱」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["limit"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1, ["maximum"] = 200 },
                ["profitable_only"] = new JsonObject { ["type"] = "boolean" },
            },
        },
        args => Blueprints(args),
        200,
        ["user.db.user_blueprints", "bp.blueprint_materials", "mkt.market_prices"]);

    /// <summary>蓝图经济性排行。</summary>
    private object Blueprints(IReadOnlyDictionary<string, object?> args)
    {
        var limit = args.TryGetValue("limit", out var raw) && raw is not null
            ? (int)ToLong(raw)
            : 50;
        var profitableOnly = args.TryGetValue("profitable_only", out var flag)
            && flag is bool value
            && value;

        // **候选范围必须是 user_blueprints（用户拥有的蓝图），不是库存物品**。
        // 实测：库存里的 147 种物品与用户拥有的 200 张蓝图**交集为 0** ——
        // 库存里是材料，蓝图是另一套 type_id。用库存当候选集会得到空结果，
        // 而那个空结果看起来像是「没有赚钱的蓝图」，实际是候选集选错了。
        var owned = _blueprints!.ListAll();

        if (owned.Count == 0)
        {
            return new
            {
                count = 0,
                note = "还没有录入任何蓝图",
                rows = new List<object>(),
            };
        }

        // **ListAll() 的四个经济字段恒为 null** —— 它们不是在 SQL 里算的，
        // 蓝图页是在 ViewModel 里把 IBlueprintEconomicsQuery.Compute 的结果合并进去的。
        // 直接读 ListAll() 会得到「1368 张蓝图全部无成本无收入」，看起来像数据缺失。
        // 价格来源与界面同源。模型给出一套、界面给出另一套，是最伤信任的失败 ——
        // 用户会开始怀疑整个程序的计算，包括算对的那些。
        var priceSettings = _settingsStore?.Load().EffectivePriceSettings
            ?? PriceSettings.Default;

        var economics = _economics!.Compute(
            owned.Select(row => row.BlueprintTypeId).Distinct(),
            priceSettings);

        // **按蓝图 id 去重**：同一张蓝图在多个机库各有一行（本机 1368 行只有 200 种），
        // 不去重会让排行榜里同一张蓝图出现多次，看起来像「有好几张一样的」。
        var rows = owned
            .GroupBy(row => row.BlueprintTypeId)
            .Select(group => group.First())
            .Select(row => new
            {
                row.BlueprintTypeId,
                row.ProductName,
                Economics = economics.TryGetValue(row.BlueprintTypeId, out var value) ? value : default,
            })
            .Where(row => row.Economics.MaterialCost is not null
                && row.Economics.Revenue is not null
                && row.Economics.MarginPercent is not null)
            .Select(row => new
            {
                row.BlueprintTypeId,
                row.ProductName,
                MaterialCost = row.Economics.MaterialCost!.Value,
                Revenue = row.Economics.Revenue!.Value,
                Profit = row.Economics.Revenue.Value - row.Economics.MaterialCost.Value,
                MarginPercent = row.Economics.MarginPercent ?? 0.0,
            })
            .Where(row => !profitableOnly || row.Profit > 0)
            // 按利润排：用户关心「哪张最赚」，不是「哪张利润率最高」。
            .OrderByDescending(row => row.Profit)
            .Take(Math.Max(1, limit))
            .ToList();

        return new
        {
            count = rows.Count,
            // 说明范围：数字来自蓝图库的已有计算，不是这里重算的。
            scope = "用户拥有的蓝图",
            source = "IBlueprintLibraryQuery（与蓝图页同一份计算）",
            rows = rows.Select(row => new
            {
                blueprint_type_id = row.BlueprintTypeId,
                product_name = row.ProductName ?? ResolveName(row.BlueprintTypeId),
                material_cost = Math.Round(row.MaterialCost, 2),
                revenue = Math.Round(row.Revenue, 2),
                profit = Math.Round(row.Profit, 2),
                margin_percent = Math.Round(row.MarginPercent, 2),
            }).Cast<object>().ToList(),
        };
    }

    /// <summary>取名字，回落 id 字符串。</summary>
    private string ResolveName(int typeId)
    {
        var item = _items.Find(typeId);
        if (item is null)
        {
            return typeId.ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        if (!string.IsNullOrWhiteSpace(item.ZhName))
        {
            return item.ZhName;
        }

        return string.IsNullOrWhiteSpace(item.EnName)
            ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
            : item.EnName;
    }

    /// <summary>研究成本的规格。</summary>
    private ToolSpec ResearchSpec() => new(
        "research.cost",
        "物品的研究成本（拷贝或发明）。用户问「这张图研究要多少钱」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["solar_system_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            },
            ["required"] = new JsonArray("type_id"),
        },
        args => Research(args),
        ToolSpec.DefaultMaxRows,
        ["bp.blueprint_products", "bp.blueprint_materials", "bp.blueprint_activities",
         "ref.industry_system_costs", "mkt.market_prices"]);

    /// <summary>研究成本。</summary>
    private object Research(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        int? systemId = args.TryGetValue("solar_system_id", out var raw) && raw is not null
            ? (int)ToLong(raw)
            : null;

        var rows = _research!.Compute([typeId], systemId);
        var row = rows.Count > 0
            ? rows[0]
            : new ResearchCostRow(typeId, null, null, "查询没有返回结果");

        return new
        {
            type_id = typeId,
            name = ResolveName(typeId),
            // 成本口径写清楚：不同活动算的是不同的东西，不能只说「研究成本」。
            activity = row.Activity,
            activity_note = row.Activity switch
            {
                "copying" => "拷贝成本（T1 蓝图）",
                "invention" => "发明成本（T2/T3 蓝图）",
                _ => null,
            },
            cost = row.Cost,
            solar_system_id = systemId ?? SqliteResearchCostQuery.DefaultSolarSystemId,
            reason = row.Reason,
        };
    }

    /// <summary>按机库汇总的规格。</summary>
    private ToolSpec SummarySpec() => new(
        "inventory.summary",
        "按机库分别汇总资产：市值、卖价不可信额、死钱占比、成本倒挂条数、按分类占比。用户问「我每个仓值多少」「钱压在哪」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject(),
        },
        _ => Summary(),
        ToolSpec.DefaultMaxRows,
        ["user.db.inventory_items", "mkt.market_prices", "ref.item"]);

    /// <summary>按机库汇总。</summary>
    private object Summary()
    {
        var all = _inventory.ListAll();
        if (all.Count == 0)
        {
            return new { hangars = new List<object>(), note = "没有任何库存数据" };
        }

        var typeIds = all.Select(row => row.TypeId).Distinct().ToList();
        var quotes = _prices.GetMany(typeIds, RegionId).ToDictionary(row => row.TypeId);

        var hangars = all
            .GroupBy(row => row.HangarId)
            .Select(group =>
            {
                var rows = group
                    .GroupBy(row => row.TypeId)
                    .Select(byType =>
                    {
                        var typeId = byType.Key;
                        var first = byType.First();
                        quotes.TryGetValue(typeId, out var quote);

                        var reliable = quote is null
                            ? null
                            : MarketDepth.SellPriceReliable(
                                new MarketSnapshot(quote.SellPrice, quote.BuyPrice, quote.SellVolume, quote.BuyVolume));

                        return new AppraisalRow(
                            typeId,
                            string.IsNullOrWhiteSpace(first.ItemName)
                                ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
                                : first.ItemName,
                            (int)byType.Sum(row => row.Quantity),
                            UnitPrice: quote?.SellPrice,
                            Reliable: reliable,
                            Category: _items.Find(typeId)?.ZhGroupName ?? "其他",
                            CostPrice: byType.Max(row => row.CostPrice),
                            SellVolume: quote?.SellVolume);
                    })
                    .ToList();

                var result = AiMetrics.Appraise(rows);

                var hangarName = group
                    .Select(row => row.HangarName)
                    .FirstOrDefault(name => !string.IsNullOrWhiteSpace(name));

                return new
                {
                    // 与估价工具用同一个领域函数，保证「单仓」和「总账」口径一致。
                    hangar_id = group.Key,
                    // 机库名就在 InventoryRow 上（HangarName），不用另外查。
                    hangar_name = hangarName ?? $"机库 {group.Key}",
                    market_total = Math.Round(result.MarketTotal, 2),
                    unreliable_total = Math.Round(result.UnreliableTotal, 2),
                    unreliable_count = result.UnreliableCount,
                    item_count = result.ItemCount,
                    dead_money_share = Math.Round(result.DeadMoneyShare, 4),
                    cost_inversion_count = result.CostInversionCount,
                    by_category = result.ByCategory
                        .Select(share => new
                        {
                            category = share.Category,
                            count = share.Count,
                            total = Math.Round(share.Total, 2),
                        })
                        .Cast<object>()
                        .ToList(),
                };
            })
            .OrderByDescending(item => item.market_total)
            .Cast<object>()
            .ToList();

        return new { hangars };
    }

    /// <summary>可开工反查的规格。</summary>
    private ToolSpec StartableSpec() => new(
        "analytics.startable",
        "按现有库存反查能开工哪些蓝图：可做几次、缺哪些材料。用户问「我现在能做什么」「材料够不够」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["hangar_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["limit"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1, ["maximum"] = 100 },
            },
            ["required"] = new JsonArray("hangar_id"),
        },
        args => Startable(args),
        100,
        ["user.db.inventory_items", "user.db.user_blueprints", "bp.blueprint_products"]);

    /// <summary>可开工反查。</summary>
    private object Startable(IReadOnlyDictionary<string, object?> args)
    {
        var hangarId = ToLong(args["hangar_id"]);
        var limit = args.TryGetValue("limit", out var raw) && raw is not null
            ? (int)ToLong(raw)
            : 30;

        var stock = _inventory.ListAll()
            .Where(row => row.HangarId == hangarId)
            .GroupBy(row => row.TypeId)
            .ToDictionary(group => group.Key, group => group.Sum(row => row.Quantity));

        if (stock.Count == 0)
        {
            // 空库存明确说出来：模型看到 0 条会以为「都不能做」，
            // 实际可能是「这个机库本来就没东西」——两种结论差别很大。
            return new { hangar_id = hangarId, note = "该机库没有库存", rows = new List<object>() };
        }

        var rows = _startable!.FindStartable(stock, limit);

        return new
        {
            hangar_id = hangarId,
            rows = rows.Select(row => new
            {
                product_type_id = row.ProductTypeId,
                name = row.ProductName,
                blueprint_type_id = row.BlueprintTypeId,
                runs = row.Runs,
                material_count = row.Missing.Count,
                missing = row.Missing
                    .Take(12)
                    .Select(item => new { type_id = item.TypeId, shortfall = item.Shortfall })
                    .Cast<object>()
                    .ToList(),
            }).Cast<object>().ToList(),
        };
    }

    /// <summary>估价的规格。</summary>
    private ToolSpec AppraiseSpec() => new(
        "analytics.appraise",
            "库存资产估价：总市值、卖价不可信剔除额、死钱占比、成本倒挂条数、按分类的占比。用户问「我值多少钱」「钱压在哪」时用。",
            new JsonObject
            {
                ["type"] = "object",
                ["properties"] = new JsonObject
                {
                    ["hangar_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                },
            },
            args => Appraise(args),
            ToolSpec.DefaultMaxRows,
            ["user.db.inventory_items", "mkt.market_prices", "ref.item"]);

    /// <summary>库存估价。</summary>
    private object Appraise(IReadOnlyDictionary<string, object?> args)
    {
        var hangarFilter = args.TryGetValue("hangar_id", out var raw) && raw is not null
            ? ToLong(raw)
            : (long?)null;

        var stock = _inventory.ListAll()
            .Where(row => hangarFilter is null || row.HangarId == hangarFilter)
            .ToList();

        if (stock.Count == 0)
        {
            return new { item_count = 0, market_total = 0.0, note = "没有库存数据" };
        }

        var typeIds = stock.Select(row => row.TypeId).Distinct().ToList();
        var quotes = _prices.GetMany(typeIds, RegionId).ToDictionary(row => row.TypeId);

        var merged = stock
            .GroupBy(row => row.TypeId)
            .Select(group =>
            {
                var typeId = group.Key;
                var first = group.First();
                quotes.TryGetValue(typeId, out var quote);

                var reliable = quote is null
                    ? null
                    : MarketDepth.SellPriceReliable(
                        new MarketSnapshot(quote.SellPrice, quote.BuyPrice, quote.SellVolume, quote.BuyVolume));

                return new AppraisalRow(
                    typeId,
                    string.IsNullOrWhiteSpace(first.ItemName)
                        ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
                        : first.ItemName,
                    (int)group.Sum(row => row.Quantity),
                    UnitPrice: quote?.SellPrice,
                    Reliable: reliable,
                    Category: _items.Find(typeId)?.ZhGroupName ?? "其他",
                    CostPrice: group.Max(row => row.CostPrice),
                    SellVolume: quote?.SellVolume);
            })
            .ToList();

        var result = AiMetrics.Appraise(merged);

        return new
        {
            market_total = result.MarketTotal,
            unreliable_total = result.UnreliableTotal,
            unreliable_count = result.UnreliableCount,
            item_count = result.ItemCount,
            no_price_count = result.NoPriceCount,
            dead_money_total = result.DeadMoneyTotal,
            dead_money_share = Math.Round(result.DeadMoneyShare, 4),
            cost_inversion_count = result.CostInversionCount,
            by_category = result.ByCategory
                .Select(share => new { category = share.Category, count = share.Count, total = share.Total })
                .Cast<object>()
                .ToList(),
        };
    }

    private static long ToLong(object? value) => value switch
    {
        long l => l,
        int i => i,
        double d => (long)d,
        _ => 0,
    };
}
