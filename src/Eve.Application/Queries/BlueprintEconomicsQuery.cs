namespace Eve.Application.Queries;

/// <summary>价格设置：材料与销售收入可以走不同的枢纽 / 价格类型 / 倍率。</summary>
/// <param name="MaterialHub">材料取价枢纽的区域 id。</param>
/// <param name="ProductHub">产物取价枢纽的区域 id。</param>
/// <param name="MaterialPriceType">材料价格类型：sell / buy。</param>
/// <param name="ProductPriceType">产物价格类型：sell / buy。</param>
/// <param name="MaterialMultiplier">材料价格倍率（跨区运费/溢价模拟）。</param>
/// <param name="ProductMultiplier">产物价格倍率。</param>
public sealed record PriceSettings(
    int MaterialHub,
    int ProductHub,
    string MaterialPriceType,
    string ProductPriceType,
    double MaterialMultiplier,
    double ProductMultiplier)
{
    /// <summary>默认设置：吉他卖单价，倍率 1。</summary>
    /// <remarks>吉他（10000002）是 v1 的默认枢纽，与 <c>TRADE_HUBS</c> 一致。</remarks>
    public static PriceSettings Default { get; } = new(
        MaterialHub: 10000002,
        ProductHub: 10000002,
        MaterialPriceType: "sell",
        ProductPriceType: "sell",
        MaterialMultiplier: 1.0,
        ProductMultiplier: 1.0);
}

/// <summary>蓝图的经济指标：材料成本 / 销售收入 / 利润率。</summary>
/// <param name="BlueprintTypeId">蓝图类型 ID。</param>
/// <param name="MaterialCost">材料成本；算不出（缺价）为 null。</param>
/// <param name="Revenue">销售收入；缺价为 null。</param>
/// <param name="MarginPercent">利润率（百分数）；成本或收入缺一为 null。</param>
public readonly record struct BlueprintEconomics(
    int BlueprintTypeId,
    double? MaterialCost,
    double? Revenue,
    double? MarginPercent);

/// <summary>蓝图经济指标查询。</summary>
public interface IBlueprintEconomicsQuery
{
    /// <summary>批量算蓝图的经济指标。</summary>
    /// <param name="blueprintTypeIds">要算的蓝图类型 id 集合。</param>
    /// <param name="settings">价格设置。</param>
    /// <returns>蓝图 id → 经济指标；没有材料或缺价的仍返回一条，字段为 null。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyDictionary<int, BlueprintEconomics> Compute(
        IEnumerable<int> blueprintTypeIds,
        PriceSettings settings);
}
