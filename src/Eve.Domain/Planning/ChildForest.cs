// 子项森林：把「母项需求」沿 BOM 全局传播，逐层定稿 (runs, parallels)，产出全局共享的子项节点。
using Eve.Domain.Bom;
using Eve.Domain.Formulas;

namespace Eve.Domain.Planning;

/// <summary>
/// 一张可制造配方（v1 <c>_find_blueprint_for_product</c> + <c>_get_materials</c> 的合并快照）。
/// </summary>
/// <remarks>
/// 领域层不碰数据库：这两个查询在 v1 是 <c>services/bom_expander.py</c> 的私有函数，
/// 在 C# 侧由调用方（Infrastructure）一次性取好，用「产物 type_id → 本记录」的字典传进来，
/// 形状与 <see cref="IBlueprintReader"/> 保持一致。
/// 纯数据，无副作用。
/// </remarks>
public readonly record struct ChildForestRecipe
{
    /// <summary>构造一张配方快照。</summary>
    /// <param name="blueprintTypeId">蓝图 type_id。</param>
    /// <param name="outputQty">单轮产出（≤ 0 时按 1 计，对齐 v1 的 <c>output_qty or 1</c>）。</param>
    /// <param name="materials">每轮材料清单 <c>(材料 type_id, 基础量)</c>；顺序即展开顺序，<c>null</c> 视为无材料。</param>
    /// <remarks>纯数据构造，无副作用。</remarks>
    public ChildForestRecipe(
        int blueprintTypeId,
        int outputQty,
        IReadOnlyList<(int MaterialTypeId, int Quantity)>? materials = null)
    {
        BlueprintTypeId = blueprintTypeId;
        OutputQty = outputQty;
        Materials = materials ?? Array.Empty<(int MaterialTypeId, int Quantity)>();
    }

    /// <summary>蓝图 type_id。</summary>
    public int BlueprintTypeId { get; }

    /// <summary>单轮产出（未夹取，使用处按 <c>Math.Max(qty, 1)</c> 兜底）。</summary>
    public int OutputQty { get; }

    /// <summary>每轮材料清单，永不为 <c>null</c>。</summary>
    public IReadOnlyList<(int MaterialTypeId, int Quantity)> Materials { get; }
}

/// <summary>
/// 库存蓝图的 ME/TE 等级（v1 <c>best_inventory_blueprint</c> 返回里算法真正用到的两个字段）。
/// </summary>
/// <param name="MeLevel">材料效率等级。</param>
/// <param name="TeLevel">时间效率等级。</param>
/// <remarks>纯数据，无副作用。</remarks>
public readonly record struct InventoryBlueprintLevel(int MeLevel, int TeLevel);

/// <summary>
/// 参与重放的母项行：只保留 <see cref="ChildForest"/> 真正读到的字段。
/// </summary>
/// <param name="PlanId">计划行 id（v1 <c>row["id"]</c>），子项来源引用记的就是它。</param>
/// <param name="ProductTypeId">母项产物 type_id。</param>
/// <param name="Runs">母项字面轮数；≤ 0 时按 1 计（v1 <c>max(int(runs or 1), 1)</c>）。</param>
/// <param name="Parallels">母项并行产线数；≤ 0 时按 1 计。</param>
/// <param name="MeLevel">母项材料效率等级，用于折算一级材料需求。</param>
/// <param name="ChildLevel">子项层级（v1 <c>sub_level</c>）；母项应为 0，非 0 的母项不计 source 引用。</param>
/// <remarks>
/// 调用方必须**先筛好活跃母项**：v1 的 <c>_is_active</c> / <c>_collect_mothers</c> 属于上游
/// <c>rebuild_children</c>，不在本次移植范围，本方法不做状态判断。
/// 纯数据，无副作用。
/// </remarks>
public readonly record struct ActiveMotherPlan(
    int PlanId,
    int ProductTypeId,
    int Runs,
    int Parallels,
    int MeLevel,
    int ChildLevel = 0);

/// <summary>
/// 排产折算结果：<c>(并行产线数, 每条线轮数, 净需求线·轮数)</c>。
/// </summary>
/// <param name="Parallels">最终并行产线数。</param>
/// <param name="Runs">**每条**产线的轮数（不是总轮数）。</param>
/// <param name="NetLines">扣完库存后的净轮数（v1 返回值第三项，调用方通常丢弃，保留以便对拍）。</param>
/// <remarks>纯数据，无副作用。</remarks>
public readonly record struct NetRunsResult(int Parallels, int Runs, int NetLines);

/// <summary>
/// 子项森林的一个节点（v1 <c>compute_child_forest</c> 的 <c>nodes[type_id]</c> 字典项）。
/// </summary>
/// <remarks>
/// <para>
/// 属性是只读的对外视图，内部由 <see cref="ChildForest"/> 改写；调用方拿到的是本轮重采样的结果，
/// 不要跨轮复用。
/// </para>
/// <para>
/// **数值域**：v1 是 Python 任意精度整数，C# 侧按仓库既有口径用 <see cref="int"/>（计划表列本身是整数）。
/// 真实计划里需求是十万到亿级，不会撞上 int32 上界；中间算术仍用 <c>long</c> 再落回 int。
/// </para>
/// <para>纯数据容器，无副作用。</para>
/// </remarks>
public sealed class ChildForestNode
{
    /// <summary>尚未被任何一层写入时的层级初值（v1 的哨兵值 <c>99</c>）。</summary>
    public const int UnreachedLevel = 99;

    /// <summary>创建节点。</summary>
    /// <param name="firstMother">首个撞上该产物的母项（v1 <c>first_mother</c>）。</param>
    /// <param name="productTypeId">产物 type_id。</param>
    /// <param name="blueprintTypeId">蓝图 type_id。</param>
    /// <param name="outputQty">单轮产出，≤ 0 时按 1 计。</param>
    /// <remarks>仅由 <see cref="ChildForest"/> 调用；构造本身无副作用。</remarks>
    internal ChildForestNode(ActiveMotherPlan firstMother, int productTypeId, int blueprintTypeId, int outputQty)
    {
        FirstMother = firstMother;
        ProductTypeId = productTypeId;
        BlueprintTypeId = blueprintTypeId;
        OutputQty = outputQty < 1 ? 1 : outputQty;
        SubLevel = UnreachedLevel;
    }

    /// <summary>
    /// 首个撞上该产物的母项（v1 <c>first_mother</c>）：库存抵扣与入库归属都按它取。
    /// </summary>
    /// <remarks>
    /// 共享组件被多个母项引用时，这个字段是**先到先得**的，不随后续引用改写 —— 这正是 v1 的行为：
    /// 共享节点「挂在首个引用母项的组下」，机库也按那个母项取。
    /// </remarks>
    internal ActiveMotherPlan FirstMother { get; }

    /// <summary>首个撞上该产物的母项 id，即库存快照里取哪一档。</summary>
    public int FirstMotherPlanId => FirstMother.PlanId;

    /// <summary>产物 type_id，同时是节点在森林里的键。</summary>
    public int ProductTypeId { get; }

    /// <summary>蓝图 type_id。</summary>
    public int BlueprintTypeId { get; internal set; }

    /// <summary>每条产线每轮产出，已夹到 ≥ 1。</summary>
    public int OutputQty { get; internal set; }

    /// <summary>
    /// 本轮收齐的总需求 = 所有引用方按各自当前 <c>runs × parallels × ME</c> 折算的用量之和。
    /// 共享组件在这里**跨母项相加**，这是「共享组件只排一条产线」的全部由来。
    /// </summary>
    public int Demand { get; internal set; }

    /// <summary>**每条**产线的轮数；需求 ≤ 0 时为 0（0 就是 0，不兜成 1）。</summary>
    public int Runs { get; internal set; }

    /// <summary>并行产线数，恒 ≥ 1；既有行的并行数会在建节点时被继承。</summary>
    public int Parallels { get; internal set; }

    /// <summary>材料效率等级（无库存蓝图时为 0）。</summary>
    public int MeLevel { get; internal set; }

    /// <summary>时间效率等级（无库存蓝图时为 0）。</summary>
    public int TeLevel { get; internal set; }

    /// <summary>是否存在库存蓝图记录 —— 与「ME 为 0」是两回事，界面要区分才保留。</summary>
    public bool HasBlueprint { get; internal set; }

    /// <summary>离母项最近的那一层的层级值（母项的直接材料为 1）；无人认领时为 99。</summary>
    public int SubLevel { get; internal set; }

    /// <summary>
    /// 引用该节点的母项 id 集合（v1 <c>node["sources"]</c>，只有 <see cref="ActiveMotherPlan.ChildLevel"/> 为 0 的母项计入）。
    /// </summary>
    /// <remarks>
    /// 共享组件的「我到底被哪几个母项要」由这个集合表达；<see cref="FirstMotherPlanId"/> 只记首个。
    /// 返回的是内部集合的只读视图，调用方不要强转回 <see cref="HashSet{T}"/> 再改。
    /// </remarks>
    public IReadOnlySet<int> SourceMotherIds => SourceMotherIdsInternal;

    /// <summary>直接上级产物 type_id 集合（v1 <c>node["parents"]</c>），可用于还原父子边。</summary>
    /// <remarks>返回的是内部集合的只读视图，调用方不要强转回 <see cref="HashSet{T}"/> 再改。</remarks>
    public IReadOnlySet<int> ParentTypeIds => ParentTypeIdsInternal;

    /// <summary>来源母项集合的可写实例。</summary>
    internal HashSet<int> SourceMotherIdsInternal { get; } = new();

    /// <summary>上级产物集合的可写实例。</summary>
    internal HashSet<int> ParentTypeIdsInternal { get; } = new();
}

/// <summary>
/// v1 <c>services/plan_rebuild.py</c> 的核心算法移植：全局需求传播 + 逐层排产折算。
/// </summary>
/// <remarks>
/// <para>
/// 移植自 v1 <c>compute_child_forest</c> / <c>_finalize_runs</c> / <c>plan_net_runs</c> / <c>_accumulate</c>
/// 四个函数；DB 访问（<c>_find_blueprint_for_product</c>、<c>_get_materials</c>、<c>best_inventory_blueprint</c>）
/// 全部上移为入参字典，本类不碰 IO、不持有连接。
/// </para>
/// <para>
/// <b>键是产物 type_id，不是 (母项, 产物)</b>：这是 v1 的刻意设计 —— 「共享组件跨母项合并为一行」。
/// 两个母项都要的 T2 组件只排一条产线，需求相加后再统一折算并行数与每条线的轮数。
/// 若按母项拆键，同一个组件会被拆成两份互不相干的排产，总轮数会被取整放大。
/// 共享节点「挂在首个引用母项的组下」，机库也按那个母项取（v1 原样保留，见 <see cref="ChildForestNode.FirstMotherPlanId"/>）。
/// </para>
/// <para>
/// **为什么要多轮迭代**：需求沿 BOM 自上而下传播，而上一层的 <c>runs</c> 要用**它自己收齐的整份需求**折算。
/// 共享中间件（多个下级都要的那种 T2 组件）在第一轮只收到先到的那部分需求，据此折出的 runs 会偏小；
/// 只有反复「收需求 → 定稿 runs → 展开下级」直到 <c>(runs, parallels)</c> 不再变化，才是真值。
/// </para>
/// <para>本类全部为纯静态方法：无 IO、无全局状态、不修改入参对象。</para>
/// </remarks>
public static class ChildForest
{
    /// <summary>迭代收敛上限：跨层共享的组件需求在 2–3 轮内稳定，留足余量（v1 <c>_MAX_ROUNDS</c>）。</summary>
    public const int ConvergenceRoundLimit = 10;

    /// <summary>排产口径的唯一真源：净需求 → <c>(并行数, 每条线轮数, 净需求线·轮数)</c>（v1 <c>plan_net_runs</c>）。</summary>
    /// <param name="demand">扣库存前的本轮总需求。</param>
    /// <param name="outputPerRun">每条线每轮产出，≤ 0 按 1 计。</param>
    /// <param name="available">该产物已有的库存量（按节点所属母项的机库口径取），可 ≤ 0。</param>
    /// <param name="parallels">上一轮定下的并行数（或既有行继承来的初值），≤ 0 按 1 计。</param>
    /// <returns>
    /// <see cref="NetRunsResult.Parallels"/> 为最终并行数，<see cref="NetRunsResult.Runs"/> 为**每条线**的轮数。
    /// </returns>
    /// <remarks>
    /// <para><b>库存抵扣口径</b>：库存只抵「整轮的产出」，不抵零头。</para>
    /// <list type="number">
    /// <item><description><c>coveredLines = min(available / perRun, totalRuns)</c>：整份库存能顶掉几条线的整轮需求。</description></item>
    /// <item><description>全被抵完（<c>remainingLines ≤ 0</c>）→ 返回 <c>(lines, 1, 0)</c>：**保留并行数，runs 记 1**。
    /// 记 1 而不是 0 是「线还开着」的语义，与「需求为 0 时 runs=0」是两回事。</description></item>
    /// <item><description>否则按剩余净轮数重新摊并行数（见下）。</description></item>
    /// </list>
    /// <para>
    /// <b>runs 摊并行数的口径</b>：候选 <c>p ∈ [1, lines]</c>，各自 <c>r = ceil(remainingLines / p)</c>
    /// （即「把净轮数平均摊到 p 条线上」）；超出件数 <c>exceed = p × r × perRun − remainingLines × perRun</c>，
    /// 容忍度上限 <c>limit = lines × perRun</c>（「多造一轮整批」以内可接受）。
    /// 在容忍度内取**轮数最少**（净需求 13 / 5 条线 → 5×3=15 而不是 1×13），
    /// 并列时超出件数少的优先、再并列取并行数大的。
    /// 数学上一定有解（<c>p = lines</c> 时 <c>exceed &lt; limit</c>），保险分支只为与 v1 逐字对齐。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static NetRunsResult PlanNetRuns(int demand, int outputPerRun, int available, int parallels)
    {
        if (demand <= 0)
        {
            return new NetRunsResult(parallels, 0, 0);
        }

        var perRun = Math.Max(outputPerRun, 1);
        var lines = Math.Max(parallels, 1);

        var totalRuns = CeilingDivide(demand, perRun);
        var coveredLines = Math.Min(FloorDivide(available, perRun), totalRuns);
        var remainingLines = totalRuns - coveredLines;

        if (remainingLines <= 0)
        {
            // 库存已覆盖全部整轮需求：线还开着，但不必再排流程。
            return new NetRunsResult(lines, 1, 0);
        }

        if (lines == 1)
        {
            return new NetRunsResult(1, (int)remainingLines, (int)remainingLines);
        }

        // 容忍度 = 一轮的整批产出（件）。
        var limit = (long)lines * perRun;
        var candidates = new List<(long Exceed, long Runs, int NegativeParallels)>(lines);
        for (var p = 1; p <= lines; p++)
        {
            var r = CeilingDivide(remainingLines, p);
            var exceed = (p * r * perRun) - (remainingLines * perRun);
            candidates.Add((exceed, r, -p));
        }

        var within = candidates.FindAll(c => c.Exceed <= limit);
        var pool = within.Count > 0 ? within : candidates;
        pool.Sort(static (left, right) =>
        {
            var byRuns = left.Runs.CompareTo(right.Runs);
            if (byRuns != 0)
            {
                return byRuns;
            }

            var byExceed = left.Exceed.CompareTo(right.Exceed);
            return byExceed != 0 ? byExceed : left.NegativeParallels.CompareTo(right.NegativeParallels);
        });

        var best = pool[0];
        return new NetRunsResult(-best.NegativeParallels, (int)best.Runs, (int)remainingLines);
    }

    /// <summary>
    /// v1 <c>_finalize_runs</c> 的纯函数形态：把本轮收齐的 demand 折算成 <c>(parallels, runs)</c>。
    /// </summary>
    /// <param name="demand">本轮收齐的总需求。</param>
    /// <param name="outputQty">每条线每轮产出。</param>
    /// <param name="available">库存量。</param>
    /// <param name="parallels">上一轮的并行数（作为寻优起点）。</param>
    /// <returns>折算后的排产结果。</returns>
    /// <remarks>
    /// <para>需求 ≤ 0 时返回 <c>(原并行数, runs=0)</c>：**并行数原样不动**，只有 runs 归零
    /// （v1 的 <c>_finalize_runs</c> 在这条分支上只写 <c>runs</c> 就返回）。</para>
    /// <para>幂等：对已定稿的节点再算一次，结果不变。纯函数，无副作用。</para>
    /// </remarks>
    public static NetRunsResult ResolveRunsAndParallels(int demand, int outputQty, int available, int parallels)
    {
        if (demand <= 0)
        {
            return new NetRunsResult(parallels, 0, 0);
        }

        return PlanNetRuns(demand, Math.Max(outputQty, 1), available, Math.Max(parallels, 1));
    }

    /// <summary>
    /// 全局需求传播 → 子项森林（v1 <c>compute_child_forest</c>）。
    /// </summary>
    /// <param name="activeMothers">已筛好的活跃母项（调用方负责剔除完工/终态）。</param>
    /// <param name="recipes">产物 type_id → 制造配方快照；查不到视为「该产物没有制造蓝图」，其需求不会被累加。</param>
    /// <param name="inventoryBlueprints">蓝图 type_id → 库存蓝图 ME/TE；缺失视为无库存蓝图（ME/TE 记 0、<see cref="ChildForestNode.HasBlueprint"/> 为 false）。</param>
    /// <param name="existingParallels">产物 type_id → 库里既有行的并行数，用于**继承用户已设的并行**；缺失或为 0 时按 1 计。</param>
    /// <param name="stocks">母项 id → (产物 type_id → 库存量)。库存抵扣按节点「首个撞上它的母项」这一档取。</param>
    /// <returns>
    /// 子项森林：键为产物 type_id，每个节点带齐 demand / runs / parallels / ME-TE / 层级 / 来源母项 / 上级产物。
    /// 需求为 0 且从未展开过的产物不会出现在结果里。
    /// </returns>
    /// <remarks>
    /// <para>算法主干（与 v1 逐句对应）：</para>
    /// <list type="number">
    /// <item><description>快照上一轮的 <c>(runs, parallels)</c>，然后把所有节点的 demand 归零重算 —— **只归零 demand，parallels 继续沿用上一轮**，它是寻优起点。</description></item>
    /// <item><description>母项 → 一级材料：<c>runs × parallels</c> 当总轮数，走 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/> 折算后累加。这一层**只累需求、不展开**。</description></item>
    /// <item><description>按 <c>(层级, 产物 id)</c> 由浅到深展开：轮到自己时需求已收齐 → 定稿 runs → 再用定稿的 runs 折算下级材料。
    /// 键先取快照，本轮中途新建的节点下一轮才展开（需求已记上，不会丢）。</description></item>
    /// <item><description>任一轮 <c>(runs, parallels)</c> 有变化就再来一轮；**parallels 必须一起比** —— 只比 runs 会在「runs 没变、并行数变了」的那轮提前收敛，库里留下按旧并行数摊出来的值。</description></item>
    /// <item><description>收尾：没赶上快照的节点也定稿一次，别让它们带着 runs=0 出去（定稿幂等）。</description></item>
    /// </list>
    /// <para>
    /// <b>共享组件如何累加</b>：同一个产物反复命中时只建一个节点，需求做加法、层级取最近的那层、
    /// 上级产物与来源母项并入集合；跨母项也不例外 —— 这就是「共享组件跨母项合并为一行」。
    /// </para>
    /// <para>副作用：只读入参，不改动入参集合与其中元素；不做任何 IO。输出为全新的节点对象。</para>
    /// </remarks>
    public static IReadOnlyDictionary<int, ChildForestNode> ComputeChildForest(
        IReadOnlyList<ActiveMotherPlan> activeMothers,
        IReadOnlyDictionary<int, ChildForestRecipe> recipes,
        IReadOnlyDictionary<int, InventoryBlueprintLevel>? inventoryBlueprints = null,
        IReadOnlyDictionary<int, int>? existingParallels = null,
        IReadOnlyDictionary<int, IReadOnlyDictionary<int, int>>? stocks = null)
    {
        ArgumentNullException.ThrowIfNull(activeMothers);
        ArgumentNullException.ThrowIfNull(recipes);

        var nodes = new Dictionary<int, ChildForestNode>();

        for (var round = 0; round < ConvergenceRoundLimit; round++)
        {
            // 上轮定稿的 (runs, parallels) 既作展开基准也作收敛判据。
            var previous = new Dictionary<int, (int Runs, int Parallels)>(nodes.Count);
            foreach (var pair in nodes)
            {
                previous[pair.Key] = (pair.Value.Runs, pair.Value.Parallels);
            }

            foreach (var node in nodes.Values)
            {
                // 只归零 demand：parallels 是寻优起点，不能重置回既有值。
                node.Demand = 0;
            }

            // ① 母项 → level 1：只累需求，展开要等这一层收齐。
            foreach (var mother in activeMothers)
            {
                if (!recipes.TryGetValue(mother.ProductTypeId, out var motherRecipe))
                {
                    continue;
                }

                var rootRuns = RootRuns(mother);
                foreach (var (materialTypeId, materialBase) in motherRecipe.Materials)
                {
                    Accumulate(
                        nodes,
                        mother,
                        materialTypeId,
                        ManufacturingFormulas.CalcMaterialForRuns(materialBase, meLevel: mother.MeLevel, runs: rootRuns),
                        level: 1,
                        parentTypeId: mother.ProductTypeId,
                        recipes,
                        inventoryBlueprints,
                        existingParallels);
                }
            }

            // ② 由浅到深展开：轮到自己时需求已收齐 → 定稿 runs → 展开下级。
            //    顺序按 (sub_level, type_id) 且**先取快照**：本轮中途新建的节点下一轮才展开。
            var openOrder = new List<ChildForestNode>(nodes.Values);
            openOrder.Sort(static (left, right) =>
            {
                var byLevel = left.SubLevel.CompareTo(right.SubLevel);
                return byLevel != 0 ? byLevel : left.ProductTypeId.CompareTo(right.ProductTypeId);
            });

            var changed = false;
            foreach (var node in openOrder)
            {
                FinalizeRuns(node, stocks);
                // 显式写成 (0, 0)：与 v1 的 prev.get(tid, (0, 0)) 一致，新建节点首轮必判为「有变化」。
                var before = previous.TryGetValue(node.ProductTypeId, out var snapshot)
                    ? snapshot
                    : (Runs: 0, Parallels: 0);
                changed |= node.Runs != before.Runs || node.Parallels != before.Parallels;

                if (node.Runs <= 0)
                {
                    continue;
                }

                if (!recipes.TryGetValue(node.ProductTypeId, out var recipe))
                {
                    continue;
                }

                foreach (var (materialTypeId, materialBase) in recipe.Materials)
                {
                    Accumulate(
                        nodes,
                        node.FirstMother,
                        materialTypeId,
                        ManufacturingFormulas.CalcMaterialForRuns(materialBase, meLevel: node.MeLevel, runs: node.Runs),
                        level: node.SubLevel + 1,
                        parentTypeId: node.ProductTypeId,
                        recipes,
                        inventoryBlueprints,
                        existingParallels);
                }
            }

            if (!changed)
            {
                break;
            }
        }

        // 收尾：没赶上快照的节点（本轮新建的）也定稿一次，别让它们带着 runs=0 出去。
        foreach (var node in nodes.Values)
        {
            FinalizeRuns(node, stocks);
        }

        return nodes;
    }

    /// <summary>把 qty 记到 <paramref name="typeId"/> 的需求上，并在需要时建节点（v1 <c>_accumulate</c>）。</summary>
    /// <param name="nodes">当前森林。</param>
    /// <param name="firstMother">该需求此刻归属的母项。</param>
    /// <param name="typeId">被需求的产物 type_id。</param>
    /// <param name="qty">本笔需求量；≤ 0 直接丢弃。</param>
    /// <param name="level">该产物所处的层级。</param>
    /// <param name="parentTypeId">直接上级产物 type_id。</param>
    /// <param name="recipes">配方字典。</param>
    /// <param name="inventoryBlueprints">库存蓝图字典。</param>
    /// <param name="existingParallels">既有并行数字典。</param>
    /// <returns>被累加的节点；需求因无配方或数量非正而被丢弃时返回 <c>null</c>。</returns>
    /// <remarks>
    /// <para>
    /// **这里刻意不算 runs**（v1 原注释）：runs 必须等这一层的需求全部收齐后再由 <see cref="FinalizeRuns"/> 统一定稿，
    /// 算早了就是拿半份需求去折算，共享中间件会少排产线。
    /// </para>
    /// <para>副作用：就地改写 <paramref name="nodes"/> 里的节点。</para>
    /// </remarks>
    private static ChildForestNode? Accumulate(
        Dictionary<int, ChildForestNode> nodes,
        ActiveMotherPlan firstMother,
        int typeId,
        int qty,
        int level,
        int parentTypeId,
        IReadOnlyDictionary<int, ChildForestRecipe> recipes,
        IReadOnlyDictionary<int, InventoryBlueprintLevel>? inventoryBlueprints,
        IReadOnlyDictionary<int, int>? existingParallels)
    {
        if (qty <= 0)
        {
            return null;
        }

        if (!recipes.TryGetValue(typeId, out var recipe))
        {
            return null;
        }

        if (!nodes.TryGetValue(typeId, out var node))
        {
            node = new ChildForestNode(firstMother, typeId, recipe.BlueprintTypeId, recipe.OutputQty)
            {
                Parallels = InheritedParallels(existingParallels, typeId),
            };

            // 不用 && 短路 + out var：短路时 found 未赋值，C# 的确定赋值分析
            // 不认「&& 右侧的 out 一定跑过」，必须完全拆开。
            var seen = false;
            var meLevel = 0;
            var teLevel = 0;

            if (inventoryBlueprints is not null
                && inventoryBlueprints.TryGetValue(recipe.BlueprintTypeId, out var found))
            {
                seen = true;
                meLevel = found.MeLevel;
                teLevel = found.TeLevel;
            }

            node.MeLevel = meLevel;
            node.TeLevel = teLevel;
            node.HasBlueprint = seen;
            nodes.Add(typeId, node);
        }

        // v1 仅在母项层级为 0 时把它记进 source 引用（子项被拿去展开时不能再算作来源）。
        if (firstMother.ChildLevel == 0)
        {
            node.SourceMotherIdsInternal.Add(firstMother.PlanId);
        }

        node.ParentTypeIdsInternal.Add(parentTypeId);
        if (level < node.SubLevel)
        {
            node.SubLevel = level;
        }

        node.Demand += qty;
        return node;
    }

    /// <summary>把节点本轮收齐的 demand 折算成 runs/parallels 并写回（v1 <c>_finalize_runs</c>）。</summary>
    /// <param name="node">待定稿的节点。</param>
    /// <param name="stocks">母项 id → (产物 → 库存量)。</param>
    /// <remarks>
    /// 库存按节点所属母项（<see cref="ChildForestNode.FirstMotherPlanId"/>）的那一档取；取不到按 0。
    /// 副作用：改写 <paramref name="node"/> 的 <see cref="ChildForestNode.Runs"/> 与 <see cref="ChildForestNode.Parallels"/>。
    /// </remarks>
    private static void FinalizeRuns(ChildForestNode node, IReadOnlyDictionary<int, IReadOnlyDictionary<int, int>>? stocks)
    {
        if (node.Demand <= 0)
        {
            node.Runs = 0;
            return;
        }

        var available = AvailableStock(node, stocks);
        var resolved = ResolveRunsAndParallels(node.Demand, node.OutputQty, available, node.Parallels);
        node.Parallels = resolved.Parallels;
        node.Runs = resolved.Runs;
    }

    /// <summary>取节点所属母项的库存量（v1 <c>stocks.get(mother_id, {}).get(type_id, 0)</c>）。</summary>
    /// <param name="node">节点。</param>
    /// <param name="stocks">库存快照。</param>
    /// <returns>库存量；链路上任何一段缺失都按 0。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    private static int AvailableStock(ChildForestNode node, IReadOnlyDictionary<int, IReadOnlyDictionary<int, int>>? stocks)
    {
        if (stocks is null || !stocks.TryGetValue(node.FirstMotherPlanId, out var byType) || byType is null)
        {
            return 0;
        }

        return byType.TryGetValue(node.ProductTypeId, out var quantity) ? quantity : 0;
    }

    /// <summary>继承库里既有行的并行数（v1 <c>int(existing_parallels.get(type_id, 1) or 1)</c>）。</summary>
    /// <param name="existingParallels">既有并行数字典。</param>
    /// <param name="typeId">产物 type_id。</param>
    /// <returns>既有并行数；缺失或为 0 时按 1（负数原样返回，由后续折算夹到 ≥ 1，与 v1 的 <c>or 1</c> 一致）。</returns>
    /// <remarks>
    /// **只在建节点时继承一次**：之后每轮由 <see cref="ResolveRunsAndParallels"/> 寻优，
    /// 库里的值只是起点，不是每轮都盖回去的真相 —— 否则用户一改轮数就把自动寻优选出来的并行数打回旧值。
    /// 纯函数，无副作用。
    /// </remarks>
    private static int InheritedParallels(IReadOnlyDictionary<int, int>? existingParallels, int typeId)
    {
        if (existingParallels is null || !existingParallels.TryGetValue(typeId, out var parallels) || parallels == 0)
        {
            return 1;
        }

        return parallels;
    }

    /// <summary>母项的总作业数 = <c>max(runs,1) × max(parallels,1)</c>，夹到 int 域。</summary>
    /// <param name="mother">母项行。</param>
    /// <returns>一级材料的折算轮数。</returns>
    /// <remarks>
    /// v1 是 Python 任意精度整数；这里先按 <c>long</c> 求积再夹到 int32，
    /// 避免 46341 × 46341 这类荒唐输入把乘积回绕成负数（回绕会让下游算出 0 需求）。
    /// 纯函数，无副作用。
    /// </remarks>
    private static int RootRuns(ActiveMotherPlan mother)
    {
        var total = Math.Max((long)mother.Runs, 1) * Math.Max((long)mother.Parallels, 1);
        return total > int.MaxValue ? int.MaxValue : (int)total;
    }

    /// <summary>正数的向上整除（等价于 Python <c>math.ceil(a / b)</c>）。</summary>
    /// <param name="value">被除数，必须 &gt; 0。</param>
    /// <param name="divisor">除数，必须 &gt; 0。</param>
    /// <returns>向上取整的商。</returns>
    /// <remarks>用整数运算而非浮点：浮点在大数上会丢精度。纯函数，无副作用。</remarks>
    private static long CeilingDivide(long value, long divisor) => (value + divisor - 1) / divisor;

    /// <summary>Python 语义的向下整除（<c>//</c>）：负被除数时向负无穷取整。</summary>
    /// <param name="value">被除数，可为负（库存理论上不会为负，但口径要与 v1 一致）。</param>
    /// <param name="divisor">除数，必须 &gt; 0。</param>
    /// <returns>向下取整的商。</returns>
    /// <remarks>C# 的 <c>/</c> 向零截断，负数下与 Python 不同（<c>-3 // 5</c> 是 -1 而不是 0）。纯函数，无副作用。</remarks>
    private static long FloorDivide(long value, long divisor)
    {
        var quotient = value / divisor;
        if (value % divisor != 0 && (value < 0) != (divisor < 0))
        {
            quotient--;
        }

        return quotient;
    }
}
