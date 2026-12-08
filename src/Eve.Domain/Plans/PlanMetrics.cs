using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Domain.Formulas;

namespace Eve.Domain.Plans;

/// <summary>拆解子项的自制成本口径：**单件制造价** + 子项产线**自己产出的数量**。</summary>
/// <param name="UnitCost">子项单件自制成本。</param>
/// <param name="CoveredQty">
/// 该单价能覆盖的件数；<see langword="null"/> 表示调用方拿不到产出量 → 消费方退回旧口径
/// （等价于「产出量 = 母项需求」）。
/// </param>
/// <remarks>
/// <para>
/// 为什么不是「整条产线总价」：子项产线排的是**净需求**（v1 <c>plan_rebuild.plan_net_runs</c>
/// 会先扣掉母项机库里已有的成品库存），所以「产出量」通常**小于**母项的材料需求 ——
/// 实测紫外晶体 XL（计划 385）需求 1368、产出 1310（差的 58 件在库存里）。
/// </para>
/// <para>
/// 旧口径只传整线总价、消费方一律当成「覆盖母项全部需求」，等于把那 58 件当 0 成本：
/// 既让单件价偏低（701,615,501.12 ÷ 1368 = 512,876.83，而子项真实单件 535,584.35），
/// 又让个人口径的总成本偏低。这里把两个数都带出来，由消费方按
/// 「<c>min(需求, 产出量)</c> 件按单件制造价 + 缺口按库存/市价」结算。
/// </para>
/// </remarks>
public readonly record struct SubitemCost(double UnitCost, double? CoveredQty);

/// <summary>母项材料表里的一行：每轮用量、整批需求与两个价格口径。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="QtyPerRun">单轮用量（已计 ME 与结构减免）。</param>
/// <param name="TotalQty">
/// 整批取整后的量；<see langword="null"/> 表示调用方没算过 → 回退 <c>QtyPerRun × 总倍数</c>
/// （旧口径，见 v1 <c>plan_execution.material_requirements</c>）。
/// </param>
/// <param name="UnitPrice">市场单价（已乘价格系数）。</param>
/// <param name="BaseQty">蓝图基础量（ME0 口径），供整批取整时重算。</param>
/// <param name="Wastefactor">浪费因子（v1 SQL 的 COALESCE(wastefactor, 10)）。</param>
public readonly record struct PlanMaterialLine(
    int TypeId,
    double QtyPerRun,
    double? TotalQty,
    double UnitPrice,
    int BaseQty,
    int Wastefactor);

/// <summary>库存成本映射的一项：某材料的在手数量与入库单价。</summary>
/// <param name="Quantity">在手数量。</param>
/// <param name="CostPrice">入库单价（个人口径的成本基准）。</param>
public readonly record struct InventoryCostEntry(double Quantity, double CostPrice);

/// <summary>计划级汇总的入参：单轮收入/费用、材料明细、轮数与并行数。</summary>
/// <param name="RevenuePerRun">单轮收入（未取整）。</param>
/// <param name="FeesPerRun">单轮各项费用合计（未取整；**不含** research_cost）。</param>
/// <param name="Materials">材料明细（带整批量时用精确口径）。</param>
/// <param name="Runs">轮数。</param>
/// <param name="Parallels">并行产线数。</param>
/// <param name="BlueprintMe">计划级 ME 等级（整批取整的基数）。</param>
/// <param name="StructureMaterialSaving">结构材料减免倍率，1.0 表示无减免。</param>
/// <param name="ProfitPerRun">单轮利润（未取整；含 research_cost）。</param>
/// <param name="MaterialCostPerRun">单轮材料成本（未取整，breakdown 里的值）。</param>
/// <param name="HoursPerRun">
/// 单轮工时（小时）。**优先传未取整秒数换算**：展示值是 round 到 2 位的，
/// 直接乘 runs 会把 ±18 秒/轮的量化误差放大（v1 BL-014）。
/// </param>
public sealed record PlanMetricsInput(
    double RevenuePerRun,
    double FeesPerRun,
    IReadOnlyList<PlanMaterialLine> Materials,
    int Runs,
    int Parallels,
    int BlueprintMe,
    double StructureMaterialSaving,
    double ProfitPerRun,
    double MaterialCostPerRun,
    double HoursPerRun)
{
    /// <summary>总倍数 = max(runs,1) × max(parallels,1)（v1 <c>total_mult</c>）。</summary>
    public long TotalMultiplier => (long)Math.Max(Runs, 1) * Math.Max(Parallels, 1);
}

/// <summary>计划级汇总结果：字段与 v1 <c>calculate_total_metrics</c> 的 <c>total_*</c> 键一一对应。</summary>
/// <param name="MaterialCost">整批材料成本（逐线整批取整后求和 × 单价）。</param>
/// <param name="Profit">整批利润。</param>
/// <param name="MarginPercent">整批利润率（百分数）。</param>
/// <param name="TimeHours">总工时（小时）。</param>
/// <param name="TimeSeconds">总秒数（未取整；写库用它，避免二次取整）。</param>
/// <param name="IskPerHour">每小时收益。</param>
/// <param name="DailyOutput">日产出。</param>
/// <param name="Revenue">总收入。</param>
/// <param name="Fees">总费用；v1 的单次路径**不含** research_cost，故此处不单独暴露。</param>
/// <param name="Materials">带整批量的材料明细（新列表，绝不改入参）。</param>
public sealed record PlanTotals(
    double MaterialCost,
    double Profit,
    double MarginPercent,
    double TimeHours,
    double TimeSeconds,
    double IskPerHour,
    double DailyOutput,
    double Revenue,
    double Fees,
    IReadOnlyList<PlanMaterialLine> Materials);

/// <summary>科研作业成本结果（拷贝 / 发明 / 研究共用）。</summary>
/// <param name="MaterialCost">材料成本。</param>
/// <param name="Fee">安装费。</param>
/// <param name="TotalCost">合计成本（发明另加输入 BPC 成本）。</param>
/// <param name="Materials">按作业次数算好的材料总量，供下游直接采购，**不再乘倍数**。</param>
/// <param name="JobCount">作业次数（发明 = 尝试次数、拷贝 = 总授权流程、研究 = 目标级数）。</param>
/// <param name="OutputRuns">产出流程数；研究的材料成本与它无关。</param>
/// <param name="ExpectedRuns">概率期望产出（发明专用；其余等于 <paramref name="OutputRuns"/>）。</param>
/// <param name="MaxOutputRuns">全成功上限（发明专用）。</param>
/// <param name="BpcUnitCost">单张 BPC 成本（产出为 0 时 0）。</param>
/// <param name="SuccessRate">成功率（仅发明有意义；其余为 1）。</param>
/// <param name="RunsPerBpc">每张 BPC 的流程数（仅发明/拷贝有意义）。</param>
/// <param name="InputBpcCost">输入 BPC 成本（仅发明）。</param>
/// <param name="IsActual">产出是否为用户回填的实际值。</param>
public sealed record SciencePlanCost(
    double MaterialCost,
    double Fee,
    double TotalCost,
    IReadOnlyList<(int TypeId, int Quantity)> Materials,
    long JobCount,
    long OutputRuns,
    double ExpectedRuns,
    long MaxOutputRuns,
    double BpcUnitCost,
    double SuccessRate,
    int RunsPerBpc,
    double InputBpcCost,
    bool IsActual);

/// <summary>
/// 计划指标计算：计划级汇总、个人利润率、子项自制成本折算、科研作业成本。
/// </summary>
/// <remarks>
/// <para>
/// 移植自 v1 <c>services/plan_metrics.py</c>（576 行）与 <c>scoring_service.py</c> 的
/// <c>calculate_total_metrics</c> / <c>combine_per_line</c> 两段。**全部纯函数**：
/// 输入是数据结构，输出是指标，不碰数据库也不读时钟 —— 只有这样才能拿黄金向量逐项验证。
/// </para>
/// <para>
/// 数值口径逐条对齐 v1，包括每个字段的 <c>round()</c> 位置。取整一律用 .NET 默认的
/// 银行家舍入（<see cref="MidpointRounding.ToEven"/>），与 Python <c>round()</c> 逐位一致；
/// 用 <c>AwayFromZero</c> 会在中点偏大（实测 0.125：Python 给 0.12，AwayFromZero 给 0.13）。
/// </para>
/// </remarks>
public static class PlanMetrics
{
    /// <summary>库存够用时全按库存成本，不够则「库存部分 + 缺口按市价」。</summary>
    /// <param name="need">这批料要多少。</param>
    /// <param name="unitPrice">市场单价。</param>
    /// <param name="stockQty">在手数量。</param>
    /// <param name="stockCost">入库单价。</param>
    /// <returns>个人口径的材料成本。</returns>
    /// <remarks>
    /// <para>
    /// 关键口径：**库存富余不折现、缺口按市价补齐**。三档分支与 v1 完全一致，
    /// 不合并成 <c>need × min(...)</c> 之类的写法 —— 那样在 <paramref name="stockQty"/> 为负或
    /// 为 0 时语义会漂移（库存 0 与「没有库存记录」在这里是同一档，都按市价）。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static double CostForNeed(double need, double unitPrice, double stockQty, double stockCost)
    {
        if (stockQty >= need)
        {
            return need * stockCost;
        }

        if (stockQty > 0)
        {
            return (stockQty * stockCost) + ((need - stockQty) * unitPrice);
        }

        return need * unitPrice;
    }

    /// <summary>把单轮明细缩放成整批需求量（对整批取一次整，不是逐轮取整再乘）。</summary>
    /// <param name="material">材料明细行。</param>
    /// <param name="totalRuns">作业次数。</param>
    /// <param name="meLevel">材料效率等级。</param>
    /// <param name="structureMatSaving">结构材料减免倍率。</param>
    /// <returns>整批需求量；基础量 ≤ 0 时 0。</returns>
    /// <remarks>
    /// 走 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/> 而不是自己 <c>Math.Ceiling</c>：
    /// 那个函数是「一批要多少料」的单一定义处（含单件材料豁免 ME）。
    /// v1 曾因两条路径各自取整而让同一张蓝图要出不同的料。纯函数，无副作用。
    /// </remarks>
    public static int MaterialTotalForRuns(PlanMaterialLine material, int totalRuns, int meLevel, double structureMatSaving)
    {
        if (material.BaseQty <= 0)
        {
            return 0;
        }

        return ManufacturingFormulas.CalcMaterialForRuns(
            material.BaseQty,
            meLevel,
            Math.Max(1, totalRuns),
            structureMatSaving,
            material.Wastefactor);
    }

    /// <summary>计划级汇总：把单轮评分缩放成整批总量（v1 <c>calculate_total_metrics</c>）。</summary>
    /// <param name="input">单轮收入/费用/材料、轮数与并行数。</param>
    /// <returns>整批材料成本、利润、利润率、工时、时均收益、日产。</returns>
    /// <remarks>
    /// <para>
    /// 三处**不能简化**的口径：
    /// </para>
    /// <para>
    /// ① 材料**逐线（逐作业）取整再求和**：每条并行线在 EVE 里是独立作业，材料效率的取整
    /// 只作用于单个作业。把 <c>runs × parallels</c> 当成**一个作业**整批取整会抹掉每条线各自的尾数、
    /// 系统性少要货 —— 实测计划 477「咒逐级」（runs=1/parallels=6/ME3，聚变推进器 base=30）：
    /// 整批 175 / 逐线 30×6=180。按 175 采购后逐条启动，第 6 条会误报缺 5。
    /// </para>
    /// <para>
    /// ② 利润用**增量式**重算：只把材料省下的那部分加回去。不能自己拼
    /// <c>材料 + 费用</c> —— <see cref="PlanMetricsInput.FeesPerRun"/> 里**没有** research_cost，
    /// 那是在评分链路末尾才加进去的，自己拼会让 T2/T3（拷贝/发明）计划的利润虚高
    /// <c>research_cost × 倍数</c>。
    /// </para>
    /// <para>
    /// ③ 利润率随材料口径一起重算。以前「比值不变」是因为各项都线性；材料不再线性，
    /// 再沿用单轮 margin 就会与新的利润对不上。纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static PlanTotals CalculateTotals(PlanMetricsInput input)
    {
        ArgumentNullException.ThrowIfNull(input);

        var runsOnly = Math.Max(input.Runs, 1);
        var parallels = Math.Max(input.Parallels, 1);
        var totalMultiplier = input.TotalMultiplier;

        // 逐线整批取整：每条并行线各算一次整批量，再横向相加。
        var materials = new List<PlanMaterialLine>(input.Materials.Count);
        var totalMaterialCost = 0.0;
        foreach (var material in input.Materials)
        {
            var perLineBatch = MaterialTotalForRuns(material, runsOnly, input.BlueprintMe, input.StructureMaterialSaving);
            var totalQty = (double)perLineBatch * parallels;
            var scaled = material with { TotalQty = totalQty };
            materials.Add(scaled);
            totalMaterialCost += totalQty * material.UnitPrice;
        }

        var totalProfit = (input.ProfitPerRun * totalMultiplier)
            + ((input.MaterialCostPerRun * totalMultiplier) - totalMaterialCost);

        var totalTimeHours = input.HoursPerRun * runsOnly;
        var totalIskPerHour = totalTimeHours > 0 ? totalProfit / totalTimeHours : 0.0;
        var dailyOutput = input.HoursPerRun > 0 ? 24.0 / input.HoursPerRun * parallels : 0.0;

        var totalRevenue = input.RevenuePerRun * totalMultiplier;
        var totalCost = totalRevenue - totalProfit;
        var totalMargin = totalCost > 0 ? totalProfit / totalCost * 100.0 : 0.0;

        return new PlanTotals(
            Round2(totalMaterialCost),
            Round2(totalProfit),
            Round2(totalMargin),
            Round2(totalTimeHours),
            totalTimeHours * 3600.0,
            Round2(totalIskPerHour),
            Round1(dailyOutput),
            Round2(totalRevenue),
            Round2(input.FeesPerRun * totalMultiplier),
            materials);
    }

    /// <summary>逐线汇总：并行产线各按自己绑定蓝图的 ME/TE 结算（v1 <c>combine_per_line</c>）。</summary>
    /// <param name="perLine">各条并行线的单轮评分（至少一条）。</param>
    /// <param name="runs">每条线的轮数。</param>
    /// <returns>计划级汇总。</returns>
    /// <remarks>
    /// <para>
    /// 并行产线**同时开跑**，故：材料/作业费/收入/利润 → **Σ 各线**；
    /// 生产时长 → **max**（取最慢那条）；日产出 → Σ(24 / hours_i)；
    /// 利润率 → Σ利润 / Σ总成本（与单线的 <c>profit / total_cost</c> 同式，均匀时等价）。
    /// </para>
    /// <para>
    /// **单次路径的 <c>hours × runs</c> 是它的均匀特例**：因此这里刻意不复用
    /// <see cref="CalculateTotals"/>，否则三条线里最慢那条的时长会被平均掉。
    /// 纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static PlanTotals CombinePerLine(IReadOnlyList<PlanMetricsInput> perLine, int runs = 1)
    {
        ArgumentNullException.ThrowIfNull(perLine);

        // 空列表没��「最慢那条」可取：材料/收入/时长为 0，而不是抛异常 ——
        // 调用方在计划没有绑定任何产线时仍要拿到一行可显示的空值。
        if (perLine.Count == 0)
        {
            return new PlanTotals(0, 0, 0, 0, 0, 0, 0, 0, 0, []);
        }

        var runsCount = Math.Max(runs, 1);
        var totalMultiplier = perLine.Count * runsCount;

        var totalMaterialCost = 0.0;
        var oldMaterialCost = 0.0;
        var totalRevenue = 0.0;
        var totalFees = 0.0;
        var totalProfit = 0.0;
        var maxHours = 0.0;
        var dailyOutput = 0.0;
        var merged = new Dictionary<int, PlanMaterialLine>();

        foreach (var line in perLine)
        {
            oldMaterialCost += line.MaterialCostPerRun;
            totalRevenue += line.RevenuePerRun;
            totalFees += line.FeesPerRun;
            totalProfit += line.ProfitPerRun;
            maxHours = Math.Max(maxHours, line.HoursPerRun);
            if (line.HoursPerRun > 0)
            {
                dailyOutput += 24.0 / line.HoursPerRun;
            }

            foreach (var material in line.Materials)
            {
                // 各线**各自整批取整**再求和：每条并行线是独立作业、各带自己的 ME。
                var batch = MaterialTotalForRuns(material, runsCount, line.BlueprintMe, line.StructureMaterialSaving);
                if (merged.TryGetValue(material.TypeId, out var existing))
                {
                    merged[material.TypeId] = existing with
                    {
                        QtyPerRun = existing.QtyPerRun + material.QtyPerRun,
                        TotalQty = (existing.TotalQty ?? 0) + batch,
                    };
                }
                else
                {
                    merged[material.TypeId] = material with { TotalQty = batch };
                }
            }
        }

        oldMaterialCost *= runsCount;
        totalRevenue *= runsCount;
        totalFees *= runsCount;

        foreach (var material in merged.Values)
        {
            totalMaterialCost += (material.TotalQty ?? 0) * material.UnitPrice;
        }

        // 增量式：只把材料省下的部分加回去，其余项（含 research_cost）自动保留。
        var grandProfit = (totalProfit * runsCount) + (oldMaterialCost - totalMaterialCost);
        var grandHours = maxHours * runsCount;
        var grandCost = totalRevenue - grandProfit;

        return new PlanTotals(
            Round2(totalMaterialCost),
            Round2(grandProfit),
            grandCost > 0 ? Round2(grandProfit / grandCost * 100.0) : 0.0,
            Round2(grandHours),
            grandHours * 3600.0,
            grandHours > 0 ? Round2(grandProfit / grandHours) : 0.0,
            Round1(dailyOutput),
            Round2(totalRevenue),
            Round2(totalFees),
            [.. merged.Values.OrderBy(static material => material.TypeId)]);
    }

    /// <summary>个人利润率（%）：材料按「库存成本 + 缺口市价」计，子项自制件按自制单件价。</summary>
    /// <param name="input">单轮收入/费用/材料、轮数与并行数。</param>
    /// <param name="inventory">库存成本映射：材料 type_id → 在手量与入库单价。</param>
    /// <param name="costOverrides">子项自制件的成本覆盖：材料 type_id → 自制成本口径。</param>
    /// <param name="fallbackMargin">无材料或缺收入时的回退值（v1 传的是市场 margin）。</param>
    /// <returns>两位小数的个人利润率；不可计算时返回 <paramref name="fallbackMargin"/>。</returns>
    /// <remarks>
    /// <para>
    /// 与市场利润率的唯一区别是材料单价：这里「自己仓库里有的料按入库价、缺的按市价」。
    /// **无库存时结果与市场利润率在 2 位小数内严格相等** —— 这条性质是它可信的前提，
    /// 一旦不等就说明两条链路的材料量口径分叉了。
    /// </para>
    /// <para>
    /// 子项自制件：覆盖到的那部分按子项单件制造价，**缺口仍按库存/市价**。
    /// 这里不吞异常：v1 那个 <c>except</c> 兜底是为了在 Qt 线程里不让单条计划崩掉整批重算，
    /// 纯函数层没有那个理由 —— 让调用方看到真实故障比返回一个假的 market margin 好。
    /// 纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static double CalculatePersonalMargin(
        PlanMetricsInput input,
        IReadOnlyDictionary<int, InventoryCostEntry> inventory,
        IReadOnlyDictionary<int, SubitemCost>? costOverrides = null,
        double fallbackMargin = 0.0)
    {
        ArgumentNullException.ThrowIfNull(input);
        ArgumentNullException.ThrowIfNull(inventory);

        if (input.Materials.Count == 0 || input.RevenuePerRun <= 0)
        {
            return fallbackMargin;
        }

        var totalMultiplier = input.TotalMultiplier;
        var totalPersonalCost = 0.0;

        foreach (var material in input.Materials)
        {
            if (material.QtyPerRun <= 0)
            {
                continue;
            }

            // total_qty = 整批取整量；缺失时回退旧口径 qty × 总倍数。
            var need = material.TotalQty ?? (material.QtyPerRun * totalMultiplier);
            var stockQty = 0.0;
            var stockCost = 0.0;
            if (inventory.TryGetValue(material.TypeId, out var entry))
            {
                stockQty = entry.Quantity;
                stockCost = entry.CostPrice;
            }

            if (costOverrides is not null && costOverrides.TryGetValue(material.TypeId, out var sub))
            {
                var covered = sub.CoveredQty is null ? need : Math.Min(need, sub.CoveredQty.Value);
                totalPersonalCost += covered * sub.UnitCost;
                totalPersonalCost += CostForNeed(
                    Math.Max(0.0, need - covered),
                    material.UnitPrice,
                    stockQty,
                    stockCost);
            }
            else
            {
                totalPersonalCost += CostForNeed(need, material.UnitPrice, stockQty, stockCost);
            }
        }

        var totalCost = totalPersonalCost + (input.FeesPerRun * totalMultiplier);
        if (totalCost <= 0)
        {
            return fallbackMargin;
        }

        var totalRevenue = input.RevenuePerRun * totalMultiplier;
        return Round2((totalRevenue - totalCost) / totalCost * 100.0);
    }

    /// <summary>一条子项产线的总制造价 = 材料成本 + 制造作业费（安装费）。</summary>
    /// <param name="materialCost">该子项的材料成本（整批）。</param>
    /// <param name="installationFeePerRun">单轮安装费。</param>
    /// <param name="runs">轮数；**字面 0 返回 0.0**。</param>
    /// <param name="parallels">并行数；**字面 0 返回 0.0**。</param>
    /// <returns>子项产线制造价；0 轮产线为 0。</returns>
    /// <remarks>
    /// <para>
    /// 0 轮产线不产出任何成品，制造价必须是 0：<paramref name="runs"/> 或
    /// <paramref name="parallels"/> 为**字面 0** 时返回 0.0。不能把 0 轮当成 1 轮去乘安装费，
    /// 否则母项那一行会被换成凭空的低成本。只有**缺失/空**时才由调用方传 1 兜底。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static double ChildManufacturingCost(double materialCost, double installationFeePerRun, int runs, int parallels)
    {
        if (runs == 0 || parallels == 0)
        {
            return 0.0;
        }

        var totalMultiplier = (long)Math.Max(runs, 1) * Math.Max(parallels, 1);
        return Round2(materialCost + (installationFeePerRun * totalMultiplier));
    }

    /// <summary>
    /// 母项同组更深子项的自制成本映射：子项 product_type_id → <see cref="SubitemCost"/>。
    /// </summary>
    /// <param name="subitemPlans">同组子项计划：产物 id、层级与总制造价。</param>
    /// <param name="motherGroupId">母项所在分组号；0 表示无分组 → 返回空映射。</param>
    /// <param name="motherLevel">母项子项层级。</param>
    /// <param name="outputQtyByPlanId">子项产线的实际产出量（按计划 id）；缺失时退回旧口径。</param>
    /// <param name="snapshotJson">母项 <c>subitem_cost_snapshot</c> 列的原文，用于子项行已被删除时的回退。</param>
    /// <returns>现算优先、snapshot 只补缺的成本映射。</returns>
    /// <remarks>
    /// <para>
    /// 筛选条件是「**同一分组**且**层级更深**」：兄弟产线之间互不折价，否则两条同层子项
    /// 会拿对方的自制价算自己的成本，形成循环定价。
    /// </para>
    /// <para>
    /// 单件价**不取整**：消费方要按 <c>覆盖量 × 单件价</c> 还原整线价，
    /// 先 round 到分会让母项成本少几 ISK、与另一侧汇总对不上。
    /// 纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static IReadOnlyDictionary<int, SubitemCost> MotherSubitemCostMap(
        IReadOnlyList<SubitemPlanLine> subitemPlans,
        int motherGroupId,
        int motherLevel,
        IReadOnlyDictionary<long, long>? outputQtyByPlanId = null,
        string? snapshotJson = null)
    {
        ArgumentNullException.ThrowIfNull(subitemPlans);

        var result = new Dictionary<int, SubitemCost>();
        if (motherGroupId == 0)
        {
            return result;
        }

        foreach (var plan in subitemPlans)
        {
            if (plan.GroupNumber != motherGroupId || plan.SubLevel <= motherLevel)
            {
                continue;
            }

            var cost = ChildManufacturingCost(
                plan.MaterialCost,
                plan.InstallationFeePerRun,
                plan.Runs,
                plan.Parallels);
            if (cost <= 0)
            {
                continue;
            }

            var covered = outputQtyByPlanId is not null && outputQtyByPlanId.TryGetValue(plan.Id, out var qty) ? qty : 0;
            result[plan.ProductTypeId] = covered <= 0
                // 拿不到产出量 → 退回旧口径（消费方按「覆盖全部需求」处理）
                ? new SubitemCost(cost, null)
                : new SubitemCost(cost / covered, covered);
        }

        // 子项行已删除/缺失的类型 → 用删除前固化的成本回退（不回落市价）。
        // 现算优先、snapshot 只补缺。
        foreach (var pair in ParseSubitemSnapshot(snapshotJson))
        {
            result.TryAdd(pair.Key, pair.Value);
        }

        return result;
    }

    /// <summary>母项 <c>subitem_cost_snapshot</c> 列 → 子项 type_id → 自制成本。</summary>
    /// <param name="raw">列原文（JSON）。</param>
    /// <returns>解析出的成本映射；空串 / 坏 JSON / 结构异常一律空映射（不阻断重算）。</returns>
    /// <remarks>
    /// <para>
    /// 容错是刻意的：读端拿不到 snapshot 时应当回退到「现算 / 市价」，
    /// 而不是让整条计划的指标算不出来。兼容值直接是数字的简写格式
    /// （<c>{"123": 45.6}</c> → unit_cost=45.6、covered_qty=null）。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static IReadOnlyDictionary<int, SubitemCost> ParseSubitemSnapshot(string? raw)
    {
        var result = new Dictionary<int, SubitemCost>();
        if (string.IsNullOrWhiteSpace(raw))
        {
            return result;
        }

        JsonNode? node;
        try
        {
            node = JsonNode.Parse(raw);
        }
        catch (JsonException)
        {
            // 坏 JSON 是历史数据问题，不是本函数的故障：回退现算/市价即可。
            return result;
        }

        if (node is not JsonObject root)
        {
            return result;
        }

        foreach (var pair in root)
        {
            if (!int.TryParse(pair.Key, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId))
            {
                continue;
            }

            if (pair.Value is JsonObject entry)
            {
                var unitCost = ReadDouble(entry["unit_cost"]) ?? 0.0;
                if (unitCost <= 0)
                {
                    continue;
                }

                // covered_qty 缺失与非数值都按「拿不到产出量」，不因此丢掉整条成本。
                var covered = ReadDouble(entry["covered_qty"]);
                result[typeId] = new SubitemCost(unitCost, covered);
            }
            else
            {
                var direct = ReadDouble(pair.Value);
                if (direct is null || direct <= 0)
                {
                    continue;
                }

                result[typeId] = new SubitemCost(direct.Value, null);
            }
        }

        return result;
    }

    /// <summary>既有 snapshot + 新条目 → 新 JSON 串（保留已有值，同 type_id 用新值覆盖）。</summary>
    /// <param name="raw">既有列原文。</param>
    /// <param name="entries">新增条目：子项 type_id → 成本口径。</param>
    /// <returns>合并后的 JSON；<paramref name="entries"/> 为空时原样返回。</returns>
    /// <remarks>
    /// 空条目**原样返回**，不制造无意义的空串变化 —— 否则每次重算都会把列值在
    /// <c>""</c> 与 <c>"{}"</c> 之间来回改，写库时产生一堆假的「已更新」。
    /// 排序固定（按 type_id 数值序），保证同样的输入产出同样的串，便于比对。
    /// 纯函数，无副作用。
    /// </remarks>
    public static string MergeSubitemSnapshot(string? raw, IReadOnlyDictionary<int, SubitemCost>? entries)
    {
        if (entries is null || entries.Count == 0)
        {
            return raw ?? string.Empty;
        }

        var merged = ParseSubitemSnapshot(raw).ToDictionary(static pair => pair.Key, static pair => pair.Value);
        foreach (var pair in entries)
        {
            if (pair.Value.UnitCost <= 0)
            {
                continue;
            }

            merged[pair.Key] = pair.Value;
        }

        var root = new JsonObject();
        foreach (var pair in merged.OrderBy(static pair => pair.Key))
        {
            root[pair.Key.ToString(CultureInfo.InvariantCulture)] = new JsonObject
            {
                ["unit_cost"] = pair.Value.UnitCost,
                ["covered_qty"] = pair.Value.CoveredQty is null ? null : JsonValue.Create(pair.Value.CoveredQty.Value),
            };
        }

        return root.ToJsonString();
    }

    /// <summary>母项成本调整：自制子项按其制造价计入，其余材料仍按市价。</summary>
    /// <param name="materials">母项材料明细。</param>
    /// <param name="subCostMap">同组更深子项的自制成本映射。</param>
    /// <param name="totalMultiplier">母项总倍数 = runs × parallels。</param>
    /// <param name="revenue">母项整批收入。</param>
    /// <param name="fees">母项整批费用（安装费 + 卖出费用）。</param>
    /// <returns>新材料成本、利润、利润率与生效的成本覆盖表。</returns>
    /// <remarks>
    /// <para>
    /// 「成本 / 利润 / 利润率」三列按**个人口径**（用户 2026-10-07 拍板）。理由：市场口径把
    /// 用户自己排产的自制件按**买入市价**计（灼烧 XL 的紫外晶体 XL 市价一度是自制价的 1.8 倍），
    /// 于是同一行出现「利润 −2.88 亿」+「个人利润率 +21%」这种自相矛盾的展示。
    /// 市场口径由调用方在调整前留存、写进 <c>market_margin</c> 列。
    /// </para>
    /// <para>
    /// 返回的覆盖表要透传给 <see cref="CalculatePersonalMargin"/>：两处用同一套子项单价，
    /// 否则「成本」列与「个人利润率」列会互相矛盾。纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static MotherAdjustment AdjustMotherMetrics(
        IReadOnlyList<PlanMaterialLine> materials,
        IReadOnlyDictionary<int, SubitemCost> subCostMap,
        long totalMultiplier,
        double revenue,
        double fees)
    {
        ArgumentNullException.ThrowIfNull(materials);
        ArgumentNullException.ThrowIfNull(subCostMap);

        var newMaterialCost = 0.0;
        var overrides = new Dictionary<int, SubitemCost>();

        foreach (var material in materials)
        {
            if (material.QtyPerRun <= 0)
            {
                continue;
            }

            var need = material.TotalQty ?? (material.QtyPerRun * totalMultiplier);
            if (subCostMap.TryGetValue(material.TypeId, out var sub))
            {
                var covered = sub.CoveredQty is null ? need : Math.Min(need, sub.CoveredQty.Value);
                newMaterialCost += covered * sub.UnitCost;
                newMaterialCost += Math.Max(0.0, need - covered) * material.UnitPrice;
                overrides[material.TypeId] = sub;
            }
            else
            {
                newMaterialCost += need * material.UnitPrice;
            }
        }

        newMaterialCost = Round2(newMaterialCost);
        var profit = Round2(revenue - newMaterialCost - fees);
        var denominator = newMaterialCost + fees;
        var margin = denominator > 0 ? Round2(profit / denominator * 100.0) : 0.0;

        return new MotherAdjustment(newMaterialCost, profit, margin, overrides);
    }

    /// <summary>科研作业的材料总量：按作业次数把蓝图基础量放大。</summary>
    /// <param name="materials">材料清单（蓝图基础量）。</param>
    /// <param name="jobCount">作业次数（发明 = 尝试次数、拷贝 = 份数、研究 = 目标级数）。</param>
    /// <returns>按作业次数折算后的材料清单。</returns>
    /// <remarks>
    /// 科研活动**恒为 ME0**（拷贝/发明/研究都不吃材料效率），且官方口径下拷贝材料
    /// 只随**份数**变化、不受每份的授权流程数影响（审计 01-6）。作业次数小于 1 时按 1 计 ——
    /// 0 次作业仍然要一份料，这是 v1 保留下来的口径。纯函数，无副作用。
    /// </remarks>
    public static IReadOnlyList<(int TypeId, int Quantity)> JobBatchMaterials(
        IReadOnlyList<(int TypeId, int Quantity)> materials,
        long jobCount)
    {
        ArgumentNullException.ThrowIfNull(materials);

        var n = (int)Math.Max(1, jobCount);
        var batch = new List<(int TypeId, int Quantity)>(materials.Count);
        foreach (var (typeId, quantity) in materials)
        {
            batch.Add((typeId, ManufacturingFormulas.CalcMaterialForRuns(quantity, 0, n)));
        }

        return batch;
    }

    /// <summary>材料总价 = Σ(量 × 单价) + 附加项（解码器等小数量耗材）。</summary>
    /// <param name="materials">材料清单。</param>
    /// <param name="prices">单价表；缺价按 0。</param>
    /// <param name="extra">附加项（数量可为小数）；null 表示无。</param>
    /// <returns>材料总价（未取整）。</returns>
    /// <remarks>
    /// <paramref name="extra"/> 用于解码器：每次作业消耗 1 个，数量是作业次数而不是整数材料。
    /// 缺价一律按 0 计（与 v1 一致）：科研材料的缺价在一份计划里只影响这一行，
    /// 抛异常会让整条计划算不出来，而用户看到的应该是「成本偏低 + 需要补价」。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double MaterialCostOf(
        IReadOnlyList<(int TypeId, int Quantity)> materials,
        IReadOnlyDictionary<int, double> prices,
        IReadOnlyList<(int TypeId, double Quantity)>? extra = null)
    {
        ArgumentNullException.ThrowIfNull(materials);
        ArgumentNullException.ThrowIfNull(prices);

        var total = 0.0;
        foreach (var (typeId, quantity) in materials)
        {
            total += PriceOf(prices, typeId) * quantity;
        }

        if (extra is not null)
        {
            foreach (var (typeId, quantity) in extra)
            {
                total += PriceOf(prices, typeId) * quantity;
            }
        }

        return total;
    }

    /// <summary>按 EIV（材料基础量 × adjusted 价）算安装费。</summary>
    /// <param name="eivMaterials">EIV 口径的材料（基础量，不含 ME）。</param>
    /// <param name="prices">单价表。</param>
    /// <param name="sci">星系工业成本指数。</param>
    /// <param name="jobValue">官方 job value 基数；给定时用它替代 EIV。</param>
    /// <param name="structureMult">结构成本倍率。</param>
    /// <param name="facilityTax">设施税率（小数口径）。</param>
    /// <param name="alphaTax">Alpha 税。</param>
    /// <param name="scc">SCC 附加费。</param>
    /// <returns>安装费合计。</returns>
    /// <remarks>
    /// <para>
    /// EIV 用**基础量**（不含 ME），与游戏安装费口径一致。
    /// </para>
    /// <para>
    /// <paramref name="jobValue"/> 是科研作业的官方基数（拷贝/研究 = 2%×EIV(制造投入)；
    /// 发明 = 2%×EIV(T2 制造投入)×尝试次数；研究 = process_time_value×0.02105×EIV）。
    /// 给定时用它替代「科学材料 EIV」—— 数据单/数据核心/解码器**不是**官方基数，
    /// 拿它们的 EIV 算安装费会系统性偏低（实测差一个数量级）。
    /// 纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static double InstallationFee(
        IReadOnlyList<(int TypeId, int Quantity)> eivMaterials,
        IReadOnlyDictionary<int, double> prices,
        double sci,
        double? jobValue = null,
        double structureMult = 1.0,
        double facilityTax = FormulaConstants.FacilityTaxNpc,
        double alphaTax = 0.0,
        double scc = FormulaConstants.SccSurcharge)
    {
        ArgumentNullException.ThrowIfNull(eivMaterials);
        ArgumentNullException.ThrowIfNull(prices);

        var eiv = jobValue ?? EivOf(eivMaterials, prices);
        var fees = ManufacturingFormulas.CalcJobCostFees(eiv, sci, structureMult, facilityTax, scc, alphaTax);
        return fees.TotalFee;
    }

    /// <summary>发明作业成本（期望值口径）。</summary>
    /// <param name="request">发明的全部入参。</param>
    /// <returns>材料/安装费/输入 BPC 成本、产出流程数与单张 BPC 成本。</returns>
    /// <remarks>
    /// <para>
    /// 「期望产出」= 概率期望，不是「全成功上限」：<c>attempts × 成功率 × 每张流程</c>。
    /// 全成功上限单独给 <see cref="SciencePlanCost.MaxOutputRuns"/>（展示/对比用），
    /// **不参与**利润与 BPC 单价 —— 拿上限算单价会让每个 BPC 看起来便宜 3 倍。
    /// </para>
    /// <para>
    /// 每次尝试消耗：数据核心（SDE 里给的是单次量）+ 解码器 1 个（**成败都扣**）。
    /// 尝试次数为 0（成功率为 0 或产出为 0）→ 无作业、无消耗。
    /// </para>
    /// <para>
    /// 返回的是**按尝试次数的总量**，与拷贝 / 研究两个兄弟函数同口径 ——
    /// 下游 <c>material_requirements</c> 对科研分支不再乘倍数（那里的 docstring 写明
    /// 「科研的 materials 已按作业次数算好」）。v1 曾在这里返回「每尝试一次的量」，
    /// 结果 30 次尝试的计划只备 1 次的料、解码器完全不在需求里。纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static SciencePlanCost InventionPlanCost(InventionRequest request)
    {
        ArgumentNullException.ThrowIfNull(request);

        var rate = request.SuccessRateOverride ?? Research.ResearchFormulas.InventionProbability(
            request.BaseProbability,
            request.ScienceSkill1,
            request.ScienceSkill2,
            request.EncryptionSkill,
            request.Decryptor?.ProbMult ?? 1.0);
        rate = Math.Clamp(rate, 0.0, 1.0);

        var runsPerBpc = Research.ResearchFormulas.InventionOutputRuns(request.BaseRuns, request.Decryptor);
        var attempts = request.AttemptsOverride is not null
            ? Math.Max(1, request.AttemptsOverride.Value)
            : Research.ResearchFormulas.InventionAttempts(request.OutputRunsNeeded, rate, runsPerBpc);

        var batch = attempts > 0
            ? JobBatchMaterials(request.Materials, attempts).ToList()
            : [];
        if (request.Decryptor is not null && attempts > 0)
        {
            batch.Add((request.Decryptor.Value.TypeId, (int)attempts));
        }

        var materialCost = MaterialCostOf(batch, request.Prices);
        var fee = InstallationFee(
            batch,
            request.Prices,
            request.Sci,
            request.JobValue,
            request.StructureMultiplier,
            request.FacilityTax,
            request.AlphaTax);

        var inputBpcCost = request.InputBpcCostPerRun * attempts;
        var totalCost = materialCost + fee + inputBpcCost;

        var expectedRuns = attempts * rate * runsPerBpc;
        var maxOutputRuns = attempts * runsPerBpc;
        var isActual = request.ActualOutputRuns is not null;
        var outputRuns = request.ActualOutputRuns ?? (long)Math.Round(expectedRuns, MidpointRounding.ToEven);
        var bpcUnitCost = outputRuns > 0 ? totalCost / outputRuns : 0.0;

        return new SciencePlanCost(
            Round2(materialCost),
            Round2(fee),
            Round2(totalCost),
            batch,
            attempts,
            outputRuns,
            expectedRuns,
            maxOutputRuns,
            Round2(bpcUnitCost),
            Math.Round(rate, 6),
            runsPerBpc,
            Round2(inputBpcCost),
            isActual);
    }

    /// <summary>拷贝作业成本。</summary>
    /// <param name="materials">蓝图基础材料量。</param>
    /// <param name="prices">单价表。</param>
    /// <param name="sci">星系工业成本指数。</param>
    /// <param name="totalCopyRuns">总授权流程数（份数 × 每份流程），决定时长与安装费。</param>
    /// <param name="copies">拷贝份数，决定材料量。</param>
    /// <param name="jobValue">官方 job value 基数。</param>
    /// <param name="structureMultiplier">结构成本倍率。</param>
    /// <param name="facilityTax">设施税率（小数口径）。</param>
    /// <returns>拷贝作业成本与产出流程数。</returns>
    /// <remarks>
    /// <para>
    /// **材料只随「拷贝份数」放大**（官方文案：材料只随项目流程数即拷贝生产数量变化，
    /// 不受每份拷贝的授权流程数影响）；**时长 / 单份成本**按总授权流程数。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static SciencePlanCost CopyingPlanCost(
        IReadOnlyList<(int TypeId, int Quantity)> materials,
        IReadOnlyDictionary<int, double> prices,
        double sci,
        int totalCopyRuns,
        int copies = 1,
        double? jobValue = null,
        double structureMultiplier = 1.0,
        double facilityTax = FormulaConstants.FacilityTaxNpc)
    {
        ArgumentNullException.ThrowIfNull(materials);
        ArgumentNullException.ThrowIfNull(prices);

        var totalRuns = Math.Max(1, totalCopyRuns);
        var copyCount = Math.Max(1, copies);
        var batch = JobBatchMaterials(materials, copyCount);
        var materialCost = MaterialCostOf(batch, prices);
        var fee = InstallationFee(batch, prices, sci, jobValue, structureMultiplier, facilityTax);

        return new SciencePlanCost(
            Round2(materialCost),
            Round2(fee),
            Round2(materialCost + fee),
            batch,
            totalRuns,
            totalRuns,
            totalRuns,
            totalRuns,
            Round2((materialCost + fee) / copyCount),
            1.0,
            Math.Max(1, totalRuns / copyCount),
            0.0,
            false);
    }

    /// <summary>ME/TE 研究作业成本。</summary>
    /// <param name="materials">蓝图基础材料量（SDE 的 research_* 是单级量）。</param>
    /// <param name="prices">单价表。</param>
    /// <param name="sci">星系工业成本指数。</param>
    /// <param name="targetLevel">要做的级数（从当前等级到目标等级的差值）。</param>
    /// <param name="jobValue">官方 job value 基数（process_time_value × 0.02105 × EIV）。</param>
    /// <param name="structureMultiplier">结构成本倍率。</param>
    /// <param name="facilityTax">设施税率（小数口径）。</param>
    /// <returns>研究作业成本。</returns>
    /// <remarks>
    /// 材料按「每个等级固定量」× 级数（官方未说逐级递增，审计标存疑，这里沿用单向线性口径）。
    /// 级数小于 1 时按 1 计。纯函数，无副作用。
    /// </remarks>
    public static SciencePlanCost ResearchPlanCost(
        IReadOnlyList<(int TypeId, int Quantity)> materials,
        IReadOnlyDictionary<int, double> prices,
        double sci,
        int targetLevel = 1,
        double? jobValue = null,
        double structureMultiplier = 1.0,
        double facilityTax = FormulaConstants.FacilityTaxNpc)
    {
        ArgumentNullException.ThrowIfNull(materials);
        ArgumentNullException.ThrowIfNull(prices);

        var levels = Math.Max(1, targetLevel);
        var batch = JobBatchMaterials(materials, levels);
        var materialCost = MaterialCostOf(batch, prices);
        var fee = InstallationFee(batch, prices, sci, jobValue, structureMultiplier, facilityTax);

        return new SciencePlanCost(
            Round2(materialCost),
            Round2(fee),
            Round2(materialCost + fee),
            batch,
            levels,
            1,
            1,
            1,
            Round2(materialCost + fee),
            1.0,
            levels,
            0.0,
            false);
    }

    /// <summary>EIV = Σ(材料量 × adjusted 价)，ME0 无浪费状态。</summary>
    private static double EivOf(IReadOnlyList<(int TypeId, int Quantity)> materials, IReadOnlyDictionary<int, double> prices)
    {
        var sum = 0.0;
        foreach (var (typeId, quantity) in materials)
        {
            sum += quantity * PriceOf(prices, typeId);
        }

        return sum;
    }

    private static double PriceOf(IReadOnlyDictionary<int, double> prices, int typeId)
        => prices.TryGetValue(typeId, out var price) ? price : 0.0;

    /// <summary>读 JSON 里的数值；缺失、字符串、布尔都返回 <see langword="null"/>。</summary>
    private static double? ReadDouble(JsonNode? node)
    {
        if (node is not JsonValue value)
        {
            return null;
        }

        if (value.TryGetValue<double>(out var number))
        {
            return number;
        }

        return null;
    }

    /// <summary>按 Python <c>round(x, 2)</c> 取两位小数（银行家舍入）。</summary>
    private static double Round2(double value) => Math.Round(value, 2);

    /// <summary>按 Python <c>round(x, 1)</c> 取一位小数（日产出用）。</summary>
    private static double Round1(double value) => Math.Round(value, 1);
}

/// <summary>子项计划行在同组成本折算里需要的字段。</summary>
/// <param name="Id">计划 id（取实际产出量时用作键）。</param>
/// <param name="ProductTypeId">子项产物 type_id。</param>
/// <param name="GroupNumber">分组号。</param>
/// <param name="SubLevel">子项层级。</param>
/// <param name="Runs">轮数（字面 0 表示这条线不跑）。</param>
/// <param name="Parallels">并行数（字面 0 同上）。</param>
/// <param name="MaterialCost">该子项的材料成本（整批）。</param>
/// <param name="InstallationFeePerRun">单轮安装费。</param>
public readonly record struct SubitemPlanLine(
    long Id,
    int ProductTypeId,
    int GroupNumber,
    int SubLevel,
    int Runs,
    int Parallels,
    double MaterialCost,
    double InstallationFeePerRun);

/// <summary>母项成本调整的结果。</summary>
/// <param name="MaterialCost">调整后的材料成本（自制件按自制价、其余按市价）。</param>
/// <param name="Profit">调整后的利润。</param>
/// <param name="MarginPercent">调整后的利润率（百分数）。</param>
/// <param name="CostOverrides">生效的成本覆盖表，供个人利润率复用同一套单价。</param>
public sealed record MotherAdjustment(
    double MaterialCost,
    double Profit,
    double MarginPercent,
    IReadOnlyDictionary<int, SubitemCost> CostOverrides);

/// <summary>发明作业的全部入参。</summary>
/// <param name="BaseProbability">SDE 基础成功率（0~1]。</param>
/// <param name="Materials">数据核心等科学材料（单次量）。</param>
/// <param name="Prices">单价表。</param>
/// <param name="Sci">星系工业成本指数。</param>
/// <param name="ScienceSkill1">第一个科学技能等级。</param>
/// <param name="ScienceSkill2">第二个科学技能等级。</param>
/// <param name="EncryptionSkill">加密技术原理等级。</param>
/// <param name="Decryptor">解码器；null 表示不使用。</param>
/// <param name="BaseRuns">产出 BPC 的基础流程数。</param>
/// <param name="OutputRunsNeeded">需要的总流程数。</param>
/// <param name="AttemptsOverride">直接指定尝试次数（计划已排定的情况）。</param>
/// <param name="InputBpcCostPerRun">输入 BPC 的每流程成本。</param>
/// <param name="SuccessRateOverride">用户回填的实际成功率。</param>
/// <param name="ActualOutputRuns">用户回填的实际产出（0 = 失败）。</param>
/// <param name="JobValue">官方 job value 基数。</param>
/// <param name="StructureMultiplier">结构成本倍率。</param>
/// <param name="FacilityTax">设施税率（小数口径）。</param>
/// <param name="AlphaTax">Alpha 税。</param>
public sealed record InventionRequest(
    double? BaseProbability,
    IReadOnlyList<(int TypeId, int Quantity)> Materials,
    IReadOnlyDictionary<int, double> Prices,
    double Sci,
    int ScienceSkill1,
    int ScienceSkill2,
    int EncryptionSkill,
    Eve.Domain.Research.Decryptor? Decryptor,
    int BaseRuns,
    int OutputRunsNeeded,
    long? AttemptsOverride = null,
    double InputBpcCostPerRun = 0.0,
    double? SuccessRateOverride = null,
    long? ActualOutputRuns = null,
    double? JobValue = null,
    double StructureMultiplier = 1.0,
    double FacilityTax = FormulaConstants.FacilityTaxNpc,
    double AlphaTax = 0.0);
