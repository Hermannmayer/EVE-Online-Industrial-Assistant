using Eve.Domain.Formulas;

namespace Eve.Domain.Planning;

/// <summary>计划行的聚合视图：只有聚合算法真正用到的字段。</summary>
/// <param name="ProductTypeId">产出物类型 ID。</param>
/// <param name="ChildLevel">子项层级；0 = 母项，&gt; 0 = 子项产线。</param>
/// <param name="Status">状态（completed / done 表示已完工）。</param>
/// <param name="Runs">字面轮数；**0 就是 0**，不兜成 1。</param>
/// <param name="Parallels">并行产线数；缺省 1。</param>
/// <param name="MeLevel">材料效率等级。</param>
public readonly record struct PlanAggregateRow(
    int ProductTypeId,
    int ChildLevel,
    string? Status,
    int Runs,
    int Parallels,
    int MeLevel);

/// <summary>生产计划聚合的纯计算：自制覆盖判定、总作业数、逐线取整的采购需求。</summary>
/// <remarks>三个函数各自对应 v1 的一处真实缺陷修复，注释里保留了原始案例。</remarks>
public static class PlanAggregation
{
    /// <summary>会被「自制」覆盖的产物 id：未完工的子项产线的产物。</summary>
    /// <param name="plans">计划行。</param>
    /// <returns>由子项产线自制、因此不该计入待采购的产物 id 集合。</returns>
    /// <remarks>
    /// <para>
    /// **必须传全量计划，不能传「备料中」那一份。** 调用方为了口径统一常把计划筛成
    /// <c>materials_ready &amp;&amp; pending</c>（ready/running 的材料已扣库存，计入会虚高），
    /// 而子项产线往往**正在生产中** —— 拿筛过的列表算，子线就「不存在」了，
    /// 它的产物会被当成待采购再买一遍。
    /// </para>
    /// <para>
    /// 原始案例：用户报「电磁发生器已在生产、采购却仍报缺 2504」，就是母项待生产、子线生产中。
    /// 完工（completed/done）的不算：那时产出已入库，母项需求按库存扣即可；
    /// 若产出落在别的机库扣不到，如实报缺比「一律不买」更安全。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static IReadOnlySet<int> SelfMadeTypeIds(IEnumerable<PlanAggregateRow> plans)
    {
        ArgumentNullException.ThrowIfNull(plans);

        var result = new HashSet<int>();
        foreach (var plan in plans)
        {
            if (plan.ProductTypeId == 0 || plan.ChildLevel <= 0)
            {
                continue;
            }

            var status = plan.Status?.ToLowerInvariant();
            if (status is "completed" or "done")
            {
                continue;
            }

            result.Add(plan.ProductTypeId);
        }

        return result;
    }

    /// <summary>计划的**字面**总作业数 = runs × parallels。</summary>
    /// <param name="plan">计划行。</param>
    /// <returns>总作业数；runs=0 时返回 0。</returns>
    /// <remarks>
    /// <para>
    /// **注意：本函数与 <see cref="PlanDecomposition.CollectParentNeeds"/> 对 runs=0 的处理不同，这是有意的。**
    /// v1 里就是两套口径：<c>_plan_total_runs</c> 写 <c>or 0</c>（为修「采购 7000 万但界面说已满足」），
    /// 而 <c>parent_needs</c> 写 <c>or 1</c>（那条路径从没被这个 bug 报告过）。
    /// 统一成任一种都会偏离 v1 的另一处行为，所以两处各自保留原样并在此互相引用，
    /// 让读代码的人一眼看到分歧在哪、为什么。
    /// </para>
    /// <para>
    /// <c>runs=0</c> 就是 0，**不兜成 1**：那样的产线消耗 0 材料、产出 0 产品，
    /// 不该往待采购里塞任何需求。
    /// 以前三处各自写 <c>or 1</c>，这种计划被当成「1 轮 × 并行数」算料，
    /// 报出一份没人消耗的需求，与计划表的「库存够」自相矛盾
    /// （原始案例：用户报「提示采购 7000 万、界面却显示已满足」）。
    /// <c>parallels</c> 缺省仍是 1（并行数没有「0 台」这种状态）。纯函数，无副作用。
    /// </remarks>
    public static long TotalRuns(PlanAggregateRow plan)
        => (long)Math.Max(plan.Runs, 0) * Math.Max(plan.Parallels, 1);

    /// <summary>一条制造配方的采购需求 = **逐线各自整批取整再求和**。</summary>
    /// <param name="quantity">蓝图基础材料量。</param>
    /// <param name="wastefactor">浪费因子。</param>
    /// <param name="meLevel">材料效率等级。</param>
    /// <param name="runs">每条线的轮数。</param>
    /// <param name="parallels">并行线数。</param>
    /// <returns>该配方需要的材料总数。</returns>
    /// <remarks>
    /// <para>
    /// 每条并行线在 EVE 里是**独立作业**（一条线一张蓝图），取整只作用于单个作业：
    /// <c>Σ ceil(qty × runs × (100-ME)/100 × 减免)</c>；均匀线时即
    /// <c>ceil(...) × parallels</c>。
    /// </para>
    /// <para>
    /// **不能**把 <c>runs × parallels</c> 当成一个作业整批取整 —— 那会抹掉每条线各自的尾数、
    /// **少要货**。原始案例：计划 477「咒逐级」runs=1/parallels=6/ME3，
    /// 聚变推进器整批 175、逐线 30×6=180；按 175 采购后逐条启动，第 6 条误报缺 5（25/30）。
    /// 同一批受影响的还有 线性护盾 88→90、纳米电子 961→966、超立方 350→354。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static long ManufacturingNeed(int quantity, int wastefactor, int meLevel, int runs, int parallels)
        => (long)ManufacturingFormulas.CalcMaterialForRuns(quantity, meLevel, Math.Max(1, runs), 1.0, wastefactor)
            * Math.Max(1, parallels);
}
