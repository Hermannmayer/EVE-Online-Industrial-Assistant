using System.Globalization;

namespace Eve.Domain.Skills;

/// <summary>从 SDE <c>typeDogma</c> 的原始属性表解析出技能数据。</summary>
/// <remarks>
/// <para>
/// **纯函数、不碰 IO**：调用方（基础设施层）负责把 26 MB 的 YAML 读成
/// 「type_id → 属性表」，这里只做语义解释。这样技能语义可以在单元测试里
/// 用几十个数字直接钉住，不需要准备一份 SDE 快照。
/// </para>
/// <para>
/// **为什么需要这一层**：ref 库当前<b>没有</b>技能专用的表。最接近的 <c>item_dogma</c>
/// 在 v1 里是「ESI 拉的工业/发明植入体缓存」（456 行里 428 行是空数组，
/// 覆盖技能类 category 16 的行为 0），往里写技能会污染植入体列表。
/// 而新增技能表要改只读库的表结构 —— 那不在本轮范围里（报告里已写清建议方案）。
/// 所以至少先把「解释规则」落地，等表结构定下来，导入器只是把这层输出写进库。
/// </para>
/// </remarks>
public static class SkillDogmaParser
{
    /// <summary>训练到 5 级所需的基础技能点。</summary>
    public const int MaxSkillLevel = 5;

    /// <summary>每个技能等级的基础技能点（游戏公式：250 × rank × 系数）。</summary>
    private const double BaseSkillPointsPerRank = 250.0;

    // ── dogma 属性 id（名字取自 ref.dogma_attribute，已逐条核实）──
    /// <summary>skillTimeConstant：训练时间常数（即技能 rank）。</summary>
    public const int AttrSkillTimeConstant = 275;

    /// <summary>primaryAttribute：主属性 id。</summary>
    public const int AttrPrimaryAttribute = 180;

    /// <summary>secondaryAttribute：副属性 id。</summary>
    public const int AttrSecondaryAttribute = 181;

    /// <summary>skillLevel：技能等级。**静态类型数据里恒为 0**，真实等级来自角色配置。</summary>
    public const int AttrSkillLevel = 280;

    /// <summary>manufactureTimePerLevel：每级生产时间增益（v1 白名单的判据）。</summary>
    public const int AttrManufactureTimePerLevel = 1982;

    /// <summary>isSkillIObsolete：技能是否已废弃。</summary>
    public const int AttrIsObsolete = 2450;

    /// <summary>canNotBeTrainedOnTrial：试玩账号不可训练。</summary>
    public const int AttrCanNotBeTrainedOnTrial = 1047;

    /// <summary>前置技能属性 id（requiredSkill1..6）。</summary>
    /// <remarks>
    /// 1–6 不是连续编号：4 级跳到了 1285。**必须按表查，不能写 <c>182 + n</c>** ——
    /// 那样第 4 个前置技能会读到 <c>185 attributePoints</c>，静默给出一个看起来像
    /// type_id 的数字。
    /// </remarks>
    private static readonly int[] RequiredSkillAttrIds = [182, 183, 184, 1285, 1289, 1290];

    /// <summary>对应的等级属性 id（requiredSkill1Level..6Level）。</summary>
    private static readonly int[] RequiredSkillLevelAttrIds = [277, 278, 279, 1286, 1287, 1288];

    /// <summary>从属性表解析一个技能。</summary>
    /// <param name="typeId">技能 type_id。</param>
    /// <param name="attributes">dogma 属性表：属性 id → 值。</param>
    /// <param name="characterAttributes">角色属性系数表（属性 id → 训练时间系数）；可空。</param>
    /// <returns>解析出的技能数据。</returns>
    /// <remarks>
    /// <para>
    /// <paramref name="characterAttributes"/> 缺省时，技能点按「主副属性相等」的
    /// 中性系数 1.0 计算 —— 那种情况下算出的数值只用于比较技能之间的相对训练量，
    /// **不是任何具体角色的真实技能点**。调用方要真实数字就必须传入角色属性。
    /// </para>
    /// </remarks>
    public static SkillDogma Parse(
        int typeId,
        IReadOnlyDictionary<int, double> attributes,
        IReadOnlyDictionary<int, double>? characterAttributes = null)
    {
        ArgumentNullException.ThrowIfNull(attributes);

        var requirements = new List<SkillRequirement>();
        for (var i = 0; i < RequiredSkillAttrIds.Length; i++)
        {
            if (!TryGet(attributes, RequiredSkillAttrIds[i], out var skillId)
                || !TryGet(attributes, RequiredSkillLevelAttrIds[i], out var level))
            {
                // **两个字段必须成对出现**：只有 requiredSkill1 没有 requiredSkill1Level
                // 时按 0 级处理等于「不需要」，那会让前置条件凭空消失。
                continue;
            }

            var skillTypeId = (int)skillId;
            if (skillTypeId <= 0)
            {
                continue;
            }

            // 等级夹到 1–5：SDE 里见过 0 与超界值，0 级需求等于没有需求，
            // 但保留成 0 会让「有前置」和「无前置」分不清，所以只在 >0 时收。
            // **用 ToEven 与全局口径一致**：项目所有舍入都对齐 Python 的 round()（银行家舍入）。
            // 技能等级理论上都是整数，这个差异实际不会触发，但两套舍入口径并存迟早出事。
            var requiredLevel = (int)Math.Round(level, MidpointRounding.ToEven);
            if (requiredLevel <= 0)
            {
                continue;
            }

            requirements.Add(new SkillRequirement(skillTypeId, Math.Min(requiredLevel, MaxSkillLevel)));
        }

        // 同一个前置技能被填了两次（数据错误）时按最高等级收 —— 取低的那条会让
        // 校验松动，用户以为能开工而实际不能。
        var merged = requirements
            .GroupBy(requirement => requirement.SkillTypeId)
            .Select(group => new SkillRequirement(
                group.Key,
                group.Max(requirement => requirement.Level)))
            .OrderBy(requirement => requirement.SkillTypeId)
            .ToArray();

        var timeConstant = TryGet(attributes, AttrSkillTimeConstant, out var exactRank) ? exactRank : 0.0;

        return new SkillDogma
        {
            TypeId = typeId,
            TimeConstant = timeConstant,
            PrimaryAttributeId = TryGetAttributeId(attributes, AttrPrimaryAttribute),
            SecondaryAttributeId = TryGetAttributeId(attributes, AttrSecondaryAttribute),
            Requirements = merged,
            SkillPointsByLevel = ComputeSkillPoints(timeConstant, attributes, characterAttributes),
            ManufactureTimePerLevel = TryGet(attributes, AttrManufactureTimePerLevel, out var perLevel)
                ? perLevel
                : null,
            IsObsolete = TryGet(attributes, AttrIsObsolete, out var obsolete) && obsolete != 0.0,
            CanNotBeTrainedOnTrial = TryGet(attributes, AttrCanNotBeTrainedOnTrial, out var trial) && trial != 0.0,
            Attributes = attributes,
        };
    }

    /// <summary>算 1–5 级各自的累计技能点。</summary>
    /// <param name="timeConstant">技能 rank（属性 275）。</param>
    /// <param name="attributes">技能自身的 dogma 属性（用于取主/副属性 id）。</param>
    /// <param name="characterAttributes">属性 id → 该角色的训练速度系数；可空。</param>
    /// <returns>索引 0 对应 1 级，依次到 5 级。</returns>
    /// <remarks>
    /// <para>
    /// 公式（EVE 官方）：<c>技能点 = 250 × rank ×（主属性 + 副属性/2）</c>，
    /// 其中属性值 = 角色的该属性点数 + 技能训练加速加成。
    /// **等级越高越贵**：1 级只按 1 份算，2 级是 1+2 份……5 级累计 1+2+3+4+5=15 份。
    /// </para>
    /// <para>
    /// 没给角色属性时用中性系数：主属性 1.0、副属性 0.5 —— 这样「主副合计 1.5」
    /// 与真实公式里「主属性 + 副属性/2」在等值属性下同量纲，得到的相对值可直接比较。
    /// </para>
    /// </remarks>
    private static IReadOnlyList<double> ComputeSkillPoints(
        double timeConstant,
        IReadOnlyDictionary<int, double> attributes,
        IReadOnlyDictionary<int, double>? characterAttributes)
    {
        if (timeConstant <= 0)
        {
            // rank 缺失算出来全是 0；返回空表让调用方一眼看出「没有训练数据」，
            // 而不是拿 5 个 0 去参与排序（那会让所有缺失技能并列第一）。
            return [];
        }

        double primaryFactor;
        double secondaryFactor;

        if (characterAttributes is { Count: > 0 })
        {
            var primaryId = TryGet(attributes, AttrPrimaryAttribute, out var p) ? (int)p : 0;
            var secondaryId = TryGet(attributes, AttrSecondaryAttribute, out var s) ? (int)s : 0;

            primaryFactor = primaryId > 0 && characterAttributes.TryGetValue(primaryId, out var pv) ? pv : 0.0;
            secondaryFactor = secondaryId > 0 && characterAttributes.TryGetValue(secondaryId, out var sv) ? sv : 0.0;
        }
        else
        {
            primaryFactor = 1.0;
            secondaryFactor = 0.5;
        }

        // 属性都是 0（角色没给属性、SDE 又缺属性 id）时退回中性系数：
        // 否则后面每一级都是 0，等于假装「这个技能不用时间」。
        if (primaryFactor + (secondaryFactor / 2.0) <= 0)
        {
            primaryFactor = 1.0;
            secondaryFactor = 0.5;
        }

        var pointsPerRank = BaseSkillPointsPerRank * timeConstant;
        var points = new double[MaxSkillLevel];

        // 累计份数：1 级 1 份，2 级 3 份，3 级 6 份，4 级 10 份，5 级 15 份。
        var shareSoFar = 0.0;
        for (var level = 1; level <= MaxSkillLevel; level++)
        {
            shareSoFar += level;
            points[level - 1] = pointsPerRank * shareSoFar * (primaryFactor + (secondaryFactor / 2.0));
        }

        return points;
    }

    /// <summary>从属性表读一个属性 id（取值 &gt; 0 才算有）。</summary>
    /// <param name="attributes">属性表。</param>
    /// <param name="attributeId">属性 id。</param>
    /// <returns>读到且为正时返回该 id；否则 null。</returns>
    /// <remarks>
    /// **0 与缺失一律当没有**：SDE 里存在 <c>value: 0.0</c> 的占位写法，
    /// 把 0 当成「属性 id = 0」传下去，调用方查角色属性时永远查不到，
    /// 表现是「技能训练时间算成 0」而没有任何报错。
    /// </remarks>
    private static int? TryGetAttributeId(IReadOnlyDictionary<int, double> attributes, int attributeId)
    {
        if (!TryGet(attributes, attributeId, out var value))
        {
            return null;
        }

        var id = (int)value;
        return id > 0 ? id : null;
    }

    /// <summary>从属性表读一个值。</summary>
    /// <param name="attributes">属性表。</param>
    /// <param name="attributeId">属性 id。</param>
    /// <param name="value">读到的值。</param>
    /// <returns>存在时 true。</returns>
    private static bool TryGet(IReadOnlyDictionary<int, double> attributes, int attributeId, out double value)
    {
        if (attributes.TryGetValue(attributeId, out value))
        {
            return true;
        }

        value = 0.0;
        return false;
    }

    /// <summary>判断一个技能是否参与「蓝图所需技能每级 −1% 生产时间」。</summary>
    /// <param name="skill">已解析的技能。</param>
    /// <returns>是则为 true。</returns>
    /// <remarks>
    /// 判据就是 dogma 属性 1982 存在。<b>3380 工业理论 / 3388 高级工业理论刻意排除在外</b>：
    /// 它们的减免已由工业理论/高级工业理论的固定系数计过，再算一次就是重复扣减
    /// （v1 的 <c>BP_SKILL_TIME_MULT</c> 注释专门写了这条）。
    /// 用数据判而不是抄一份硬编码 id 表：CCP 新增这类技能时硬编码表会静默漏掉。
    /// 纯函数，无副作用。
    /// </remarks>
    public static bool ContributesBpTimeReduction(SkillDogma skill)
    {
        ArgumentNullException.ThrowIfNull(skill);
        return skill.ManufactureTimePerLevel is { } perLevel && perLevel != 0.0;
    }

    /// <summary>把 SDE 的原始标量文本读成 double。</summary>
    /// <param name="text">原始文本，例如 <c>"3386.0"</c>。</param>
    /// <param name="value">读到的值。</param>
    /// <returns>解析成功时 true。</returns>
    /// <remarks>
    /// 单独抽出来是为了让「文本 → 数值」这一个转换点只有一个实现：
    /// YAML 里的数值全都写成 <c>1.0</c> / <c>-4.0</c> 这种带小数点的形式，
    /// 用固定的不变文化解析，避免在德语等区域设置下把小数点当成千分位。
    /// </remarks>
    public static bool TryParseValue(string? text, out double value)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            value = 0.0;
            return false;
        }

        return double.TryParse(
            text,
            NumberStyles.Float,
            CultureInfo.InvariantCulture,
            out value);
    }
}
