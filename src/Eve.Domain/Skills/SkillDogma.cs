namespace Eve.Domain.Skills;

/// <summary>一个技能的 dogma 数据（从 SDE <c>fsd/typeDogma.yaml</c> 取出后的形状）。</summary>
/// <remarks>
/// <para>
/// **只保留与工业/科研有关的字段，不做全属性搬运**：一个技能条目在 SDE 里有几十个属性
/// （伤害加成、锁定距离……），而本程序只用得上「训练时间、需求、生产/科研增益」这几类。
/// 全量搬运会让调用方在一堆无关属性里翻找，也会让后续加字段时不知道该不该跟着改。
/// </para>
/// <para>
/// 不可变记录：解析结果会被缓存与跨线程传递，可变对象会在某处被改掉而没人发现。
/// </para>
/// </remarks>
public sealed record SkillDogma
{
    /// <summary>技能 type_id（SDE 顶层键）。</summary>
    public required int TypeId { get; init; }

    /// <summary>训练时间常数（dogma 属性 275 <c>skillTimeConstant</c>）。</summary>
    /// <remarks>
    /// 这是「训练到 1 级所需的技能点系数」：总技能点 = 250 × rank ×
    /// （起点主属性系数 + 起点副属性系数/2）。缺失时为 0（SDE 里 571/572 个技能都有）。
    /// </remarks>
    public double TimeConstant { get; init; }

    /// <summary>主属性 id（dogma 属性 180）；164 魅力 / 165 智力 / 166 记忆 / 167 感知 / 168 意志。</summary>
    public int? PrimaryAttributeId { get; init; }

    /// <summary>副属性 id（dogma 属性 181）。</summary>
    public int? SecondaryAttributeId { get; init; }

    /// <summary>前置技能需求（含等级）。</summary>
    public IReadOnlyList<SkillRequirement> Requirements { get; init; } = [];

    /// <summary>训练到各级所需技能点；索引 0 对应 1 级。</summary>
    /// <remarks>
    /// 只算到 5 级（游戏上限）。**用 double 而不是 int**：EVE 的技能点公式含
    /// 主属性/副属性系数，结果通常是带小数的，提前取整会让 5 级的总和与游戏内显示差几点。
    /// </remarks>
    public IReadOnlyList<double> SkillPointsByLevel { get; init; } = [];

    /// <summary>每级生产时间增益（dogma 属性 1982 <c>manufactureTimePerLevel</c>）；没有该属性时为 null。</summary>
    /// <remarks>
    /// **这是「蓝图所需技能每级 −1%」白名单的唯一数据来源**：v1 把它抄成了一张 25 个 type_id
    /// 的硬编码表（<c>FormulaConstants.BpTimeSkillTypeIds</c>），一旦 CCP 新增这类技能，
    /// 硬编码表就会漏。从 SDE 现算能自动跟上。
    /// </remarks>
    public double? ManufactureTimePerLevel { get; init; }

    /// <summary>是否已废弃（dogma 属性 2450 <c>isSkillIObsolete</c>）。</summary>
    public bool IsObsolete { get; init; }

    /// <summary>是否不可在试玩账号上训练（dogma 属性 1047 <c>canNotBeTrainedOnTrial</c>）。</summary>
    public bool CanNotBeTrainedOnTrial { get; init; }

    /// <summary>原始属性表：属性 id → 值。</summary>
    /// <remarks>
    /// 保留全集是为了「以后要用某个今天没想到的属性」。公开出来而不是丢掉，
    /// 是因为丢弃后再想拿回来就得重读 26 MB 的 YAML。
    /// </remarks>
    public IReadOnlyDictionary<int, double> Attributes { get; init; } =
        new Dictionary<int, double>();
}

/// <summary>一条前置技能需求。</summary>
/// <param name="SkillTypeId">前置技能的 type_id。</param>
/// <param name="Level">要求的等级（1–5）。</param>
public readonly record struct SkillRequirement(int SkillTypeId, int Level);
