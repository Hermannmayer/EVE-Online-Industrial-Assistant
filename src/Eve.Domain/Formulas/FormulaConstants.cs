namespace Eve.Domain.Formulas;

/// <summary>
/// 制造公式常量。来源：v1 `domain/formulas.py`，数值与注释一并继承。
/// 改动任何一个常量都会让黄金向量对拍失败，必须先确认游戏机制未变。
/// </summary>
public static class FormulaConstants
{
    /// <summary>浮点精度补偿：避免 1.1 × 100 = 110.00000000000001 被向上取整成 111。</summary>
    public const double FpEpsilon = 1e-10;

    /// <summary>T1 蓝图兜底浪费系数（v1 保留仅为兼容，已不参与计算）。</summary>
    public const int DefaultWastefactor = 10;

    /// <summary>SCC 附加费，固定 4%（Viridian 引入）。</summary>
    public const double SccSurcharge = 0.04;

    /// <summary>NPC 空间站设施税率 0.25%。</summary>
    public const double FacilityTaxNpc = 0.0025;

    /// <summary>Alpha 克隆额外税（Omega 为 0）。</summary>
    public const double AlphaTax = 0.0025;

    /// <summary>工业理论技能每级减少 4% 生产时间。</summary>
    public const double IndustrySkillMult = 0.04;

    /// <summary>高级工业理论技能每级减少 3% 生产时间。</summary>
    public const double AdvIndustrySkillMult = 0.03;

    /// <summary>TE 每级减少 1% 生产时间（TE 存 0-20 的百分比）。</summary>
    public const double TeMultPerLevel = 0.01;

    /// <summary>蓝图所需技能每级减少 1% 生产时间。</summary>
    public const double BpSkillTimeMult = 0.01;

    /// <summary>
    /// 「蓝图技能每级 −1% 生产时间」只对这些技能生效
    /// （自身 dogma 带属性 1982 manufactureTimePerLevel）。
    /// 3380 工业理论 / 3388 高级工业理论 **不在** 此表，它们的减免已由
    /// <see cref="IndustrySkillMult"/> / <see cref="AdvIndustrySkillMult"/> 计过，不得二次计入。
    /// </summary>
    public static readonly IReadOnlySet<int> BpTimeSkillTypeIds = new HashSet<int>
    {
        3395, 3396, 3397, 3398,
        11433, 11441, 11442, 11443, 11444, 11445, 11446, 11447, 11448, 11449,
        11450, 11451, 11452, 11453, 11454, 11455,
        11529, 52307, 77725, 81050, 81896,
    };
}
