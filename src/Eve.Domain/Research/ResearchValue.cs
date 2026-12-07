namespace Eve.Domain.Research;

/// <summary>
/// 蓝图研究收益：把 ME 提一级省下的料折成每小时多少钱。纯函数，不碰数据库与 UI。
/// 与 <c>services/research_calculator</c>（算成本）互补；基础用量与材料单价由调用方传入。
/// </summary>
public static class ResearchValue
{
    /// <summary>默认「值得研究」的门槛：每小时省下的 ISK 低于该值就不值得占研究槽。</summary>
    public const double DefaultIskPerHour = 1_000_000.0;

    /// <summary>ME 上限（EVE 当前上限是 10）。</summary>
    public const int MaxMeLevel = 10;

    /// <summary>按 ME 折算单次材料用量。</summary>
    /// <param name="perRun">ME 折算前的原始用量。</param>
    /// <param name="meLevel">材料效率等级，越界按边界钳制，不抛异常。</param>
    /// <returns>折算后的用量；<paramref name="perRun"/> ≤ 0 时返回 0。</returns>
    /// <remarks>结果为 ceil(base × (100 − ME) / 100) 且至少为 1。纯函数，无副作用。</remarks>
    public static int ApplyMe(int perRun, int meLevel)
    {
        if (perRun <= 0)
        {
            return 0;
        }

        var me = Math.Clamp(meLevel, 0, MaxMeLevel);
        if (me == 0)
        {
            return perRun;
        }

        // 先转 long 再乘：Python 的 int 是任意精度，C# 的 int32 在 base_qty 很大时会溢出
        // （1e9 × 90 超出 int32 上限，黄金向量 me_saving#009 抓到过）。
        return Math.Max(1, (int)Math.Ceiling((long)perRun * (100 - me) / 100.0));
    }

    /// <summary>从 <paramref name="fromMe"/> 提到 <paramref name="toMe"/> 省下的材料数量。</summary>
    /// <param name="baseQty">单次运行的原始材料用量（ME 0 的量）。</param>
    /// <param name="fromMe">起始 ME 等级。</param>
    /// <param name="toMe">目标 ME 等级。</param>
    /// <returns>省下的数量；目标不大于起点时返回 0（**不返回负数**）。</returns>
    /// <remarks>返回 0 而不是负数，是因为调用方拿它乘单价，负数会把「研究」算成「亏钱」。纯函数。</remarks>
    public static int MeSaving(int baseQty, int fromMe, int toMe)
    {
        if (toMe <= fromMe)
        {
            return 0;
        }

        return Math.Max(0, ApplyMe(baseQty, fromMe) - ApplyMe(baseQty, toMe));
    }

    /// <summary>逐级算研究收益。</summary>
    /// <param name="baseQty">单次运行的原始材料用量（ME 0 的量）。</param>
    /// <param name="unitPrice">该材料单价；null 表示没价。</param>
    /// <param name="hoursPerLevel">每级研究耗时（小时）；null 或非正表示时长未知。</param>
    /// <param name="fromLevel">起始等级，以下不再计算（已研究过的等级没有边际收益）。</param>
    /// <param name="toLevel">目标等级。</param>
    /// <returns>按等级升序的步骤；<paramref name="baseQty"/> ≤ 0 或目标不大于起点时返回空。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static IReadOnlyList<ResearchStep> ResearchSteps(
        int baseQty,
        double? unitPrice,
        double? hoursPerLevel,
        int fromLevel = 0,
        int toLevel = MaxMeLevel)
    {
        if (baseQty <= 0)
        {
            return [];
        }

        var start = Math.Clamp(fromLevel, 0, MaxMeLevel);
        var stop = Math.Clamp(toLevel, 0, MaxMeLevel);
        if (stop <= start)
        {
            return [];
        }

        var hours = hoursPerLevel is > 0 ? hoursPerLevel : null;
        var price = unitPrice;

        var steps = new List<ResearchStep>(stop - start);
        for (var level = start + 1; level <= stop; level++)
        {
            var savedQty = MeSaving(baseQty, level - 1, level);

            // v1 口径：没价 → saved_isk 为 null；有价但没省料 → 0.0（不是 null）。
            double? savedIsk = price is null
                ? null
                : savedQty * price.Value;

            var iskPerHour = savedIsk is not null && hours is not null
                ? savedIsk.Value / hours.Value
                : (double?)null;

            steps.Add(new ResearchStep(level, savedQty, savedIsk, iskPerHour));
        }

        return steps;
    }

    /// <summary>值得研究到的**最高**等级。</summary>
    /// <param name="steps">逐级收益，通常来自 <see cref="ResearchSteps"/>。</param>
    /// <param name="threshold">门槛，默认 <see cref="DefaultIskPerHour"/>。</param>
    /// <returns>最后一级「边际收益 ≥ 门槛」的等级；一级都不达标时返回 null。</returns>
    /// <remarks>
    /// 返回 null 而不是 0：0 会被误读成「已经是 0 级」。纯函数，无副作用。
    /// </remarks>
    public static int? BestTarget(IEnumerable<ResearchStep> steps, double threshold = DefaultIskPerHour)
    {
        ArgumentNullException.ThrowIfNull(steps);

        int? target = null;
        foreach (var step in steps)
        {
            if (step.IskPerHour is null || step.IskPerHour.Value < threshold)
            {
                continue;
            }

            target = step.Level;
        }

        return target;
    }
}

/// <summary>把 ME 从 <c>Level - 1</c> 提到 <c>Level</c> 的一级研究收益。</summary>
/// <param name="Level">目标等级。</param>
/// <param name="SavedQty">这一级省下的材料数量（≥ 0）。</param>
/// <param name="SavedIsk">折合 ISK；没价时为 null。</param>
/// <param name="IskPerHour">每小时收益；时长缺失/非正或没价时为 null。</param>
public readonly record struct ResearchStep(int Level, int SavedQty, double? SavedIsk, double? IskPerHour)
{
    /// <summary>是否达到默认门槛（null 一律不算值得）。</summary>
    public bool WorthIt => IskPerHour is not null && IskPerHour.Value >= ResearchValue.DefaultIskPerHour;
}
