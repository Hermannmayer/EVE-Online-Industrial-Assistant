// 计划聚合的纯计算：材料需求汇总 → 机库分组 → 扣库存 → 采购行组装 → 产出/溢出。
// 只做算术；数据获取（计划行、配方、库存、市场价、名称）一律由上层查好后传进来
// （v1 services/plan_aggregator.py 的 conn 参数在这里全部变成入参）。

using System.Globalization;
using Eve.Domain.Bom;
using Eve.Domain.Formulas;
using Eve.Domain.Research;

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
    int MeLevel)
{
    /// <summary>
    /// 作业活动（manufacturing / reaction / copying / invention / researching_*）。
    /// <see langword="null"/> 或未知值一律按制造处理（v1 plan_job_kinds.normalize 的旧行兼容口径）。
    /// </summary>
    public string? Activity { get; init; }

    /// <summary>材料机库 id；<see langword="null"/> 或 0 表示未设置（v1 的 or 语义）。</summary>
    public int? MatHangarId { get; init; }
}

/// <summary>蓝图制造配方的一条材料（v1 blueprint_materials 的一行）。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="Quantity">单轮基础数量。</param>
/// <param name="Wastefactor">浪费因子（v1 SQL 的 COALESCE(wastefactor, 10)）。</param>
public readonly record struct RecipeMaterial(int TypeId, int Quantity, int Wastefactor);

/// <summary>一条材料需求：某材料要多少（已按配方折算完的量）。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="Quantity">需求数量。</param>
public readonly record struct PlanMaterialNeed(int TypeId, double Quantity);

/// <summary>同一枢纽的一条报价（v1 get_market_prices 的 sell / buy 两键）。</summary>
/// <param name="Sell">最低卖单价；缺失按 0。</param>
/// <param name="Buy">最高买单价；缺失按 0。</param>
/// <remarks>v1 的取值是 sell_price or 0.0：NULL 折成 0。0 表示「没有挂单」，不是「零价成交」。</remarks>
public readonly record struct MarketQuote(double Sell, double Buy);

/// <summary>跨计划合并后的需求三表（v1 aggregate_procurement 第 3 步的输出）。</summary>
/// <param name="Need">各机库需求量之和。</param>
/// <param name="Owned">各机库库存量之和；可能大于 <paramref name="Need"/>。</param>
/// <param name="ToBuy">需采购量之和：**逐机库**取 max(0, need − owned) 后再相加。</param>
/// <remarks>
/// <see cref="ToBuy"/> 不是 max(0, Σneed − Σowned)：某个机库的富余**不能**抵扣另一个机库的缺口
/// （v1 逐机库判完再累加）。合并成整体再减会让「A 机库多 500、B 机库缺 500」算成零采购。
/// </remarks>
public sealed record PlanNeedMerge(
    IReadOnlyDictionary<int, double> Need,
    IReadOnlyDictionary<int, double> Owned,
    IReadOnlyDictionary<int, double> ToBuy);

/// <summary>待采购清单的一行（v1 aggregate_procurement 返回的 rows 项，名称由上层 join）。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="Need">总需求（跨机库累计）。</param>
/// <param name="Owned">总库存（跨机库累计）。</param>
/// <param name="ToBuy">需采购量。</param>
/// <param name="Price">单价 = 取到的市价 × 材料倍率。</param>
/// <param name="Total">小计 = 需采购量 × <paramref name="Price"/>。</param>
/// <param name="Volume">总体积 = 需采购量 × 单件体积（物理量，**不吃**价格倍率）。</param>
/// <param name="Spread">价差 = (卖价 − 买价) × 需采购量；任一侧无挂单时为 <see langword="null"/>。</param>
/// <remarks>
/// <paramref name="Spread"/> 是**金额**而非单价差：这一列在表里与 <paramref name="Total"/> 并排，
/// 给单价差会被读成单价。单边挂单时「差价」算不出来，给 0 会被读成「卖买同价」，故用
/// <see langword="null"/>（v1 _spread，显示与复制两侧都把 null 处理成空或短横线）。
/// </remarks>
public sealed record ProcurementRow(
    int TypeId,
    double Need,
    double Owned,
    double ToBuy,
    double Price,
    double Total,
    double Volume,
    double? Spread);

/// <summary>待采购聚合的结果（v1 返回的 rows / total_cost / total_volume 三元组）。</summary>
/// <param name="Rows">按 type_id 升序排列的采购行（含需采购量为 0 的行）。</param>
/// <param name="TotalCost">各行 <see cref="ProcurementRow.Total"/> 之和。</param>
/// <param name="TotalVolume">各行 <see cref="ProcurementRow.Volume"/> 之和。</param>
public sealed record ProcurementResult(
    IReadOnlyList<ProcurementRow> Rows,
    double TotalCost,
    double TotalVolume);

/// <summary>一条中间产品的溢出明细（v1 overflow_details 的一项）。</summary>
/// <param name="TypeId">中间产品 type_id。</param>
/// <param name="Name">展示名，由调用方解析后传入。</param>
/// <param name="Needed">母项对这一层的实际需求。</param>
/// <param name="PerRun">该产品每轮的产出。</param>
/// <param name="Runs">为满足需求要跑的作业数（ceil）。</param>
/// <param name="Produced">跑完之后的产出总量。</param>
/// <param name="Overflow">溢出量 = <paramref name="Produced"/> − <paramref name="Needed"/>，恒 &gt; 0。</param>
public sealed record MaterialOverflow(
    int TypeId,
    string Name,
    double Needed,
    int PerRun,
    int Runs,
    double Produced,
    double Overflow);

/// <summary>单条计划的产出计算结果（v1 calculate_output_with_overflow 结果表的一项）。</summary>
/// <param name="PlanName">计划展示名（v1 优先 product_name，缺失才查库）。</param>
/// <param name="ProductTypeId">产出物 type_id。</param>
/// <param name="TotalQuantity">总产出量 = 轮数 × 并行数。</param>
/// <param name="PlanValue">产出价值 = 卖价 × 总产出量。</param>
/// <param name="MaterialCost">材料成本（原样带出计划行的值）。</param>
/// <param name="Profit">利润（原样带出计划行的值）。</param>
/// <param name="MarginPercent">利润率（原样带出计划行的值）。</param>
/// <param name="SellPrice">成品卖单价；无报价为 0。</param>
/// <param name="Status">计划状态原文。</param>
/// <param name="OverflowDetails">中间产品溢出明细；空表示无溢出。</param>
/// <param name="OverflowText">溢出列文案（见 <see cref="PlanAggregation.FormatOverflow"/>）。</param>
/// <param name="HasOverflow"><paramref name="OverflowDetails"/> 是否非空。</param>
public sealed record PlanOutputResult(
    string PlanName,
    int ProductTypeId,
    double TotalQuantity,
    double PlanValue,
    double MaterialCost,
    double Profit,
    double MarginPercent,
    double SellPrice,
    string? Status,
    IReadOnlyList<MaterialOverflow> OverflowDetails,
    string OverflowText,
    bool HasOverflow);

/// <summary>
/// 生产计划聚合的纯计算：自制覆盖判定、总作业数、逐线取整的采购需求、材料需求汇总、
/// 机库分组扣库存、采购行组装、产出与溢出。
/// </summary>
/// <remarks>
/// <para>
/// 每个函数各自对应 v1 services/plan_aggregator.py 的一处真实缺陷修复或一条必须继承的「口径」，
/// 注释里保留了原始案例。数值、边界与 None 语义逐条对齐 v1：
/// 0 与「缺失」在 v1 里是**不同**的事（x or 1 与 x or 0 分得清清楚楚），本移植按函数分别保留，
/// 不统一成一种。
/// </para>
/// <para>
/// **DB/IO 全部留在上层**：v1 里所有 conn.execute(...) 在 v2 变成调用方先查好再传参
/// （配方、库存、市价、名称）。本类不引用任何数据库类型。
/// </para>
/// </remarks>
public static class PlanAggregation
{
    /// <summary>制造活动标识。</summary>
    public const string ActivityManufacturing = "manufacturing";

    /// <summary>反应活动标识。</summary>
    public const string ActivityReaction = "reaction";

    /// <summary>溢出列在无溢出时的占位文案。</summary>
    public const string OverflowEmptyText = "—";

    /// <summary>科研作业的活动集合（拷贝 / 发明 / ME-TE 研究）。大小写敏感，与 v1 的集合成员判定一致。</summary>
    private static readonly HashSet<string> ScienceActivities = new(StringComparer.Ordinal)
    {
        ResearchFormulas.ActivityCopying,
        ResearchFormulas.ActivityInvention,
        ResearchFormulas.ActivityResearchMe,
        ResearchFormulas.ActivityResearchTe,
    };

    /// <summary>全部已知活动；不在其中的取值一律归制造。</summary>
    private static readonly HashSet<string> AllActivities = new(StringComparer.Ordinal)
    {
        ActivityManufacturing,
        ActivityReaction,
        ResearchFormulas.ActivityCopying,
        ResearchFormulas.ActivityInvention,
        ResearchFormulas.ActivityResearchMe,
        ResearchFormulas.ActivityResearchTe,
    };

    /// <summary>活动名归一：未知或空一律归 manufacturing（v1 plan_job_kinds.normalize）。</summary>
    /// <param name="activity">原始活动名，可为 <see langword="null"/>。</param>
    /// <returns>已知活动原样返回（大小写敏感），否则 <see cref="ActivityManufacturing"/>。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string NormalizeActivity(string? activity)
    {
        var act = (activity ?? string.Empty).Trim();
        return AllActivities.Contains(act) ? act : ActivityManufacturing;
    }

    /// <summary>是否科研作业（拷贝 / 发明 / ME-TE 研究）。</summary>
    /// <param name="activity">原始活动名，可为 <see langword="null"/>。</param>
    /// <returns>归一后落在科研集合内为 <see langword="true"/>。</returns>
    /// <remarks>
    /// 科研行的材料口径与制造不同：量已由评分按作业次数算好，再乘 runs×parallels 会重复放大。
    /// 调用方必须靠本函数分流，不得自己比对活动字符串。纯函数，无副作用。
    /// </remarks>
    public static bool IsScience(string? activity) => ScienceActivities.Contains(NormalizeActivity(activity));

    /// <summary>状态是否表示「已完工」。</summary>
    /// <param name="status">状态原文，可为 <see langword="null"/>。</param>
    /// <returns>completed / done（大小写不敏感）为 <see langword="true"/>。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool IsFinishedStatus(string? status)
        => string.Equals(status, "completed", StringComparison.OrdinalIgnoreCase)
            || string.Equals(status, "done", StringComparison.OrdinalIgnoreCase);

    /// <summary>会被「自制」覆盖的产物 id：未完工的子项产线的产物。</summary>
    /// <param name="plans">计划行。</param>
    /// <returns>由子项产线自制、因此不该计入待采购的产物 id 集合。</returns>
    /// <remarks>
    /// <para>
    /// **必须传全量计划，不能传「备料中」那一份。** 调用方为了口径统一常把计划筛成
    /// materials_ready 且 pending（ready/running 的材料已扣库存，计入会虚高），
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

            if (IsFinishedStatus(plan.Status))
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
    /// runs=0 就是 0，**不兜成 1**：那样的产线消耗 0 材料、产出 0 产品，
    /// 不该往待采购里塞任何需求。
    /// 以前三处各自写 or 1，这种计划被当成「1 轮 × 并行数」算料，
    /// 报出一份没人消耗的需求，与计划表的「库存够」自相矛盾
    /// （原始案例：用户报「提示采购 7000 万、界面却显示已满足」）。
    /// parallels 缺省仍是 1（并行数没有「0 台」这种状态）。纯函数，无副作用。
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
    /// Σ ceil(qty × runs × (100-ME)/100 × 减免)；均匀线时即 ceil(...) × parallels。
    /// </para>
    /// <para>
    /// **不能**把 runs × parallels 当成一个作业整批取整 —— 那会抹掉每条线各自的尾数、
    /// **少要货**。原始案例：计划 477「咒逐级」runs=1/parallels=6/ME3，
    /// 聚变推进器整批 175、逐线 30×6=180；按 175 采购后逐条启动，第 6 条误报缺 5（25/30）。
    /// 同一批受影响的还有 线性护盾 88→90、纳米电子 961→966、超立方 350→354。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static long ManufacturingNeed(int quantity, int wastefactor, int meLevel, int runs, int parallels)
        => (long)ManufacturingFormulas.CalcMaterialForRuns(quantity, meLevel, Math.Max(1, runs), 1.0, wastefactor)
            * Math.Max(1, parallels);

    /// <summary>产出表口径的总产出量 = 轮数 × 并行数，**0 兜成 1**。</summary>
    /// <param name="plan">计划行。</param>
    /// <returns>总产出量；轮数或并行数为 0 时按 1 计。</returns>
    /// <remarks>
    /// <para>
    /// 与 <see cref="TotalRuns"/> **故意不一致**，这是 v1 本来就有的两套口径，不要统一：
    /// 产出表（calculate_output_with_overflow）写的是 runs = plan.get("runs", 1) or 1，0 轮按 1 轮算；
    /// 采购聚合（_plan_total_runs）写的是 or 0，0 轮就是 0。前者算「这条线会产出多少」
    /// （用户手工填 0 轮时展示仍要有数），后者算「要买多少料」（0 轮不该产生需求）。
    /// 统一成任一种都会偏离 v1 的另一处行为。
    /// </para>
    /// <para>负数原样保留（v1 的 or 只吃假值 0/None，不吃负数）。纯函数，无副作用。</para>
    /// </remarks>
    public static double OutputTotalQuantity(PlanAggregateRow plan)
        => (double)(plan.Runs == 0 ? 1 : plan.Runs) * (plan.Parallels == 0 ? 1 : plan.Parallels);

    /// <summary>产出表口径的材料效率：计划自身为 0 时回退到调用方给的默认 ME。</summary>
    /// <param name="plan">计划行。</param>
    /// <param name="defaultMeLevel">默认 ME 等级。</param>
    /// <returns>生效的 ME 等级。</returns>
    /// <remarks>
    /// v1 写的是 plan.get("me_level", me_level) or me_level：键缺失或值为 0 都回退默认值。
    /// 注意 0 也可能真是「ME0」，v1 无法区分，本移植保持一致。负数不回退（v1 的 or 不吃负数），
    /// 由 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/> 夹到 0–10。纯函数，无副作用。
    /// </remarks>
    public static int EffectiveMeLevel(PlanAggregateRow plan, int defaultMeLevel)
        => plan.MeLevel == 0 ? defaultMeLevel : plan.MeLevel;

    /// <summary>这条计划是否对采购需求有贡献（有产物且总作业数 &gt; 0）。</summary>
    /// <param name="plan">计划行。</param>
    /// <returns>有贡献为 <see langword="true"/>。</returns>
    /// <remarks>
    /// v1 的两个取料分支（制造 / 科研）都是先 if not pid: continue、再 if _plan_total_runs(plan) &lt;= 0: continue，
    /// 判定相同，收敛到这一处，防止两个入口对「0 轮」各写一遍、写歪一处就分叉。纯函数，无副作用。
    /// </remarks>
    public static bool ContributesNeed(PlanAggregateRow plan)
        => plan.ProductTypeId != 0 && TotalRuns(plan) > 0;

    /// <summary>这条需求落在哪个机库桶里。</summary>
    /// <param name="forcedHangarId">
    /// 强制机库（v1 的 hangar_id）：非 <see langword="null"/> 时**全部**需求都记在它名下（采购小助手模式）。
    /// </param>
    /// <param name="planMatHangarId">计划自己的材料机库；<see langword="null"/> 或 0 视同未设置。</param>
    /// <param name="defaultHangarId">未设置材料机库时的后备机库。</param>
    /// <returns>分组键；三者皆无时返回 <see langword="null"/>（该桶不扣库存）。</returns>
    /// <remarks>
    /// v1：gid = hangar_id if hangar_id is not None else (plan.get("mat_hangar_id") or default_hangar_id)。
    /// 注意中间那一层的 or —— 计划的材料机库为 0 时同样回退后备机库，
    /// 不能写成「有 0 就用 0」，那会让需求落到一个不存在的机库里、库存永远扣不到。纯函数，无副作用。
    /// </remarks>
    public static int? GroupHangarId(int? forcedHangarId, int? planMatHangarId, int? defaultHangarId)
    {
        if (forcedHangarId.HasValue)
        {
            return forcedHangarId;
        }

        return planMatHangarId is null or 0 ? defaultHangarId : planMatHangarId;
    }

    /// <summary>把一条材料需求累加进「机库 → 材料 → 数量」桶。</summary>
    /// <param name="groupNeed">需求桶（原地修改）。键为 <see langword="null"/> 表示没有机库归属。</param>
    /// <param name="hangarId">分组键，来自 <see cref="GroupHangarId"/>。</param>
    /// <param name="typeId">材料 type_id。</param>
    /// <param name="quantity">累加的数量；负数会照减（v1 不校验符号）。</param>
    /// <remarks>
    /// 副作用：修改 <paramref name="groupNeed"/>（必要时新建桶与条目）。同材料跨计划在这里累加，
    /// 扣库存时才能按机库统一扣一次（v1 第 1 步）。
    /// </remarks>
    public static void AccumulateNeed(
        IDictionary<int?, Dictionary<int, double>> groupNeed,
        int? hangarId,
        int typeId,
        double quantity)
    {
        ArgumentNullException.ThrowIfNull(groupNeed);

        if (!groupNeed.TryGetValue(hangarId, out var bucket))
        {
            bucket = new Dictionary<int, double>();
            groupNeed[hangarId] = bucket;
        }

        bucket.TryGetValue(typeId, out var existing);
        bucket[typeId] = existing + quantity;
    }

    /// <summary>一条制造计划的直接材料需求（recipe 一层，已排除自制件）。</summary>
    /// <param name="plan">计划行。</param>
    /// <param name="materials">该产物制造配方的材料清单（上层查 blueprint_products 与 blueprint_materials 后传入）。</param>
    /// <param name="selfMade">自制产物集合（<see cref="SelfMadeTypeIds"/> 的结果）。</param>
    /// <returns>材料需求序列；计划无贡献时为空。</returns>
    /// <remarks>
    /// <para>
    /// 自制组件**不进结果**：它们由自己的子项产线造，要买的是子线的原材料（子线计划同样在这份统计里）。
    /// 未拆解的组件（没有子线）不在 <paramref name="selfMade"/> 里，照旧计入待采购 ——
    /// 「子线被删后组件回到待采购」正是靠这一条。
    /// </para>
    /// <para>
    /// 量走 <see cref="ManufacturingNeed"/>（逐线取整再求和），与启动闸门同一口径。
    /// **ME 取 <see cref="PlanAggregateRow.MeLevel"/> 的字面值，不走默认 ME 兜底**：
    /// v1 采购聚合写的是 me = int(plan.get("me_level") or 0)，只有产出表
    /// （<see cref="EffectiveMeLevel"/>）才有「0 回退默认值」这一层。
    /// 纯函数（只读入参）；惰性求值，副作用仅来自入参枚举器。
    /// </para>
    /// </remarks>
    public static IEnumerable<PlanMaterialNeed> ManufacturingPlanNeeds(
        PlanAggregateRow plan,
        IEnumerable<RecipeMaterial> materials,
        IReadOnlySet<int> selfMade)
    {
        ArgumentNullException.ThrowIfNull(materials);
        ArgumentNullException.ThrowIfNull(selfMade);

        if (!ContributesNeed(plan))
        {
            yield break;
        }

        foreach (var material in materials)
        {
            if (selfMade.Contains(material.TypeId))
            {
                continue;
            }

            var need = ManufacturingNeed(
                material.Quantity,
                material.Wastefactor,
                plan.MeLevel,
                plan.Runs,
                plan.Parallels);

            yield return new PlanMaterialNeed(material.TypeId, need);
        }
    }

    /// <summary>一条科研计划的材料需求（数据核心 / 解码器 / 拷贝与研究的耗材）。</summary>
    /// <param name="plan">计划行。</param>
    /// <param name="requirements">
    /// 启动校验收到的同一份需求（v1 plan_execution.material_requirements 的结果）：
    /// 量在那里已按**作业次数**算好（发明 = 总尝试次数 ×（数据核心 + 解码器）），本函数**不重算**。
    /// </param>
    /// <returns>需求数量 &gt; 0 的条目；计划无贡献时为空。</returns>
    /// <remarks>
    /// <para>
    /// 以前采购聚合对科研行整行跳过，于是「计划表报材料不足（缺数据核心/解码器），
    /// 采购小助手却一份都不要」（用户 2026-10-06 报）。采购清单与启动闸门必须走同一路径，永不分叉。
    /// </para>
    /// <para>
    /// 过滤条件只有 数量 &gt; 0（v1 的 if need &lt;= 0: continue）：
    /// NaN 会原样透传（Python 里 nan &lt;= 0 同样为假），与 v1 一致。纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static IEnumerable<PlanMaterialNeed> SciencePlanNeeds(
        PlanAggregateRow plan,
        IEnumerable<PlanMaterialNeed> requirements)
    {
        ArgumentNullException.ThrowIfNull(requirements);

        if (!ContributesNeed(plan))
        {
            yield break;
        }

        foreach (var requirement in requirements)
        {
            if (requirement.Quantity > 0)
            {
                yield return requirement;
            }
        }
    }

    /// <summary>合并强制启动计划的材料缺口（v1 第 1b 步）。</summary>
    /// <param name="plan">计划行（只用于判定总作业数）。</param>
    /// <param name="shortages">解析自 material_short 的缺口条目。</param>
    /// <returns>缺口条目；计划无贡献时为空。</returns>
    /// <remarks>
    /// <para>
    /// 「强制启动」留下的缺口本身就是待采购的东西，并入需求时**不排除自制件**
    /// （v1 注释：与旧口径一致）—— 缺口是按实际扣料算出来的，已经是净额。
    /// </para>
    /// <para>
    /// **与另两个取料分支不同：本分支不看 product_type_id。** v1 的 1b 段只判
    /// material_short 是否为空与总作业数（前面就没有 if not pid 那一跳），
    /// 所以「有缺口、产物 id 却是 0」的行在 v1 里照样并入需求。这里照抄，不顺手补校验 ——
    /// 补了就是单方面收紧口径，会少报要买的料。
    /// </para>
    /// <para>0 轮的产线根本没在启动，它的缺口不是要买的东西，整条跳过。纯函数，无副作用。</para>
    /// </remarks>
    public static IEnumerable<PlanMaterialNeed> ShortagePlanNeeds(
        PlanAggregateRow plan,
        IEnumerable<PlanMaterialNeed> shortages)
    {
        ArgumentNullException.ThrowIfNull(shortages);

        if (TotalRuns(plan) <= 0)
        {
            yield break;
        }

        foreach (var shortage in shortages)
        {
            yield return shortage;
        }
    }

    /// <summary>跨计划合并需求并扣各机库库存（v1 第 3 步）。</summary>
    /// <param name="groupNeed">「机库 → 材料 → 需求量」桶。</param>
    /// <param name="inventoryByHangar">「机库 → 材料 → 库存量」；缺键按 0。</param>
    /// <returns>需求 / 库存 / 需采购 三张按材料汇总的表。</returns>
    /// <remarks>
    /// <para>
    /// 逐机库各扣各的：to_buy = max(0, need − owned)，再把三个量分别跨机库累加。
    /// 因此**库存富余不跨机库抵扣**，且 Owned 会如实反映库存，哪怕它大于需求
    /// （用户要看「这台机库里有这么多」）。
    /// </para>
    /// <para>
    /// 只含 groupNeed 里出现过的材料；to_buy 为 0 的条目会保留，因为下游行还要显示「库存够」。
    /// 纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static PlanNeedMerge MergeWithInventory(
        IReadOnlyDictionary<int?, Dictionary<int, double>> groupNeed,
        IReadOnlyDictionary<int?, IReadOnlyDictionary<int, double>> inventoryByHangar)
    {
        ArgumentNullException.ThrowIfNull(groupNeed);
        ArgumentNullException.ThrowIfNull(inventoryByHangar);

        var needMap = new Dictionary<int, double>();
        var ownedMap = new Dictionary<int, double>();
        var toBuyMap = new Dictionary<int, double>();

        foreach (var pair in groupNeed)
        {
            // v1 对 gid=None 的桶根本不查库存（第 2 步里 continue 掉了），等价于「没有库存可扣」。
            // 这里显式忽略 null 键下的库存表：即便调用方传了，也不能拿它抵扣 —— 否则需求和扣减
            // 会落在两套归属上，用户看到的 owned 与界面上的机库库存对不起来。
            var inventory = EmptyInventory;
            if (pair.Key is not null && inventoryByHangar.TryGetValue(pair.Key, out var found))
            {
                inventory = found;
            }

            foreach (var (typeId, needAmount) in pair.Value)
            {
                inventory.TryGetValue(typeId, out var owned);
                var toBuy = Math.Max(0, needAmount - owned);

                needMap.TryGetValue(typeId, out var needSum);
                needMap[typeId] = needSum + needAmount;

                ownedMap.TryGetValue(typeId, out var ownedSum);
                ownedMap[typeId] = ownedSum + owned;

                toBuyMap.TryGetValue(typeId, out var toBuySum);
                toBuyMap[typeId] = toBuySum + toBuy;
            }
        }

        return new PlanNeedMerge(needMap, ownedMap, toBuyMap);
    }

    /// <summary>价格倍率归一：非正数回落到 1.0。</summary>
    /// <param name="priceMultiplier">工具栏「材料/成品倍率」。</param>
    /// <returns>可用的倍率。</returns>
    /// <remarks>
    /// settings.json 可手改，不能信。NaN 会原样透传（Python 里 nan &lt;= 0 同样为假），与 v1 一致。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double NormalizePriceMultiplier(double priceMultiplier)
        => priceMultiplier <= 0 ? 1.0 : priceMultiplier;

    /// <summary>按价格类型取价，缺省回退另一个来源（v1 _pick_price）。</summary>
    /// <param name="quote">该材料的报价。</param>
    /// <param name="priceType">buy 取买价，其余一律取卖价。</param>
    /// <returns>单价；两边都没有数据时为 0。</returns>
    /// <remarks>
    /// 回退条件在 v1 里是 if val（**真假判定**，不是 is None）：
    /// 取到 0 会回退另一侧，取到负数不会。异常负价照旧透传。纯函数，无副作用。
    /// </remarks>
    public static double ResolvePrice(MarketQuote quote, string priceType)
    {
        if (string.Equals(priceType, "buy", StringComparison.Ordinal))
        {
            return quote.Buy != 0 ? quote.Buy : quote.Sell;
        }

        return quote.Sell != 0 ? quote.Sell : quote.Buy;
    }

    /// <summary>同一枢纽的挂单价差，按采购量换算成金额（v1 _spread）。</summary>
    /// <param name="quote">该材料的报价。</param>
    /// <param name="quantity">需采购量。</param>
    /// <returns>(卖价 − 买价) × 数量；任一侧没有挂单（不大于 0）时为 <see langword="null"/>。</returns>
    /// <remarks>
    /// <para>
    /// 乘数量而不是给单价差：这一列在表里与「总价」并排，读的是「这单料在卖买两边差多少钱」。
    /// 给单价差（如 15,888.00）会被读成单价，和旁边 2,394 × 17,490 的总价对不上。
    /// </para>
    /// <para>
    /// <see langword="null"/> 而不是 0：单边挂单时「差价」根本算不出来，给 0 会被读成「卖买同价」。
    /// **不吃价格倍率**：倍率是「跨区运费/溢价」的模拟，而价差是市场事实本身
    /// （采购小助手本来也不接受倍率参数）。纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static double? CalcSpread(MarketQuote quote, double quantity)
    {
        if (quote.Sell <= 0 || quote.Buy <= 0)
        {
            return null;
        }

        return (quote.Sell - quote.Buy) * quantity;
    }

    /// <summary>组装采购行与合计（v1 第 5 步）。</summary>
    /// <param name="merged">合并后的需求三表。</param>
    /// <param name="prices">材料报价；缺键按 0。</param>
    /// <param name="volumes">材料单件体积；缺键按 0。</param>
    /// <param name="priceType">价格类型：buy 取买价，其余取卖价。</param>
    /// <param name="priceMultiplier">材料倍率，非正数按 1.0。</param>
    /// <returns>按 type_id 升序的行 + 总成本 + 总体积。</returns>
    /// <remarks>
    /// <para>
    /// 行按 type_id **升序**（v1 sorted(to_buy_map)）：表格与复制的顺序必须稳定，
    /// 不能跟着字典的插入顺序飘。需采购量为 0 的行同样输出（表里要显示「库存够」）。
    /// </para>
    /// <para>
    /// 恒等式：Total == ToBuy × Price、Volume == ToBuy × 单件体积。
    /// 倍率只乘单价（Price 与 Total 同步缩放），不乘需求量与体积。纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static ProcurementResult BuildProcurementRows(
        PlanNeedMerge merged,
        IReadOnlyDictionary<int, MarketQuote> prices,
        IReadOnlyDictionary<int, double> volumes,
        string priceType = "sell",
        double priceMultiplier = 1.0)
    {
        ArgumentNullException.ThrowIfNull(merged);
        ArgumentNullException.ThrowIfNull(prices);
        ArgumentNullException.ThrowIfNull(volumes);

        var multiplier = NormalizePriceMultiplier(priceMultiplier);
        var rows = new List<ProcurementRow>(merged.ToBuy.Count);
        var totalCost = 0.0;
        var totalVolume = 0.0;

        foreach (var typeId in SortedKeys(merged.ToBuy))
        {
            var toBuy = merged.ToBuy[typeId];

            if (!prices.TryGetValue(typeId, out var quote))
            {
                quote = default;
            }

            if (!volumes.TryGetValue(typeId, out var unitVolume))
            {
                unitVolume = 0.0;
            }

            var price = ResolvePrice(quote, priceType) * multiplier;
            var subtotal = toBuy * price;
            var volume = toBuy * unitVolume;

            rows.Add(new ProcurementRow(
                typeId,
                merged.Need[typeId],
                merged.Owned[typeId],
                toBuy,
                price,
                subtotal,
                volume,
                CalcSpread(quote, toBuy)));

            totalCost += subtotal;
            totalVolume += volume;
        }

        return new ProcurementResult(rows, totalCost, totalVolume);
    }

    /// <summary>待采购聚合的完整后段（v1 aggregate_procurement 的第 3–5 步）。</summary>
    /// <param name="groupNeed">「机库 → 材料 → 需求量」桶（由 <see cref="AccumulateNeed"/> 逐条累加而来）。</param>
    /// <param name="inventoryByHangar">「机库 → 材料 → 库存量」。没有条目的机库视为零库存。</param>
    /// <param name="prices">材料报价。</param>
    /// <param name="volumes">材料单件体积。</param>
    /// <param name="priceType">价格类型。</param>
    /// <param name="priceMultiplier">材料倍率。</param>
    /// <returns>采购行、总成本、总体积。</returns>
    /// <remarks>
    /// 前段（取每个计划的材料、排除自制件、按机库分组）在领域层由
    /// <see cref="ManufacturingPlanNeeds"/> / <see cref="SciencePlanNeeds"/> / <see cref="ShortagePlanNeeds"/>
    /// 产出需求序列后交给本方法，数据读取留在上层。纯函数，无副作用。
    /// </remarks>
    public static ProcurementResult AggregateProcurement(
        IReadOnlyDictionary<int?, Dictionary<int, double>> groupNeed,
        IReadOnlyDictionary<int?, IReadOnlyDictionary<int, double>> inventoryByHangar,
        IReadOnlyDictionary<int, MarketQuote> prices,
        IReadOnlyDictionary<int, double> volumes,
        string priceType = "sell",
        double priceMultiplier = 1.0)
        => BuildProcurementRows(
            MergeWithInventory(groupNeed, inventoryByHangar),
            prices,
            volumes,
            priceType,
            priceMultiplier);

    /// <summary>格式化溢出信息为短文本（v1 _format_overflow）。</summary>
    /// <param name="details">溢出明细。</param>
    /// <returns>无溢出时为 <see cref="OverflowEmptyText"/>；否则「名称溢出N个」逗号分隔。</returns>
    /// <remarks>
    /// <para>最多显示 3 条，超出时尾部补「…等N项」（N 是**总条数**，不是剩余条数）。</para>
    /// <para>
    /// 数字按整数渲染：v1 的 step.runs × per_run − step.qty 三项实际都是 int
    /// （总产出量由 int 轮数相乘、calc_material_for_runs 返回 int），f-string 得到「62」而不是「62.0」；
    /// 本移植的 BomStep.Qty 是 double，故对整数值显式去掉小数点，保持输出逐字一致。
    /// 纯函数，无副作用。
    /// </para>
    /// </remarks>
    public static string FormatOverflow(IReadOnlyList<MaterialOverflow> details)
    {
        ArgumentNullException.ThrowIfNull(details);

        if (details.Count == 0)
        {
            return OverflowEmptyText;
        }

        var parts = new List<string>(4);
        var shown = Math.Min(3, details.Count);
        for (var i = 0; i < shown; i++)
        {
            var detail = details[i];
            parts.Add(string.Concat(
                detail.Name,
                "溢出",
                FormatQuantity(detail.Overflow),
                "个"));
        }

        if (details.Count > 3)
        {
            parts.Add(string.Concat("…等", details.Count.ToString(CultureInfo.InvariantCulture), "项"));
        }

        return string.Join(", ", parts);
    }

    /// <summary>单条计划的产出数据，含中间产品的批量溢出（v1 calculate_output_with_overflow 的一行）。</summary>
    /// <param name="reader">蓝图数据访问端口（领域端口，非数据库）。</param>
    /// <param name="plan">计划行。</param>
    /// <param name="planName">计划展示名（v1 优先取 product_name，缺失才查库）。</param>
    /// <param name="materialCost">材料成本（原样带出）。</param>
    /// <param name="profit">利润（原样带出）。</param>
    /// <param name="marginPercent">利润率（原样带出）。</param>
    /// <param name="sellPrice">成品卖单价；无报价传 0。</param>
    /// <param name="selfMade">
    /// 自制产物集合。**必须是对全量计划算出来的**（<see cref="SelfMadeTypeIds"/>），
    /// 否则纯采购的计划会报出「假的材料溢出」。
    /// </param>
    /// <param name="names">材料展示名；缺键回退成 type_id 字符串。</param>
    /// <param name="defaultMeLevel">计划自身 ME 为 0 时使用的兜底等级。</param>
    /// <param name="maxDepth">BOM 递归深度上限（v1 此处的默认值是 4）。</param>
    /// <returns>产出量、价值、利润、溢出明细与溢出文案。</returns>
    /// <remarks>
    /// <para>
    /// **溢出只在真的自制时才成立**：walk_bom 走到的中间产品必须同时出现在
    /// <paramref name="selfMade"/> 里（即这批计划中确实存在指向它的子项产线）才判溢出。
    /// 只看 SDE「这件有制造蓝图」会把**全部直接采购**的计划也报成溢出
    /// （实测 R.A.M.-装甲/船体科技「溢出 62 个」、R.A.M.-能源科技「91 个 / 65 个」），
    /// 而用户根本没造过 —— 列名又叫「材料溢出」，必然被读成 bug。
    /// </para>
    /// <para>
    /// 遍历用**全局 seen**（<see cref="BomSeenMode.Global"/>）：共享中间产品只计一次，
    /// 与 v1 的 seen_mode="global" 一致。
    /// </para>
    /// <para>
    /// 口径注意：本函数的产出量按 <see cref="OutputTotalQuantity"/>（0 轮兜成 1 轮），
    /// 与采购需求的 <see cref="TotalRuns"/>（0 轮就是 0）**故意不同**，见那两处的说明。
    /// </para>
    /// <para>副作用仅来自 <paramref name="reader"/> 的实现（通常是查库）。</para>
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="reader"/> 或 <paramref name="names"/> 为 null。</exception>
    public static PlanOutputResult CalculatePlanOutput(
        IBlueprintReader reader,
        PlanAggregateRow plan,
        string planName,
        double materialCost,
        double profit,
        double marginPercent,
        double sellPrice,
        IReadOnlySet<int> selfMade,
        IReadOnlyDictionary<int, string> names,
        int defaultMeLevel = 0,
        int maxDepth = 4)
    {
        ArgumentNullException.ThrowIfNull(reader);
        ArgumentNullException.ThrowIfNull(selfMade);
        ArgumentNullException.ThrowIfNull(names);

        var totalQuantity = OutputTotalQuantity(plan);
        var meLevel = EffectiveMeLevel(plan, defaultMeLevel);

        var overflowDetails = new List<MaterialOverflow>();
        foreach (var step in BomExpander.WalkBom(
            reader,
            plan.ProductTypeId,
            totalQuantity,
            meLevel: meLevel,
            maxDepth: maxDepth,
            seenMode: BomSeenMode.Global))
        {
            if (step.Blueprint is null)
            {
                continue; // 叶子（无蓝图 / 环 / 深度封顶）→ 无溢出
            }

            if (!selfMade.Contains(step.TypeId))
            {
                continue; // 没有子项产线 → 这件是买来的，不判溢出
            }

            var perRunOutput = step.Blueprint.Value.PerRunOutput;
            var produced = step.Runs * (double)perRunOutput;
            var overflow = produced - step.Qty;
            if (overflow > 0)
            {
                overflowDetails.Add(new MaterialOverflow(
                    step.TypeId,
                    names.TryGetValue(step.TypeId, out var name)
                        ? name
                        : step.TypeId.ToString(CultureInfo.InvariantCulture),
                    step.Qty,
                    perRunOutput,
                    step.Runs,
                    produced,
                    overflow));
            }
        }

        return new PlanOutputResult(
            planName,
            plan.ProductTypeId,
            totalQuantity,
            sellPrice * totalQuantity,
            materialCost,
            profit,
            marginPercent,
            sellPrice,
            plan.Status,
            overflowDetails,
            FormatOverflow(overflowDetails),
            overflowDetails.Count > 0);
    }

    /// <summary>没有库存记录的机库用的空表（只读，可安全共享）。</summary>
    private static readonly IReadOnlyDictionary<int, double> EmptyInventory =
        new Dictionary<int, double>();

    /// <summary>按 type_id 升序取键（v1 sorted(dict) 的确定性顺序）。</summary>
    /// <param name="source">待排序的字典。</param>
    /// <returns>升序的 type_id 序列。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    private static IEnumerable<int> SortedKeys(IReadOnlyDictionary<int, double> source)
    {
        var keys = new List<int>(source.Count);
        keys.AddRange(source.Keys);
        keys.Sort();
        return keys;
    }

    /// <summary>数量渲染：整数值不带小数点，其余用最短往返表示。</summary>
    /// <param name="value">要渲染的数。</param>
    /// <returns>稳定、与区域设置无关的字符串。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    /// <summary>
    /// 把整数值的 double 渲染成不带小数点的字符串，保持与 v1 输出逐字一致。
    /// </summary>
    /// <remarks>
    /// v1 的 <c>_format_overflow</c> 三个操作数实际都是 <c>int</c>，f-string 得「62」；
    /// 而 <see cref="MaterialOverflow"/> 的数量用 <c>double</c> 承载（BOM 树里可能是小数）。
    /// 直接 <c>ToString()</c> 会给「62.0」，与 v1 的「62」不一致。
    /// 这层格式化是移植时**新增**的，v1 没有 —— 目的是保住输出一致，不是改语义。
    /// 判定用「值与四舍五入到整数后相等」，避免浮点表示误差。
    /// </remarks>
    private static string FormatQuantity(double value)
        => double.IsFinite(value) && Math.Truncate(value) == value
            ? value.ToString("0", CultureInfo.InvariantCulture)
            : value.ToString(CultureInfo.InvariantCulture);
}
