using System.Globalization;
namespace Eve.Domain.Planning;

/// <summary>甘特图的一根柱形条。</summary>
/// <param name="PlanId">计划 id。</param>
/// <param name="Name">显示名（产物名）。</param>
/// <param name="Start">起跑偏移（小时）。</param>
/// <param name="Duration">时长（小时）。</param>
/// <param name="EndText">末端预计完成时刻（本地时区 MM-dd HH:mm）。</param>
public sealed record GanttRow(long PlanId, string Name, double Start, double Duration, string EndText);

/// <summary>甘特图排期用的计划摘要。</summary>
/// <param name="PlanId">计划 id。</param>
/// <param name="ProductName">产物名。</param>
/// <param name="ProductTypeId">产物类型 id。</param>
/// <param name="Status">状态。</param>
/// <param name="CalculatedTimeSeconds">算好的总耗时（秒）；0 表示未知。</param>
/// <param name="Runs">轮数。</param>
/// <param name="Parallels">并行数。</param>
/// <param name="GroupNumber">分组号；0 表示独立计划。</param>
/// <param name="SubLevel">子项层级。</param>
/// <param name="ComponentParentTypeId">上级组件产物 id。</param>
/// <param name="RemainingSeconds">剩余秒数（仅在实际在产时有意义）。</param>
public sealed record GanttPlan(
    long PlanId,
    string? ProductName,
    int ProductTypeId,
    string? Status,
    double CalculatedTimeSeconds,
    int Runs,
    int Parallels,
    int GroupNumber,
    int SubLevel,
    int? ComponentParentTypeId,
    double? RemainingSeconds);

/// <summary>甘特图排期的纯计算。</summary>
/// <remarks>
/// <para>与 v1 的 services/plan_gantt.py 逐条对齐。排期口径三条：</para>
/// <list type="number">
/// <item><description>**已完工的行不画** —— 图上只该留「还要做的事」，否则图永远等长。</description></item>
/// <item><description>**在产的行按剩余时长画** —— 轴起点是「现在」，已经跑掉的那段不占位，
/// 于是随着时间推进整体跨度单调收窄，而不是每刷新一次就整张图右滑一遍。</description></item>
/// <item><description>**同组内子项先跑、母项接在全部子项结束之后** —— 母项依赖子项产出，
/// 不能一起开跑。跨组不串行（不同产品各自从 0 起）。</description></item>
/// </list>
/// </remarks>
public static class PlanGantt
{
    /// <summary>轴上限的取整粒度（小时）。</summary>
    /// <remarks>24（整天）：横轴刻度按日期走，不取整到整天的话末端刻度会落在轴外。</remarks>
    public const int AxisGranularity = 24;

    /// <summary>空数据时的轴上限。</summary>
    public const int DefaultMaxHours = 48;

    /// <summary>耗时缺失时的兜底：每流程每并行按 2 小时估。</summary>
    public const double FallbackHoursPerRun = 2;

    /// <summary>把计划列表排成按 BOM 依赖串行的甘特条。</summary>
    /// <param name="plans">计划摘要。</param>
    /// <param name="now">当前时刻。</param>
    /// <param name="localOffset">本地时区相对 UTC 的偏移。</param>
    /// <returns>柱形条，按计划树序。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static IReadOnlyList<GanttRow> BuildRows(
        IEnumerable<GanttPlan> plans,
        DateTimeOffset now,
        TimeSpan localOffset)
    {
        ArgumentNullException.ThrowIfNull(plans);

        var bars = new List<Bar>();
        foreach (var plan in plans)
        {
            var status = (plan.Status ?? string.Empty).ToLowerInvariant();

            // 做完的不再占横向空间，否则图永远等长。
            if (status is "completed" or "done")
            {
                continue;
            }

            var hours = plan.CalculatedTimeSeconds > 0
                ? plan.CalculatedTimeSeconds / 3600.0
                : plan.Runs * plan.Parallels * FallbackHoursPerRun;

            // 在产只画剩下的：已经跑掉的那段不占位。
            if (status is "in_progress" or "running" && plan.RemainingSeconds is not null)
            {
                hours = Math.Max(plan.RemainingSeconds.Value / 3600.0, 0);
            }

            bars.Add(new Bar(plan, 0, hours));
        }

        ApplyDependencies(bars);

        return bars.Select(bar => new GanttRow(
            bar.Plan.PlanId,
            string.IsNullOrWhiteSpace(bar.Plan.ProductName)
                ? $"计划#{bar.Plan.PlanId}"
                : bar.Plan.ProductName,
            bar.Start,
            bar.Duration,
            EndTimeText(bar.Plan, bar.Start + bar.Duration, now, localOffset))).ToList();
    }

    /// <summary>时间轴上限：覆盖最右侧柱形条，向上取整到粒度倍数。</summary>
    /// <param name="rows">柱形条。</param>
    /// <returns>轴上限（小时）。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int MaxHours(IReadOnlyList<GanttRow> rows)
    {
        ArgumentNullException.ThrowIfNull(rows);

        var longest = rows.Count == 0
            ? DefaultMaxHours
            : (int)Math.Max(DefaultMaxHours, rows.Max(r => r.Duration + r.Start));

        longest = Math.Max(longest, AxisGranularity);
        return (longest + AxisGranularity - 1) / AxisGranularity * AxisGranularity;
    }

    /// <summary>算柱形条末端的预计完成时刻。</summary>
    /// <param name="plan">计划。</param>
    /// <param name="endHours">结束偏移（小时）。</param>
    /// <param name="now">当前时刻。</param>
    /// <param name="localOffset">本地时区偏移。</param>
    /// <returns>本地时区的 MM-dd HH:mm。</returns>
    /// <remarks>
    /// <para>在产给**真实 ETA**（现在 + 剩余时长）；其余按「现在开工」推算。</para>
    /// <para>**必须换算到本地时区**：库里 started_at 是 naive UTC，
    /// 直接显示会差一个时区 —— 用户看到的 ETA 会莫名其妙少几小时。</para>
    /// </remarks>
    public static string EndTimeText(GanttPlan plan, double endHours, DateTimeOffset now, TimeSpan localOffset)
    {
        ArgumentNullException.ThrowIfNull(plan);

        var status = (plan.Status ?? string.Empty).ToLowerInvariant();
        if (status is "in_progress" or "running" && plan.RemainingSeconds is not null)
        {
            var eta = now + TimeSpan.FromSeconds(plan.RemainingSeconds.Value);
            return eta.ToOffset(localOffset).ToString("MM-dd HH:mm", CultureInfo.InvariantCulture);
        }

        var local = (now + TimeSpan.FromHours(endHours)).ToOffset(localOffset);
        return local.ToString("MM-dd HH:mm", CultureInfo.InvariantCulture);
    }

    /// <summary>同组内按上级组件建依赖边：父项 start = max(子项 end)。</summary>
    /// <param name="bars">柱形条（就地修改）。</param>
    /// <remarks>
    /// <para>子项都是叶子 → 从 0 起跑；每一层的父项被推到子项结束之后。</para>
    /// <para>**用松弛迭代而不是递归**：BOM 层数未知，迭代天然能容忍环（轮数上界 = 行数）。
    /// **跨组不串行** —— 不同 group 是不同产品，各自从 0 起。</para>
    /// </remarks>
    private static void ApplyDependencies(List<Bar> bars)
    {
        foreach (var group in bars.GroupBy(b => b.Plan.GroupNumber))
        {
            // 独立计划（无分组）：各自从 0 起跑。
            if (group.Key == 0)
            {
                continue;
            }

            var members = group.ToList();
            var byTypeId = members
                .GroupBy(m => m.Plan.ProductTypeId)
                .ToDictionary(g => g.Key, g => g.First());
            var mother = members.FirstOrDefault(m => m.Plan.SubLevel == 0);

            for (var iteration = 0; iteration < members.Count; iteration++)
            {
                var changed = false;

                foreach (var bar in members)
                {
                    var parent = ParentRow(bar, byTypeId, mother);
                    if (parent is null)
                    {
                        continue;
                    }

                    var end = bar.Start + bar.Duration;
                    if (end > parent.Start)
                    {
                        parent.Start = end;
                        changed = true;
                    }
                }

                if (!changed)
                {
                    break;
                }
            }
        }
    }

    /// <summary>行的前驱（同组内上级组件指向的那一行）。</summary>
    /// <param name="bar">当前行。</param>
    /// <param name="byTypeId">产物类型 id → 行。</param>
    /// <param name="mother">该组母项。</param>
    /// <returns>前驱行；母项自己或找不到时为 null。</returns>
    /// <remarks>缺失 / 指回自己 → 回退该组的母项；母项自己 → 没有前驱。纯函数。</remarks>
    private static Bar? ParentRow(Bar bar, Dictionary<int, Bar> byTypeId, Bar? mother)
    {
        var parentTypeId = bar.Plan.ComponentParentTypeId;
        var parent = parentTypeId is not null && byTypeId.TryGetValue(parentTypeId.Value, out var found)
            ? found
            : mother;

        return ReferenceEquals(parent, bar) ? null : parent;
    }

    private sealed class Bar(GanttPlan plan, double start, double duration)
    {
        public GanttPlan Plan { get; } = plan;

        public double Start { get; set; } = start;

        public double Duration { get; } = duration;
    }
}