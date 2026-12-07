using Eve.Domain.Formulas;
using Eve.Domain.Skills;

namespace Eve.Domain.Scoring;

/// <summary>制造评分：给定蓝图、价格提供者与一组参数，算出利润、利润率、时薪与综合分。</summary>
/// <remarks>
/// <para>
/// 与 v1 <c>domain/scoring.py::calc_manufacturing_score</c> 逐字段对齐，含每个字段的
/// <c>round()</c> 位置。所有金额、时间均由 <see cref="ManufacturingFormulas"/> 与
/// <see cref="MarketFormulas"/> 计算，本类只负责组合与取整。
/// </para>
/// <para>
/// 取整一律用 .NET 默认的银行家舍入，与 Python <c>round()</c> 逐位一致。
/// </para>
/// </remarks>
public static class ScoringFormulas
{
    /// <summary>计算制造评分。</summary>
    /// <param name="parameters">全部入参（蓝图、价格源、技能、结构系数等）。</param>
    /// <returns>评分结果；<c>Materials</c> 与几个未取整原始值在任何分支都会填充。</returns>
    /// <remarks>纯函数，无副作用（价格由调用方通过 <see cref="IPriceProvider"/> 注入）。</remarks>
    public static ManufacturingScore CalcManufacturingScore(ManufacturingParameters parameters)
    {
        ArgumentNullException.ThrowIfNull(parameters);

        var recipe = parameters.Recipe;
        var prices = parameters.Prices;
        var skills = parameters.CharacterConfig?.Skills ?? EmptySkills;
        var standing = parameters.CharacterConfig?.MarketFor(parameters.SellHub) ?? MarketStanding.Empty;
        var marketData = new Dictionary<string, double>(StringComparer.Ordinal)
        {
            ["faction_standing"] = standing.FactionStanding,
            ["corp_standing"] = standing.CorpStanding,
        };

        var brokerRate = MarketFormulas.CalcBrokerRate(skills, marketData);
        var relistDiscount = MarketFormulas.CalcRelistDiscount(skills);
        var salesTaxRate = MarketFormulas.CalcSalesTaxRate(skills);

        // ── 材料成本 ────────────────────────────────────────────────────────
        var totalMaterialCost = 0.0;
        var details = new List<MaterialCostDetail>(recipe.Materials.Count);

        // EIV 两套口径各自完整，**整项**择一使用：只要有一个材料缺 adjusted_price，
        // 就全部回退到市价 EIV。混着用就不再是官方 EIV。
        var eivAdjusted = new List<(int Quantity, double Price)>(recipe.Materials.Count);
        var eivMarket = new List<(int Quantity, double Price)>(recipe.Materials.Count);
        var missingAdjusted = false;

        foreach (var material in recipe.Materials)
        {
            var wastefactor = material.Wastefactor == 0 ? FormulaConstants.DefaultWastefactor : material.Wastefactor;
            var marketPrice = (prices.GetPrice(material.TypeId, parameters.MaterialPriceType, parameters.MaterialSourceHub) ?? 0.0) * parameters.MaterialPriceMultiplier;

            var adjustedPrice = prices.GetAdjustedPrice(material.TypeId);
            if (adjustedPrice is null)
            {
                missingAdjusted = true;
                adjustedPrice = 0.0;
            }

            // 单件材料（基础量 ≤ 1）不受 ME 影响：ceil(1 × (100−ME)/100) 恒为 1，
            // 但 v1 直接取 base_qty 而不走 ceil，这里必须一致。
            int perRunQuantity;
            bool isWholeItem;
            if (material.BaseQty <= 1)
            {
                perRunQuantity = material.BaseQty;
                isWholeItem = true;
            }
            else
            {
                perRunQuantity = ManufacturingFormulas.CalcMaterialPerRun(material.BaseQty, wastefactor, parameters.BlueprintMe, parameters.StructureMaterialSaving);
                isWholeItem = false;
            }

            if (marketPrice != 0)
            {
                totalMaterialCost += perRunQuantity * marketPrice;
            }

            eivAdjusted.Add((material.BaseQty, adjustedPrice.Value));
            eivMarket.Add((material.BaseQty, marketPrice));

            details.Add(new MaterialCostDetail(
                material.Name,
                material.TypeId,
                material.BaseQty,
                perRunQuantity,
                wastefactor,
                marketPrice,
                Math.Round(marketPrice * perRunQuantity, 2),
                isWholeItem));
        }

        // ── 收入与安装费 ────────────────────────────────────────────────────
        var revenue = parameters.ProductPrice * recipe.ProdQty;
        var totalCost = totalMaterialCost;
        var sci = prices.GetSystemCostIndex(parameters.SystemId, "manufacturing", parameters.SellHub);

        var eivSource = missingAdjusted ? "market_fallback" : "adjusted";
        var eiv = ManufacturingFormulas.CalcEiv(missingAdjusted ? eivMarket : eivAdjusted);

        var structureBonusMultiplier = 1.0 + parameters.StructureBonus;
        var alphaTax = parameters.IsAlpha ? FormulaConstants.AlphaTax : 0.0;
        var fees = ManufacturingFormulas.CalcJobCostFees(
            eiv,
            sci,
            structureBonusMultiplier,
            parameters.FacilityTaxPercent / 100.0,
            FormulaConstants.SccSurcharge,
            alphaTax);

        totalCost += fees.TotalFee;

        var brokerInit = revenue * (brokerRate / 100.0);

        // 改单费：无历史挂单价时用成本价近似（假设已按成本挂单、改价到售价）。
        var unitCost = recipe.ProdQty > 0 ? totalCost / recipe.ProdQty : 0.0;
        var relistDelta = Math.Max(0.0, parameters.ProductPrice - unitCost) * recipe.ProdQty;
        var brokerRelist = MarketFormulas.CalcRelistFee(revenue, relistDelta, brokerRate, relistDiscount);
        var salesTax = revenue * (salesTaxRate / 100.0);

        totalCost += brokerInit + brokerRelist + salesTax;

        // 未取整原始值：计划级聚合必须用这些，用 round 到 2 位的展示值相乘会放大误差（v1 BL-014）。
        var feesPerRun = fees.TotalFee + brokerInit + brokerRelist + salesTax;

        totalCost += parameters.ResearchCost;
        var profit = revenue - totalCost;

        // ── 生产时间 ────────────────────────────────────────────────────────
        var industryLevel = GetSkill(skills, SkillKeys.Industry);
        var advancedIndustryLevel = GetSkill(skills, SkillKeys.AdvancedIndustry);
        var requiredLevels = parameters.BlueprintRequiredSkills
            .Select(name => GetSkill(skills, name))
            .ToArray();

        var actualTime = ManufacturingFormulas.CalcProductionTime(
            recipe.BaseTime,
            industryLevel,
            advancedIndustryLevel,
            parameters.BlueprintTe,
            parameters.StructureTimeMod,
            requiredLevels);

        var hoursPerRun = actualTime / 3600.0;
        var marginPercent = totalCost > 0 ? (profit / totalCost) * 100.0 : 0.0;

        // 个人口径「自己造一件」= (材料 + 作业费 + 研究费) ÷ 单轮产出，**剔除**卖出费用。
        var makeCostPerUnit = recipe.ProdQty > 0
            ? Math.Round((totalMaterialCost + fees.TotalFee + parameters.ResearchCost) / recipe.ProdQty, 2)
            : 0.0;

        var breakdown = new ManufacturingBreakdown(
            parameters.BlueprintMe,
            parameters.BlueprintTe,
            Math.Round(revenue, 2),
            Math.Round(totalMaterialCost, 2),
            Math.Round(brokerInit, 2),
            Math.Round(brokerRelist, 2),
            Math.Round(salesTax, 2),
            Math.Round(eiv, 2),
            eivSource,
            Math.Round(sci, 4),
            Math.Round(fees.SystemCost, 2),
            Math.Round(fees.FacilityTax, 2),
            Math.Round(fees.Scc, 2),
            Math.Round(fees.AlphaTax, 2),
            Math.Round(fees.TotalFee, 2),
            Math.Round(parameters.StructureBonus, 4),
            Math.Round(parameters.StructureTimeMod, 4),
            Math.Round(parameters.StructureMaterialSaving, 4),
            Math.Round(parameters.FacilityTaxPercent, 2),
            Math.Round(brokerRate, 3),
            Math.Round(salesTaxRate, 3),
            Math.Round(relistDiscount, 1),
            Math.Round(parameters.ResearchCost, 2));

        ManufacturingScore Finish(ManufacturingBreakdown finalBreakdown, double score, double iskPerHour) => new(
            Score: score,
            ProfitPerRun: Math.Round(profit, 2),
            MarginPercent: Math.Round(marginPercent, 2),
            IskPerHour: iskPerHour,
            CostPerUnit: recipe.ProdQty > 0 ? Math.Round(totalCost / recipe.ProdQty, 2) : double.NaN,
            MakeCostPerUnit: makeCostPerUnit,
            OutputQuantity: recipe.ProdQty,
            RevenuePerUnit: Math.Round(parameters.ProductPrice, 2),
            HoursPerRun: Math.Round(hoursPerRun, 2),
            Status: string.Empty,
            Breakdown: finalBreakdown,
            Materials: details,
            RevenuePerRun: revenue,
            FeesPerRun: feesPerRun,
            ActualTimeSeconds: actualTime);

        // ── 亏损分支：给拆解但不给评分 ──────────────────────────────────────
        if (profit <= 0)
        {
            return Finish(breakdown, 0.0, 0.0);
        }

        var volume = prices.GetVolume(recipe.ProductTypeId, "total", parameters.SellHub);
        if (volume == 0)
        {
            // v1 在这里直接返回初始 dict：score/profit/margin 等仍是 0，
            // revenue_per_unit 也**没有**被填成售价。必须保持，否则下游判空会反转。
            return new ManufacturingScore(
                Score: 0.0,
                ProfitPerRun: 0.0,
                MarginPercent: 0.0,
                IskPerHour: 0.0,
                CostPerUnit: 0.0,
                MakeCostPerUnit: 0.0,
                OutputQuantity: recipe.ProdQty,
                RevenuePerUnit: 0.0,
                HoursPerRun: 0.0,
                Status: string.Empty,
                Breakdown: ManufacturingBreakdown.Empty,
                Materials: details,
                RevenuePerRun: revenue,
                FeesPerRun: feesPerRun,
                ActualTimeSeconds: actualTime);
        }

        var profitScore = Math.Min(marginPercent * 4.0, 40.0);
        var volumeFactor = Math.Min(volume / 5_000_000.0, 1.0);
        var volumeScore = volumeFactor * 30.0;
        var iskPerHourValue = hoursPerRun > 0 ? profit / hoursPerRun : 0.0;
        var efficiencyScore = Math.Min(iskPerHourValue / 50_000_000.0 * 30.0, 30.0);
        var totalScore = profitScore + volumeScore + efficiencyScore;

        breakdown = breakdown with
        {
            ProfitScore = Math.Round(profitScore, 1),
            VolumeScore = Math.Round(volumeScore, 1),
            EfficiencyScore = Math.Round(efficiencyScore, 1),
        };

        return Finish(breakdown, Math.Round(totalScore, 1), Math.Round(iskPerHourValue, 2));
    }

    private static readonly IReadOnlyDictionary<string, int> EmptySkills = new Dictionary<string, int>(StringComparer.Ordinal);

    private static int GetSkill(IReadOnlyDictionary<string, int> skills, string name)
        => skills.TryGetValue(name, out var level) ? Math.Max(0, level) : 0;
}
