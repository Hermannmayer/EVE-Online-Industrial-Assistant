using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Domain.Analytics;
using Eve.Domain.Market;
using Eve.Infrastructure.Ai.Tools;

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

    /// <summary>创建来源。</summary>
    /// <param name="inventory">库存查询。</param>
    /// <param name="prices">行情查询。</param>
    /// <param name="items">物品查询（取分类与名称）。</param>
    public AnalyticsToolSource(
        IInventoryQuery inventory,
        IMarketPriceQuery prices,
        IItemQuery items)
    {
        ArgumentNullException.ThrowIfNull(inventory);
        ArgumentNullException.ThrowIfNull(prices);
        ArgumentNullException.ThrowIfNull(items);
        _inventory = inventory;
        _prices = prices;
        _items = items;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build() =>
    [
        new ToolSpec(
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
            ["user.db.inventory_items", "mkt.market_prices", "ref.item"]),
    ];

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
