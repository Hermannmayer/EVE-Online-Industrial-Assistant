namespace Eve.Domain.Formulas;

/// <summary>
/// 制造计算。全部纯函数、无状态、无 IO；数值口径与 v1 `domain/formulas.py` 逐条对齐。
/// </summary>
public static class ManufacturingFormulas
{
    /// <summary>
    /// 单轮制造的材料需求量。
    /// </summary>
    /// <param name="dbQuantity">蓝图基础材料量（SDE 值，已含 ME0 浪费）。</param>
    /// <param name="meLevel">材料效率等级，超范围会被夹到 0–10。</param>
    /// <param name="structureMatSaving">结构材料减免倍率，1.0 表示无减免。</param>
    /// <param name="wastefactor">已废弃的兼容参数，**不参与计算**，保留只为对齐 v1 签名。</param>
    /// <returns>向上取整后的单轮需求量。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int CalcMaterialPerRun(int dbQuantity, int wastefactor = FormulaConstants.DefaultWastefactor, int meLevel = 0, double structureMatSaving = 1.0)
    {
        _ = wastefactor;

        meLevel = Math.Clamp(meLevel, 0, 10);
        var result = dbQuantity * (100.0 - meLevel) / 100.0 * structureMatSaving;
        return (int)Math.Ceiling(result - FormulaConstants.FpEpsilon);
    }

    /// <summary>
    /// 多轮制造的材料总需求量——**「一批要多少料」的单一定义处**。
    /// </summary>
    /// <param name="dbQuantity">蓝图基础材料量。</param>
    /// <param name="meLevel">材料效率等级，夹到 0–10。</param>
    /// <param name="runs">作业次数，小于 1 按 1 计。</param>
    /// <param name="structureMatSaving">结构材料减免倍率。</param>
    /// <param name="wastefactor">已废弃的兼容参数，不参与计算。</param>
    /// <returns>整批需求量。</returns>
    /// <remarks>
    /// 口径是**对整批取一次整**，不是逐轮取整再乘。逐轮口径会系统性多要货
    /// （基础量 22、ME10、2510 次作业时多要 502 个）。
    /// 单件材料（基础量 ≤ 1）豁免 ME，按 <c>基础量 × 作业数</c> 计——这是官方口径。
    /// </remarks>
    public static int CalcMaterialForRuns(int dbQuantity, int meLevel = 0, int runs = 1, double structureMatSaving = 1.0, int wastefactor = FormulaConstants.DefaultWastefactor)
    {
        _ = wastefactor;

        if (dbQuantity <= 0)
        {
            return 0;
        }

        var n = Math.Max(1, runs);

        // 单件材料豁免 ME：官方明确「每轮 1 单位」的料不受材料效率影响。
        if (dbQuantity <= 1)
        {
            return dbQuantity * n;
        }

        meLevel = Math.Clamp(meLevel, 0, 10);
        // dbQuantity × n 可能超出 int32（v1 的 Python int 无上限），先转 long 再算。
        var total = (long)dbQuantity * n * (100.0 - meLevel) / 100.0 * structureMatSaving;
        return (int)Math.Ceiling(total - FormulaConstants.FpEpsilon);
    }

    /// <summary>计算推定物品价值（EIV）：Σ(材料量 × adjusted 价)，ME0 无浪费状态。</summary>
    /// <param name="materials">(基础数量, adjusted 单价) 序列。</param>
    /// <returns>EIV 总和。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static double CalcEiv(IEnumerable<(int Quantity, double AdjustedPrice)> materials)
    {
        ArgumentNullException.ThrowIfNull(materials);

        var sum = 0.0;
        foreach (var (quantity, adjustedPrice) in materials)
        {
            sum += quantity * adjustedPrice;
        }

        return sum;
    }

    /// <summary>
    /// 计算制造安装费（加法结构）。
    /// </summary>
    /// <param name="eiv">推定物品价值。</param>
    /// <param name="sci">星系工业成本指数。</param>
    /// <param name="structureMult">结构成本倍率。</param>
    /// <param name="facilityTax">设施税率，默认 NPC 空间站 0.25%。</param>
    /// <param name="scc">SCC 附加费，默认 4%。</param>
    /// <param name="alphaTax">Alpha 克隆税，默认 0。</param>
    /// <returns>分项与合计，均保留两位小数。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static JobCostFees CalcJobCostFees(
        double eiv,
        double sci,
        double structureMult = 1.0,
        double facilityTax = FormulaConstants.FacilityTaxNpc,
        double scc = FormulaConstants.SccSurcharge,
        double alphaTax = 0.0)
    {
        var systemCost = eiv * sci * structureMult;
        var facility = eiv * facilityTax;
        var surcharge = eiv * scc;
        var alpha = alphaTax > 0 ? eiv * alphaTax : 0.0;

        return new JobCostFees(
            Round2(systemCost),
            Round2(facility),
            Round2(surcharge),
            Round2(alpha),
            Round2(systemCost + facility + surcharge + alpha));
    }

    /// <summary>
    /// 计算实际制造时间（秒）。
    /// </summary>
    /// <param name="baseTime">SDE 基础生产时间（秒）。</param>
    /// <param name="industrySkill">工业理论等级。</param>
    /// <param name="advIndustrySkill">高级工业理论等级。</param>
    /// <param name="teLevel">时间效率等级。</param>
    /// <param name="structureTimeMod">结构时间倍率。</param>
    /// <param name="requiredSkillLevels">蓝图所需技能等级序列；只有 dogme 属性 1982 的技能才该传进来。</param>
    /// <returns>实际生产时间（秒）；**中间量不取整**，取整由调用方在终点完成。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static double CalcProductionTime(
        int baseTime,
        int industrySkill = 0,
        int advIndustrySkill = 0,
        int teLevel = 0,
        double structureTimeMod = 1.0,
        IEnumerable<int>? requiredSkillLevels = null)
    {
        var skillMod = (1.0 - (FormulaConstants.IndustrySkillMult * Math.Max(0, industrySkill)))
            * (1.0 - (FormulaConstants.AdvIndustrySkillMult * Math.Max(0, advIndustrySkill)));

        var bpMod = 1.0;
        if (requiredSkillLevels is not null)
        {
            foreach (var level in requiredSkillLevels)
            {
                bpMod *= 1.0 - (FormulaConstants.BpSkillTimeMult * Math.Clamp(level, 0, 5));
            }
        }

        var teMod = 1.0 - (FormulaConstants.TeMultPerLevel * Math.Max(0, teLevel));
        return baseTime * skillMod * bpMod * teMod * structureTimeMod;
    }

    /// <summary>按 Python <c>round(x, 2)</c> 的语义取两位小数。</summary>
    /// <param name="value">原始值。</param>
    /// <returns>银行家舍入后的值。</returns>
    /// <remarks>
    /// **必须用 .NET 默认的 MidpointRounding.ToEven**：Python 的 <c>round()</c> 也是
    /// round-half-to-even（银行家舍入），两者逐位一致。
    /// 用 <c>AwayFromZero</c> 会在中点处偏大 —— 实测 <c>0.125</c>：Python 给 0.12
    /// （0.12 的末位是偶数），<c>AwayFromZero</c> 给 0.13。
    /// 纯函数，无副作用。
    /// </remarks>
    private static double Round2(double value) => Math.Round(value, 2);
}

/// <summary>制造安装费分项。</summary>
public readonly record struct JobCostFees(
    double SystemCost,
    double FacilityTax,
    double Scc,
    double AlphaTax,
    double TotalFee);
