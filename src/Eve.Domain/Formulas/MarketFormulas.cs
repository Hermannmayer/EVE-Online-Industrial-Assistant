// 市场与精炼公式：经纪人费、改单费、销售税、精炼产率，数值与边界口径与 v1 core/eve_formulas.py 逐条对齐。
using System.Collections.ObjectModel;
using Eve.Domain.Skills;

namespace Eve.Domain.Formulas;

/// <summary>
/// 市场（经纪人费 / 改单费 / 销售税）与精炼产率的常量与纯函数。无状态、无 IO。
/// 数值、夹取上下界、字典默认值与取值语义逐条继承 v1 <c>core/eve_formulas.py</c>：
/// 缺失技能键按 0 级、负数技能等级按 0、<c>None</c> 技能表按空表；改写常量或
/// 「代数等价」的算式都会改变浮点结果，必须先跑黄金向量对拍。
/// </summary>
/// <remarks>
/// v1 同文件里的 <c>INDUSTRY_SKILL_MULT</c> / <c>ADV_INDUSTRY_SKILL_MULT</c> / <c>TE_MULT_PER_LEVEL</c>
/// 已随制造公式移植到 <see cref="FormulaConstants"/>，此处不重复定义。
/// v1 的 <c>_hub_region_id</c>（hub 名 → region_id）属 <c>core/constants.py</c> 的贸易枢纽表，不在本文件范围。
/// </remarks>
public static class MarketFormulas
{
    // ════════════════════════════════════════════════════
    //  经纪人费（NPC 空间站）— Broker Fee = 3% − 0.3%×BrokerRelations
    //                                      − 0.03%×faction − 0.02%×corp，下限 1%
    //  来源: https://wiki.eveuniversity.org/Tax（2026-05-23 修订）+
    //        https://wiki.eveuniversity.org/Skills:Trade
    //  注意: 玩家 Upwell 结构市场的经纪人费由结构主设定，技能无效（wiki 明示），
    //        本公式只适用 NPC 空间站。
    // ════════════════════════════════════════════════════

    /// <summary>NPC 空间站经纪人费基础费率（%）。</summary>
    public const double BrokerFeeBase = 3.0;

    /// <summary>经纪人关系学每级 −0.3 个百分点。</summary>
    public const double BrokerRelationMult = 0.3;

    /// <summary>势力声望每点 −0.03 个百分点。</summary>
    public const double StandingFactionWeight = 0.03;

    /// <summary>军团声望每点 −0.02 个百分点。</summary>
    public const double StandingCorpWeight = 0.02;

    /// <summary>NPC 空间站经纪人费下限 1%。</summary>
    public const double BrokerFeeMin = 1.0;

    // ════════════════════════════════════════════════════
    //  贸易 — 来源: https://wiki.eveuniversity.org/Tax +
    //        https://wiki.eveuniversity.org/Skills:Trade
    //  2019-07 改版后会计学 -11%/级；2025-03-12.1 销售税 4% → 7.5%；
    //  高级经纪人关系学 +6 个百分点/级（V 级 = 80% 折扣）。
    // ════════════════════════════════════════════════════

    /// <summary>会计学每级 −11% 销售税。</summary>
    public const double AccountingMult = 0.11;

    /// <summary>基础销售税率（%），2025-03-12.1 起为 7.5%。</summary>
    public const double SalesTaxBase = 7.5;

    /// <summary>高级经纪人关系学每级 +6 个百分点改单折扣。</summary>
    public const int AdvBrokerDiscount = 6;

    /// <summary>0 级时的改单折扣（%）。</summary>
    public const int RelistBaseDiscount = 50;

    // ════════════════════════════════════════════════════
    //  精炼 — 来源: https://wiki.eveuniversity.org/Reprocessing
    // ════════════════════════════════════════════════════

    /// <summary>NPC 空间站基础精炼率。</summary>
    public const double ReprocessingStationBase = 0.50;

    /// <summary>玩家设施基础精炼率兜底值（Tatara）；结构未登记时也回落到此值。</summary>
    public const double ReprocessingFacilityBonus = 0.52;

    /// <summary>
    /// 精炼植入体插件每级加成。**v1 定义了但从未参与计算**（公式直接用调用方传入的
    /// <c>implant_bonus</c> 比例），保留只为常量表对等。
    /// </summary>
    public const double ReprocessingImplantMult = 0.02;

    /// <summary>
    /// 提炼学概论（3385）每级精炼产出 +3%。系数取自客户端 SDE 技能描述
    /// （「每升一级，矿石和冰矿提炼产出提高 3%」），比 wiki 硬。
    /// </summary>
    public const double SkillReprocessing = 0.03;

    /// <summary>提炼效率理论（3389）每级精炼产出 +2%（SDE 技能描述）。</summary>
    public const double SkillReprocessingEfficiency = 0.02;

    /// <summary>矿石专精（如凡晶石处理技术）每级 +2%。</summary>
    public const double SkillSpecialization = 0.02;

    /// <summary>
    /// NPC 站精炼产率上限 70%。满技能实算 50% × 1.15 × 1.10 × 1.10 = 69.58%
    /// （EVEWiki「NPC 站满技能 70%」；旧值 0.575 是误把 wiki 产率表里
    /// 「概论V、效率理论0」那一格当成了封顶值）。
    /// </summary>
    public const double ReprocessingMaxYieldNpc = 0.70;

    /// <summary>玩家结构「完美精炼」上限 90.6%（Upwell 结构 + 满技能 + 满 rig + 4% 植入体）。</summary>
    public const double ReprocessingMaxYieldFacility = 0.906;

    /// <summary>
    /// Upwell 结构基础精炼产率表（官方 Reprocessing：Citadel/工程复合体 50%、Athanor 51%、Tatara 52%）。
    /// 旧实现对所有玩家结构一律套 0.52（Tatara），Athanor/Citadel 会算高 1~2 个百分点。
    /// </summary>
    /// <remarks>
    /// 只读视图，构造后不可改。按 <c>structure_type</c> key **大小写敏感**精确匹配；
    /// 未登记的 key 由 <see cref="CalcRefiningYield"/> 回落到 <see cref="ReprocessingFacilityBonus"/>。
    /// </remarks>
    public static IReadOnlyDictionary<string, double> ReprocessingStructureBase { get; } =
        new ReadOnlyDictionary<string, double>(new Dictionary<string, double>(StringComparer.Ordinal)
        {
            ["citadel"] = 0.50,
            ["engineering_complex"] = 0.50,
            ["athanor"] = 0.51,
            ["tatara"] = 0.52,
        });

    /// <summary><c>structure_type</c> 缺省值（v1 的 <c>structure_type or "tatara"</c>）。</summary>
    private const string DefaultStructureType = "tatara";

    /// <summary>
    /// 计算精炼产出率（0.0~1.0）。
    /// </summary>
    /// <param name="skills">角色技能字典，键为 <see cref="SkillKeys.Reprocessing"/> / <see cref="SkillKeys.ReprocessingEfficiency"/>；null 与空字典等价（v1 <c>skills or {}</c>），缺失键按 0 级，负数等级按 0。</param>
    /// <param name="isPlayerFacility">是否在玩家 Upwell 设施（NPC 空间站 vs 玩家结构）。</param>
    /// <param name="stationBase">自定义设施基础产率；非 null 时**优先于**结构基础率，但产率上限仍按 <paramref name="isPlayerFacility"/> 选择。</param>
    /// <param name="structureType">Upwell 结构类型 key（citadel / engineering_complex / athanor / tatara，大小写敏感）；null 或空串按 tatara（52%），未登记 key 同样回落 52%。仅在 <paramref name="isPlayerFacility"/> 为 true 且未给 <paramref name="stationBase"/> 时生效。</param>
    /// <param name="securityMult">安全区加成比例（0.0 = 不计）；负数按 0 计。</param>
    /// <param name="rigMult">结构 rig 精炼加成比例（0.0 = 不计）；负数按 0 计。</param>
    /// <param name="implantBonus">植入体加成比例（0.0~1.0）；负数按 0 计。</param>
    /// <param name="oreSkillLevel">矿石专精技能等级；负数按 0 计。</param>
    /// <returns>
    /// 精炼产出率（例：0.6325 = 63.25%）。上限：NPC 站 <see cref="ReprocessingMaxYieldNpc"/>、
    /// 玩家结构 <see cref="ReprocessingMaxYieldFacility"/>。**不设下限**——<paramref name="stationBase"/>
    /// 为负时返回负值，与 v1 一致。
    /// </returns>
    /// <remarks>
    /// 各项**乘性**叠加（互相独立相乘），依据是客户端技能描述：
    /// 产率 = 基础 × (1 + 3%×提炼学概论) × (1 + 2%×提炼效率理论) × (1 + 2%×矿石专精)
    /// × (1 + 植入体) × (1 + 安全系数) × (1 + rig)。完整说明见
    /// <c>docs/dev/module-notes.md</c> 的「core/eve_formulas.py :: calc_refining_yield」一节。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double CalcRefiningYield(
        IReadOnlyDictionary<string, int>? skills = null,
        bool isPlayerFacility = false,
        double? stationBase = null,
        string? structureType = null,
        double securityMult = 0.0,
        double rigMult = 0.0,
        double implantBonus = 0.0,
        int oreSkillLevel = 0)
    {
        double baseRate;
        if (stationBase is not null)
        {
            baseRate = stationBase.Value;
        }
        else if (isPlayerFacility)
        {
            // v1: REPROCESSING_STRUCTURE_BASE.get(structure_type or "tatara", 0.52)
            var key = string.IsNullOrEmpty(structureType) ? DefaultStructureType : structureType;
            baseRate = ReprocessingStructureBase.TryGetValue(key, out var structureBase)
                ? structureBase
                : ReprocessingFacilityBonus;
        }
        else
        {
            baseRate = ReprocessingStationBase;
        }

        var mult = (1.0 + (SkillReprocessing * SkillLevel(skills, SkillKeys.Reprocessing)))
            * (1.0 + (SkillReprocessingEfficiency * SkillLevel(skills, SkillKeys.ReprocessingEfficiency)))
            * (1.0 + (SkillSpecialization * Math.Max(0, oreSkillLevel)))
            * (1.0 + Math.Max(0.0, implantBonus))
            * (1.0 + Math.Max(0.0, securityMult))
            * (1.0 + Math.Max(0.0, rigMult));

        var maxYield = isPlayerFacility ? ReprocessingMaxYieldFacility : ReprocessingMaxYieldNpc;
        return Math.Min(baseRate * mult, maxYield);
    }

    /// <summary>
    /// 计算 NPC 空间站经纪人费率（%）。
    /// </summary>
    /// <param name="skills">角色技能字典，取 <see cref="SkillKeys.BrokerRelations"/>；缺失键按 0 级，负数等级按 0。</param>
    /// <param name="marketData">市场字典，取 <c>faction_standing</c> / <c>corp_standing</c> 两项声望（可为小数、可为负）；缺失按 0.0。</param>
    /// <returns>经纪人费率（%），下限 <see cref="BrokerFeeMin"/>（1%）；无上限——负声望会抬高费率。</returns>
    /// <remarks>
    /// 公式（EVE Uni <c>Tax</c>，2026-05）：<c>3% − 0.3%×BR − 0.03%×F − 0.02%×C</c>，下限 1%。
    /// 声望缺失按 0 处理（= 无声望加成，最差档）；负声望会抬高费率，与游戏一致。
    /// 玩家 Upwell 结构市场由结构主定价、技能无效，本函数不适用。
    /// v1 传 None 会抛 AttributeError，此处抛 <see cref="ArgumentNullException"/>。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double CalcBrokerRate(
        IReadOnlyDictionary<string, int> skills,
        IReadOnlyDictionary<string, double> marketData)
    {
        ArgumentNullException.ThrowIfNull(skills);
        ArgumentNullException.ThrowIfNull(marketData);

        var brokerRelations = SkillLevel(skills, SkillKeys.BrokerRelations);
        var factionStanding = Standing(marketData, "faction_standing");
        var corpStanding = Standing(marketData, "corp_standing");

        var rate = BrokerFeeBase
            - (BrokerRelationMult * brokerRelations)
            - (StandingFactionWeight * factionStanding)
            - (StandingCorpWeight * corpStanding);

        return Math.Max(BrokerFeeMin, rate);
    }

    /// <summary>
    /// 计算改单折扣（%）。
    /// </summary>
    /// <param name="skills">角色技能字典，取 <see cref="SkillKeys.AdvancedBrokerRelations"/>；缺失键按 0 级，负数等级按 0。</param>
    /// <returns>折扣百分比：基础 50%，高级经纪人关系学每级 +6 个百分点（V 级 = 80%），上限 100%。</returns>
    /// <remarks>
    /// v1 在整型技能等级下返回 Python int（如 80），此处统一返回 double（80.0），数值等价。
    /// 乘法用 double 而非 int，避免 v1 无上限的 Python int 在 C# 里溢出成负数。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double CalcRelistDiscount(IReadOnlyDictionary<string, int> skills)
    {
        ArgumentNullException.ThrowIfNull(skills);

        var advBrokerRelations = SkillLevel(skills, SkillKeys.AdvancedBrokerRelations);
        return Math.Min(RelistBaseDiscount + (advBrokerRelations * (double)AdvBrokerDiscount), 100.0);
    }

    /// <summary>
    /// 计算销售税率（%）。
    /// </summary>
    /// <param name="skills">角色技能字典，取 <see cref="SkillKeys.Accounting"/>；缺失键按 0 级，负数等级按 0。</param>
    /// <returns>销售税率（%）：基础 7.5%，会计学每级 −11%（V 级 = 3.375%）。</returns>
    /// <remarks>
    /// **v1 不钳下限**：会计学 ≥ 10 级时返回负税率，照原样保留。
    /// 必须保持 <c>7.5 × (1 − 0.11×n)</c> 的书写顺序，不得改写成 <c>7.5 − 0.825×n</c>——
    /// 后者在二进制浮点下与 v1 结果不同（例：n=5 时 3.3749999999999996 vs 3.375）。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double CalcSalesTaxRate(IReadOnlyDictionary<string, int> skills)
    {
        ArgumentNullException.ThrowIfNull(skills);

        var accounting = SkillLevel(skills, SkillKeys.Accounting);
        return SalesTaxBase * (1.0 - (AccountingMult * accounting));
    }

    /// <summary>
    /// 计算改单费（ISK）—— 官方两段式。
    /// </summary>
    /// <param name="newTotal">改单后的新订单总价（ISK）；负数按 0 计。</param>
    /// <param name="priceIncrease">相对原挂单的涨价差额（ISK）；降价或负数按 0 计（该段为 0）。</param>
    /// <param name="brokerRatePct">经纪人费率（%），通常取 <see cref="CalcBrokerRate"/>；不夹取，负值会产生负费用。</param>
    /// <param name="relistDiscountPct">改单折扣（%），通常取 <see cref="CalcRelistDiscount"/>；夹到 [0, 100]。</param>
    /// <returns>本次改单的经纪人费用（ISK）；两段之和，初始挂单费另计、不退。</returns>
    /// <remarks>
    /// 官方两段式（EVE Uni <c>Skills:Trade</c>「Advanced Broker Relations」）：
    /// ① 涨价差额按**全额**经纪人费率计 <c>max(0, 涨价差额) × rate</c>（降价时该段为 0）；
    /// ② 新总价按**折扣后**费率计 <c>新总价 × rate × (1 − 改单折扣)</c>。
    /// 运算顺序与 v1 一致（先乘 rate 再乘折扣系数），不得重排，否则浮点结果可能差 1 ULP。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double CalcRelistFee(
        double newTotal,
        double priceIncrease,
        double brokerRatePct,
        double relistDiscountPct)
    {
        var rate = brokerRatePct / 100.0;
        var delta = Math.Max(0.0, priceIncrease);
        var discount = Math.Min(Math.Max(0.0, relistDiscountPct), 100.0) / 100.0;
        return (delta * rate) + (Math.Max(0.0, newTotal) * rate * (1.0 - discount));
    }

    /// <summary>
    /// 取技能等级：缺失键按 0、负数按 0。
    /// </summary>
    /// <param name="skills">技能字典；null 视为空表。</param>
    /// <param name="key">技能中文名，取 <see cref="SkillKeys"/> 的常量。</param>
    /// <returns>非负技能等级。</returns>
    /// <remarks>对齐 v1 <c>max(0, int(skills.get(key, 0) or 0))</c>。C# 侧字典值已是 int，v1 的 <c>int()</c> 截断由上游保证。纯函数，无副作用。</remarks>
    private static int SkillLevel(IReadOnlyDictionary<string, int>? skills, string key)
    {
        if (skills is null || !skills.TryGetValue(key, out var level))
        {
            return 0;
        }

        return Math.Max(0, level);
    }

    /// <summary>
    /// 取市场字典里的浮点项，缺失按 0.0。
    /// </summary>
    /// <param name="marketData">市场字典。</param>
    /// <param name="key">键名（如 <c>faction_standing</c>）。</param>
    /// <returns>字典值；缺失时为 0.0。</returns>
    /// <remarks>对齐 v1 <c>float(market_data.get(key, 0.0) or 0.0)</c>。纯函数，无副作用。</remarks>
    private static double Standing(IReadOnlyDictionary<string, double> marketData, string key)
        => marketData.TryGetValue(key, out var value) ? value : 0.0;
}
