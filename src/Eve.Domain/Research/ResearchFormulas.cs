// 科研公式：拷贝、发明、ME/TE 研究的纯算法，数值与边界口径与 v1 domain/research.py 逐条对齐。
using System.Globalization;
using Eve.Domain.Formulas;

namespace Eve.Domain.Research;

/// <summary>
/// 科研（拷贝/发明/ME-TE 研究）的纯函数与解码器数据。无状态、无 IO；
/// 基础成功率、材料、时长由调用方查表后传入。
/// </summary>
public static class ResearchFormulas
{
    /// <summary>拷贝活动标识，与 blueprint_activities.activity 取值一致。</summary>
    public const string ActivityCopying = "copying";

    /// <summary>发明活动标识。</summary>
    public const string ActivityInvention = "invention";

    /// <summary>ME（材料效率）研究活动标识。</summary>
    public const string ActivityResearchMe = "researching_material_efficiency";

    /// <summary>TE（时间效率）研究活动标识。</summary>
    public const string ActivityResearchTe = "researching_time_efficiency";

    /// <summary>时间效率（TE）研究的目标等级上限；TE 以 0-20 的百分比存储，与游戏等价。</summary>
    public const int MaxTeLevel = 20;

    /// <summary>解码器下拉里「不使用解码器」那一项的标签。</summary>
    public const string DecryptorNoneLabel = "不使用";

    /// <summary>无解码器时一次成功发明产出的 BPC 默认 ME。</summary>
    public const int BaseInventionMe = 2;

    /// <summary>无解码器时一次成功发明产出的 BPC 默认 TE。</summary>
    public const int BaseInventionTe = 4;

    /// <summary>SDE 研究活动记录的首级时长基数：首级时长 = rank × 该值。</summary>
    public const int ResearchBaseRankSeconds = 105;

    /// <summary>
    /// 研究作业时长为 job value 权重的系数，官方研究安装费公式
    /// <c>process_time_value = (基础时长_n − 基础时长_{n−1}) × 0.02105 × EIV</c>。
    /// </summary>
    public const double ResearchProcessTimeValueRate = 0.02105;

    /// <summary>科研活动首级基础时长表（秒），第 n 级 = rank × 表[n-1]。</summary>
    public static readonly IReadOnlyList<int> ResearchLevelBaseSeconds = new[]
    {
        105, 250, 595, 1414, 3360, 8000, 19000, 45255, 107700, 256000,
    };

    /// <summary>发明成功率公式：每级科学技能 +1/30。</summary>
    private const double ScienceSkillDivisor = 30.0;

    /// <summary>发明成功率公式：每级加密技术原理 +1/40。</summary>
    private const double EncryptionSkillDivisor = 40.0;

    /// <summary>拷贝/TE 研究/ME 研究各专属技能每级减少 5% 时长（科学原理/研究概论/冶金学）。</summary>
    private const double ActivitySkillTimeMult = 0.05;

    /// <summary>解码器数据表，按 v1 声明顺序排列（决定下拉顺序）。</summary>
    private static readonly Decryptor[] DecryptorTable =
    {
        new Decryptor(34201, "加速装置解码器", 1.20, 1, 2, 10),
        new Decryptor(34202, "获取装置解码器", 1.80, 4, -1, 4),
        new Decryptor(34203, "放大装置解码器", 0.60, 9, -2, 2),
        new Decryptor(34204, "等价装置解码器", 1.50, 3, 1, -2),
        new Decryptor(34205, "处理装置解码器", 1.10, 0, 3, 6),
        new Decryptor(34206, "对称装置解码器", 1.00, 2, 1, 8),
        new Decryptor(34207, "优化的获取装置解码器", 1.90, 2, 1, -2),
        new Decryptor(34208, "优化的放大装置解码器", 0.90, 7, 2, 0),
    };

    /// <summary>按 type_id 索引解码器，供逐条查表。</summary>
    private static readonly IReadOnlyDictionary<int, Decryptor> DecryptorByTypeId =
        DecryptorTable.ToDictionary(static decryptor => decryptor.TypeId);

    /// <summary>全部解码器，按声明顺序。</summary>
    public static IReadOnlyList<Decryptor> AllDecryptors { get; } = Array.AsReadOnly(DecryptorTable);

    /// <summary>按 type_id 取解码器。</summary>
    /// <param name="typeId">解码器 type_id；null 与 0 均表示「不使用解码器」。</param>
    /// <returns>解码器记录；未登记、null 或 0 时为 null（表示不使用解码器）。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static Decryptor? GetDecryptor(int? typeId)
    {
        if (typeId is null or 0)
        {
            return null;
        }

        return DecryptorByTypeId.TryGetValue(typeId.Value, out var decryptor) ? decryptor : null;
    }

    /// <summary>解码器下拉的取值序列，索引 0 为「不使用」（null）。</summary>
    /// <returns>与 <see cref="DecryptorLabels"/> 索引对齐的 type_id 列表。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static IReadOnlyList<int?> DecryptorIds()
    {
        var ids = new List<int?>(DecryptorTable.Length + 1) { null };
        foreach (var decryptor in DecryptorTable)
        {
            ids.Add(decryptor.TypeId);
        }

        return ids;
    }

    /// <summary>解码器下拉的标签，索引与 <see cref="DecryptorIds"/> 对齐。</summary>
    /// <returns>索引 0 为「不使用」，其后为「名称（成功率 ×倍率，流程 修正）」。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static IReadOnlyList<string> DecryptorLabels()
    {
        var labels = new List<string>(DecryptorTable.Length + 1) { DecryptorNoneLabel };
        foreach (var decryptor in DecryptorTable)
        {
            labels.Add($"{decryptor.Name}（成功率 ×{FormatGeneral(decryptor.ProbMult)}，流程 {FormatSigned(decryptor.RunsMod)}）");
        }

        return labels;
    }

    /// <summary>该研究活动的目标等级上限。</summary>
    /// <param name="activity">活动标识；非 ME/TE 研究（含 null）不设上限。</param>
    /// <returns>ME 研究返回 10，TE 研究返回 20，其余（含 null）返回 null 表示不限制。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int? ResearchLevelCap(string? activity)
    {
        if (string.Equals(activity, ActivityResearchMe, StringComparison.Ordinal))
        {
            return ResearchValue.MaxMeLevel;
        }

        if (string.Equals(activity, ActivityResearchTe, StringComparison.Ordinal))
        {
            return MaxTeLevel;
        }

        return null;
    }

    /// <summary>把目标等级夹进 [1, 上限]。</summary>
    /// <param name="activity">活动标识，决定上限；非研究活动只保证 ≥ 1。</param>
    /// <param name="level">目标等级；0 与负数都按 1 计。</param>
    /// <returns>夹取后的等级；非研究活动返回 <c>max(1, level)</c>。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int ClampResearchTarget(string? activity, int level)
    {
        var value = Math.Max(1, level);
        var cap = ResearchLevelCap(activity);
        return cap is null ? value : Math.Min(value, cap.Value);
    }

    /// <summary>发明成功率（0~1）。</summary>
    /// <param name="baseProbability">SDE 基础成功率（0~1]；null 与 ≤ 0 都直接返回 0。</param>
    /// <param name="scienceSkill1">第一个科学技能等级，负数按 0 计。</param>
    /// <param name="scienceSkill2">第二个科学技能等级，负数按 0 计。</param>
    /// <param name="encryptionSkill">加密技术原理等级，负数按 0 计。</param>
    /// <param name="probMult">解码器概率倍率，负数按 0 计；无解码器为 1.0。</param>
    /// <returns>成功率，钳制到 [0, 1]。</returns>
    /// <remarks>
    /// chance = base × (1 + (s1 + s2)/30 + enc/40) × probMult，最后钳到 [0, 1]。
    /// 技能等级不单独钳上限，钳制只发生在结果上。纯函数，无副作用。
    /// </remarks>
    public static double InventionProbability(
        double? baseProbability,
        int scienceSkill1 = 0,
        int scienceSkill2 = 0,
        int encryptionSkill = 0,
        double probMult = 1.0)
    {
        var baseChance = baseProbability ?? 0.0;
        if (baseChance <= 0)
        {
            return 0.0;
        }

        var skillBonus = (Math.Max(0, scienceSkill1) + Math.Max(0, scienceSkill2)) / ScienceSkillDivisor;
        skillBonus += Math.Max(0, encryptionSkill) / EncryptionSkillDivisor;
        var chance = baseChance * (1.0 + skillBonus) * Math.Max(0.0, probMult);
        return Math.Min(1.0, Math.Max(0.0, chance));
    }

    /// <summary>一次成功发明产出的 T2 BPC 流程数。</summary>
    /// <param name="baseRuns">基础流程数。</param>
    /// <param name="decryptor">解码器；null 表示不使用。</param>
    /// <returns>基础流程 + 解码器流程修正，下限 1。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int InventionOutputRuns(int baseRuns, Decryptor? decryptor = null)
    {
        var mod = decryptor?.RunsMod ?? 0;
        return Math.Max(1, baseRuns + mod);
    }

    /// <summary>一次成功发明产出的 T2 BPC 的 (ME%, TE%)。</summary>
    /// <param name="decryptor">解码器；null 表示不使用。</param>
    /// <returns>无解码器时 (2, 4)；有解码器按修正叠加，各项下限 0。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static (int Me, int Te) InventionOutputMeTe(Decryptor? decryptor = null)
    {
        if (decryptor is null)
        {
            return (BaseInventionMe, BaseInventionTe);
        }

        var value = decryptor.Value;
        return (
            Math.Max(0, BaseInventionMe + value.MeMod),
            Math.Max(0, BaseInventionTe + value.TeMod));
    }

    /// <summary>达成目标流程所需的最少发明尝试次数。</summary>
    /// <param name="runsNeeded">需要的总流程数。</param>
    /// <param name="successRate">单次成功率（0~1）。</param>
    /// <param name="runsPerBpc">每次成功产出的流程数。</param>
    /// <returns>
    /// <c>ceil(runsNeeded / (successRate × runsPerBpc))</c>；
    /// 成功率或每次产出 ≤ 0、或目标 ≤ 0 时返回 0（表示无法估算）。
    /// </returns>
    /// <remarks>
    /// 必须用真除法后再 ceil：分母是浮点（如 0.34×10=3.4），
    /// 整数除法取整技巧会给出偏大的结果。纯函数，无副作用。
    /// </remarks>
    public static long InventionAttempts(int runsNeeded, double successRate, int runsPerBpc)
    {
        var perAttempt = Math.Max(0.0, successRate) * Math.Max(0, runsPerBpc);
        if (perAttempt <= 0)
        {
            return 0;
        }

        var need = Math.Max(0, runsNeeded);
        if (need <= 0)
        {
            return 0;
        }

        return (long)Math.Ceiling(need / perAttempt);
    }

    /// <summary>拷贝项目的总授权流程数（项目时长与材料量的计算基数）。</summary>
    /// <param name="copies">份数。</param>
    /// <param name="runsPerCopy">每份流程数，夹到 [1, 上限]。</param>
    /// <param name="maxProductionLimit">每份流程上限，小于 1 按 1 计。</param>
    /// <returns>份数（下限 1）× 每份流程（下限 1）。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static long CopyJobRuns(int copies, int runsPerCopy, int maxProductionLimit)
    {
        var cap = Math.Max(1, maxProductionLimit);
        var perCopy = Math.Min(Math.Max(1, runsPerCopy), cap);
        return (long)Math.Max(1, copies) * perCopy;
    }

    /// <summary>科学作业实际时长（秒）。</summary>
    /// <param name="baseTime">SDE 基础时长（秒）。</param>
    /// <param name="activity">活动标识，决定专属技能减免项。</param>
    /// <param name="researchSkill">研究概论等级（仅 TE 研究生效），负数按 0 计。</param>
    /// <param name="metallurgySkill">冶金学等级（仅 ME 研究生效），负数按 0 计。</param>
    /// <param name="scienceSkill">科学原理等级（仅拷贝生效），负数按 0 计。</param>
    /// <param name="advIndustrySkill">高级工业理论等级（全部科研活动生效），负数按 0 计。</param>
    /// <param name="structureTimeMod">结构时间倍率，1.0 表示无减免。</param>
    /// <returns>实际时长（秒）：base × (1 − 0.03×高级工业) × 活动技能系数 × 结构系数，各项最终 ≥ 0。</returns>
    /// <remarks>
    /// 高级工业理论对所有科研活动统一减免 3%；拷贝另有科学原理 5%、
    /// TE 研究另有研究概论 5%、ME 研究另有冶金学 5%；发明无专属技能。
    /// TE 等级不影响拷贝/发明时长。中间倍率可短暂为负、最后才夹到 0。纯函数，无副作用。
    /// </remarks>
    public static double ScienceJobTime(
        double baseTime,
        string activity,
        int researchSkill = 0,
        int metallurgySkill = 0,
        int scienceSkill = 0,
        int advIndustrySkill = 0,
        double structureTimeMod = 1.0)
    {
        var mult = 1.0 - (FormulaConstants.AdvIndustrySkillMult * Math.Max(0, advIndustrySkill));
        if (string.Equals(activity, ActivityCopying, StringComparison.Ordinal))
        {
            mult *= 1.0 - (ActivitySkillTimeMult * Math.Max(0, scienceSkill));
        }
        else if (string.Equals(activity, ActivityResearchTe, StringComparison.Ordinal))
        {
            mult *= 1.0 - (ActivitySkillTimeMult * Math.Max(0, researchSkill));
        }
        else if (string.Equals(activity, ActivityResearchMe, StringComparison.Ordinal))
        {
            mult *= 1.0 - (ActivitySkillTimeMult * Math.Max(0, metallurgySkill));
        }

        return Math.Max(0.0, baseTime) * Math.Max(0.0, mult) * Math.Max(0.0, structureTimeMod);
    }

    /// <summary>从 current 研究到 target 的累计时长（秒，未乘技能/结构）。</summary>
    /// <param name="baseFirstLevel">SDE 该研究活动的首级时长（= rank × 105）。</param>
    /// <param name="targetLevel">目标等级。</param>
    /// <param name="currentLevel">已研究到的等级。</param>
    /// <returns>
    /// rank × Σ base[i]（i = current+1 … target），逐级递增后求和；
    /// target ≤ current 时返回 0。等级夹到 [0, 表长]。
    /// </returns>
    /// <remarks>
    /// 不是「首级时长 × 目标等级」的线性外推（那样 0→10 会低估 357×）。纯函数，无副作用。
    /// </remarks>
    public static double ResearchLevelTimeSeconds(double baseFirstLevel, int targetLevel, int currentLevel = 0)
    {
        var rank = Math.Max(0.0, baseFirstLevel) / ResearchBaseRankSeconds;
        var lo = Math.Max(0, currentLevel);
        var hi = Math.Max(lo, targetLevel);
        hi = Math.Min(hi, ResearchLevelBaseSeconds.Count);
        lo = Math.Min(lo, hi);

        var total = 0L;
        for (var level = lo; level < hi; level++)
        {
            total += ResearchLevelBaseSeconds[level];
        }

        return rank * total;
    }

    /// <summary>按 Python <c>:g</c> 口径把倍率格式化成不带多余尾零的文本（InvariantCulture）。</summary>
    private static string FormatGeneral(double value) => value.ToString("G", CultureInfo.InvariantCulture);

    /// <summary>按 Python <c>+d</c> 口径格式化带符号整数（正数/零带 +，负数带 -）。</summary>
    private static string FormatSigned(int value) => (value >= 0 ? "+" : string.Empty) + value.ToString(CultureInfo.InvariantCulture);
}

/// <summary>解码器修正值（SDE typeDogma 属性 1112 概率 / 1113 ME / 1114 TE / 1124 流程上限）。</summary>
/// <param name="TypeId">解码器 type_id。</param>
/// <param name="Name">中文名称。</param>
/// <param name="ProbMult">概率倍率（× 基础成功率）。</param>
/// <param name="RunsMod">产出 BPC 流程数修正。</param>
/// <param name="MeMod">产出 BPC 的 ME 修正。</param>
/// <param name="TeMod">产出 BPC 的 TE 修正。</param>
public readonly record struct Decryptor(int TypeId, string Name, double ProbMult, int RunsMod, int MeMod, int TeMod);
