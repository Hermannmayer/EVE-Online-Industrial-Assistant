// 技能键（中文名）常量：领域层从角色配置 skills 字典取值的唯一键源，取值与 v1 core/skill_keys.py 逐条一致。
namespace Eve.Domain.Skills;

/// <summary>
/// 技能键（中文名）常量 —— 领域层按中文技能名从 <c>char_config.json</c> 的 <c>skills</c> 字典取值时的唯一来源。
/// 取值必须与 v1 <c>core/skill_keys.py</c> 完全一致：它们就是配置文件的键，也是 SDE <c>item.zh_name</c>（CCP 官方中文名）。
/// 改动任何一个值都会让读取端静默取到 0 级，必须先确认 v1 与 <c>terminology.json</c> 同步改名。
/// </summary>
/// <remarks>
/// 分层口径（继承 v1，不要反过来）：本模块只做「取值键」，不查 DB、不查术语服务；
/// UI/查询层的术语来源是 <c>terminology.json</c>，其 <c>skill_names</c> 必须登记这里的每个值。
/// 纯常量，无状态、无副作用。
/// </remarks>
public static class SkillKeys
{
    // ── 制造 / 科研（v1 domain/formulas.py、domain/research.py、domain/scoring.py）──

    /// <summary>工业理论（Industry，3380）：制造时间 −4%/级。</summary>
    public const string Industry = "工业理论";

    /// <summary>高级工业理论（Advanced Industry，3388）：制造/研究 −3%/级。</summary>
    public const string AdvancedIndustry = "高级工业理论";

    /// <summary>科学原理（Science，3402）：拷贝速度 +5%/级。</summary>
    public const string Science = "科学原理";

    /// <summary>研究概论（Research，3403）：TE 研究速度 +5%/级。</summary>
    public const string Research = "研究概论";

    /// <summary>冶金学（Metallurgy，3409）：ME 研究速度 +5%/级。</summary>
    public const string Metallurgy = "冶金学";

    /// <summary>反应理论（Reactions，45746）：反应时间 −4%/级。</summary>
    public const string Reactions = "反应理论";

    // ── 科研/工程技能（发明成功率取两个科学技能；蓝图所需技能的「每级 -1%」判定）──

    /// <summary>高能物理学（High Energy Physics）。</summary>
    public const string HighEnergyPhysics = "高能物理学";

    /// <summary>等离子物理学（Plasma Physics）。</summary>
    public const string PlasmaPhysics = "等离子物理学";

    /// <summary>电磁物理学（Electromagnetic Physics）。</summary>
    public const string ElectromagneticPhysics = "电磁物理学";

    /// <summary>引力子物理学（Graviton Physics）。</summary>
    public const string GravitonPhysics = "引力子物理学";

    /// <summary>核芯物理学（Nuclear Physics）。</summary>
    public const string NuclearPhysics = "核芯物理学";

    /// <summary>机械工程学（Mechanical Engineering）。</summary>
    public const string MechanicalEngineering = "机械工程学";

    /// <summary>电子工程学（Electronic Engineering）。</summary>
    public const string ElectronicEngineering = "电子工程学";

    /// <summary>量子物理学（Quantum Physics）。</summary>
    public const string QuantumPhysics = "量子物理学";

    // ── 高级船体建造研究（蓝图所需技能；也是 T1 舰船建造链的现行名）──

    /// <summary>高级小型舰船建造研究（Advanced Small Ship Construction）。</summary>
    public const string AdvancedSmallShipConstruction = "高级小型舰船建造研究";

    /// <summary>高级中型舰船建造研究（Advanced Medium Ship Construction）。</summary>
    public const string AdvancedMediumShipConstruction = "高级中型舰船建造研究";

    /// <summary>高级大型舰船建造研究（Advanced Large Ship Construction）。</summary>
    public const string AdvancedLargeShipConstruction = "高级大型舰船建造研究";

    /// <summary>高级工业舰船建造研究（Advanced Industrial Ship Construction）。</summary>
    public const string AdvancedIndustrialShipConstruction = "高级工业舰船建造研究";

    // ── 精炼（v1 core/eve_formulas.py）──

    /// <summary>提炼学概论（Reprocessing，3385）：精炼产出 +3%/级。</summary>
    public const string Reprocessing = "提炼学概论";

    /// <summary>提炼效率理论（Reprocessing Efficiency，3389）：精炼产出 +2%/级。</summary>
    public const string ReprocessingEfficiency = "提炼效率理论";

    // ── 贸易 / 市场（v1 core/eve_formulas.py、core/char_settings_common.py）──

    /// <summary>经纪人关系学（Broker Relations）：NPC 站经纪人费 −0.3 个百分点/级。</summary>
    public const string BrokerRelations = "经纪人关系学";

    /// <summary>高级经纪人关系学（Advanced Broker Relations）：改单折扣 +6 个百分点/级。</summary>
    public const string AdvancedBrokerRelations = "高级经纪人关系学";

    /// <summary>会计学（Accounting）：销售税 −11%/级。</summary>
    public const string Accounting = "会计学";

    /// <summary>贸易学（Trade）：订单数 +4/级。</summary>
    public const string Trade = "贸易学";

    /// <summary>零售技巧（Retail）：订单数 +8/级。</summary>
    public const string Retail = "零售技巧";

    /// <summary>批发技巧（Wholesale）：订单数 +16/级。</summary>
    public const string Wholesale = "批发技巧";

    /// <summary>商业巨头（Tycoon）：订单数 +32/级。</summary>
    public const string Tycoon = "商业巨头";

    // ── 产线容量（v1 services/char_capacity.py；同时是 char_config.json 的现行键）──

    /// <summary>批量生产学（Mass Production）：制造线 +1/级。</summary>
    public const string MassProduction = "批量生产学";

    /// <summary>高级量产技术（Advanced Mass Production）：制造线 +1/级。</summary>
    public const string AdvancedMassProduction = "高级量产技术";

    /// <summary>实验室运作理论（Laboratory Operation）：科研线 +1/级。</summary>
    public const string LaboratoryOperation = "实验室运作理论";

    /// <summary>高级实验室运作理论（Advanced Laboratory Operation）：科研线 +1/级。</summary>
    public const string AdvancedLaboratoryOperation = "高级实验室运作理论";

    /// <summary>大规模反应理论（Mass Reactions）：反应线 +1/级。</summary>
    public const string MassReactions = "大规模反应理论";

    /// <summary>高级大规模反应理论（Advanced Mass Reactions）：反应线 +1/级。</summary>
    public const string AdvancedMassReactions = "高级大规模反应理论";

    /// <summary>全部技能键，顺序与 v1 <c>ALL_SKILL_KEYS</c> 一致（护栏测试遍历用；新增常量记得加进来）。</summary>
    /// <remarks>只读视图，值非空且互不重复；与 <c>terminology.json</c> 的登记一致性由 v1 的 tests/test_skill_keys.py 保证。</remarks>
    public static readonly IReadOnlyList<string> AllSkillKeys = Array.AsReadOnly(new[]
    {
        Industry,
        AdvancedIndustry,
        Science,
        Research,
        Metallurgy,
        Reactions,
        HighEnergyPhysics,
        PlasmaPhysics,
        ElectromagneticPhysics,
        GravitonPhysics,
        NuclearPhysics,
        MechanicalEngineering,
        ElectronicEngineering,
        QuantumPhysics,
        AdvancedSmallShipConstruction,
        AdvancedMediumShipConstruction,
        AdvancedLargeShipConstruction,
        AdvancedIndustrialShipConstruction,
        Reprocessing,
        ReprocessingEfficiency,
        BrokerRelations,
        AdvancedBrokerRelations,
        Accounting,
        Trade,
        Retail,
        Wholesale,
        Tycoon,
        MassProduction,
        AdvancedMassProduction,
        LaboratoryOperation,
        AdvancedLaboratoryOperation,
        MassReactions,
        AdvancedMassReactions,
    });
}
