namespace Eve.Domain.Scoring;

/// <summary>人物配置：技能等级与各贸易枢纽的声望。</summary>
/// <param name="Skills">技能中文名 → 等级。缺失键按 0 计。</param>
/// <param name="Market">贸易枢纽小写名 → 声望。缺失枢纽按无声望处理。</param>
public sealed record CharacterConfig(
    IReadOnlyDictionary<string, int> Skills,
    IReadOnlyDictionary<string, MarketStanding> Market)
{
    /// <summary>取某个枢纽的声望；没有配置时返回空声望（等于无加成）。</summary>
    /// <param name="hub">贸易枢纽名，大小写不敏感。</param>
    /// <returns>该枢纽声望；未配置时返回 <see cref="MarketStanding.Empty" />。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public MarketStanding MarketFor(string? hub)
    {
        if (string.IsNullOrEmpty(hub))
        {
            return MarketStanding.Empty;
        }

        return Market.TryGetValue(hub.ToLowerInvariant(), out var standing) ? standing : MarketStanding.Empty;
    }
}

/// <summary>单个贸易枢纽的声望。</summary>
/// <param name="FactionStanding">势力声望。</param>
/// <param name="CorpStanding">军团声望。</param>
public readonly record struct MarketStanding(double FactionStanding, double CorpStanding)
{
    /// <summary>无声望（0/0）。</summary>
    public static MarketStanding Empty => default;
}

/// <summary>制造评分的全部入参。</summary>
/// <param name="Recipe">蓝图与材料清单。</param>
/// <param name="ProductPrice">成品单价。</param>
/// <param name="Prices">价格提供者。</param>
/// <param name="ResearchCost">已投入的研究成本（拷贝/发明），计入总成本。</param>
/// <param name="CharacterConfig">人物配置；null 表示无技能无声望。</param>
/// <param name="MaterialSourceHub">材料买入枢纽。</param>
/// <param name="SellHub">成品卖出枢纽。</param>
/// <param name="MaterialPriceType">材料取价类型（如 sell/buy）。</param>
/// <param name="BlueprintMe">蓝图材料效率等级。</param>
/// <param name="BlueprintTe">蓝图时间效率等级。</param>
/// <param name="SystemId">制造星系 ID；null 表示由价格源取默认。</param>
/// <param name="StructureBonus">结构成本加成；0 表示 NPC 无加成，负值表示折扣。</param>
/// <param name="StructureTimeMod">结构时间倍率。</param>
/// <param name="StructureMaterialSaving">结构材料减免倍率。</param>
/// <param name="FacilityTaxPercent">设施税率（百分数，如 0.25 表示 0.25%）。</param>
/// <param name="IsAlpha">是否 Alpha 克隆（需缴 Alpha 税）。</param>
/// <remarks>不可变参数包；缺失项用该类型的自然零值，语义由 <see cref="ScoringFormulas"/> 解释。</remarks>
public sealed record ManufacturingParameters(
    BlueprintRecipe Recipe,
    double ProductPrice,
    IPriceProvider Prices,
    double ResearchCost,
    CharacterConfig? CharacterConfig,
    string MaterialSourceHub,
    string SellHub,
    string MaterialPriceType,
    int BlueprintMe,
    int BlueprintTe,
    int? SystemId,
    double StructureBonus,
    double StructureTimeMod,
    double StructureMaterialSaving,
    double FacilityTaxPercent,
    bool IsAlpha)
{
    /// <summary>材料价格调整系数，默认 1.0（不调整）。</summary>
    public double MaterialPriceMultiplier { get; init; } = 1.0;

    /// <summary>蓝图所需技能名，默认空。</summary>
    public IReadOnlyList<string> BlueprintRequiredSkills { get; init; } = [];
}

/// <summary>单条材料的成本明细。</summary>
/// <param name="Name">材料名。</param>
/// <param name="TypeId">类型 ID。</param>
/// <param name="BaseQty">蓝图基础量（ME0）。</param>
/// <param name="Quantity">本轮实际用量（已计 ME 与结构减免）。</param>
/// <param name="Wastefactor">实际参与计算的浪费因子。</param>
/// <param name="UnitPrice">材料单价（已乘价格系数）。</param>
/// <param name="Subtotal">小计（已 round 2 位）。</param>
/// <param name="IsWholeItem">是否为单件材料（基础量 ≤ 1，豁免 ME）。</param>
public readonly record struct MaterialCostDetail(
    string Name,
    int TypeId,
    int BaseQty,
    int Quantity,
    int Wastefactor,
    double UnitPrice,
    double Subtotal,
    bool IsWholeItem);

/// <summary>制造评分的费用拆解，字段名与 v1 的 breakdown 键一一对应。</summary>
public readonly record struct ManufacturingBreakdown(
    int BlueprintMe,
    int BlueprintTe,
    double Revenue,
    double MaterialCost,
    double BrokerInit,
    double BrokerRelist,
    double SalesTax,
    double Eiv,
    string EivSource,
    double Sci,
    double SystemCost,
    double FacilityTax,
    double SccSurcharge,
    double AlphaTax,
    double InstallationFee,
    double StructureBonus,
    double StructureTimeMod,
    double StructureMaterialSaving,
    double FacilityTaxPercent,
    double BrokerRate,
    double SalesTaxRate,
    double RelistDiscount,
    double ResearchCost)
{
    /// <summary>利润分（0–40），只在算出评分时填充。</summary>
    public double ProfitScore { get; init; }

    /// <summary>成交量分（0–30）。</summary>
    public double VolumeScore { get; init; }

    /// <summary>效率分（0–30）。</summary>
    public double EfficiencyScore { get; init; }

    /// <summary>空拆解，用于提前返回的分支。</summary>
    public static ManufacturingBreakdown Empty => default;
}

/// <summary>制造评分结果。</summary>
/// <param name="Score">综合分（0–100）；亏损或无成交量时为 0。</param>
/// <param name="ProfitPerRun">单轮利润。</param>
/// <param name="MarginPercent">利润率（百分数）。</param>
/// <param name="IskPerHour">每小时收益。</param>
/// <param name="CostPerUnit">含市场费用的单件成本（历史口径）。</param>
/// <param name="MakeCostPerUnit">个人口径单件自制成本（料+作业费+研究费，不含卖出费用）。</param>
/// <param name="OutputQuantity">单轮产出。</param>
/// <param name="RevenuePerUnit">单件收入。</param>
/// <param name="HoursPerRun">单轮工时（已取整 2 位，仅供展示）。</param>
/// <param name="Status">状态文本；v1 恒为空串。</param>
/// <param name="Breakdown">费用拆解。</param>
/// <param name="Materials">材料明细。</param>
/// <param name="RevenuePerRun">单轮收入（未取整）。</param>
/// <param name="FeesPerRun">单轮各项费用合计（未取整）。</param>
/// <param name="ActualTimeSeconds">单轮实际秒数（未取整）；计划级聚合必须用它。</param>
public sealed record ManufacturingScore(
    double Score,
    double ProfitPerRun,
    double MarginPercent,
    double IskPerHour,
    double CostPerUnit,
    double MakeCostPerUnit,
    int OutputQuantity,
    double RevenuePerUnit,
    double HoursPerRun,
    string Status,
    ManufacturingBreakdown Breakdown,
    IReadOnlyList<MaterialCostDetail> Materials,
    double RevenuePerRun,
    double FeesPerRun,
    double ActualTimeSeconds);
