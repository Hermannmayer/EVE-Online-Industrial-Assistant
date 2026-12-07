using Eve.Domain.Formulas;

namespace Eve.Domain.Planning;

/// <summary>计划行在拆解/删除/组聚合里的最小视图：只含这几个算法真正用到的字段。</summary>
/// <param name="Id">计划主键（<c>production_plans.id</c>）。**必须是真实非 0 主键**：去重与删除集都以它为准，0 会被当作「尚未落库」跳过。</param>
/// <param name="ProductTypeId">产出物类型 ID。</param>
/// <param name="ChildLevel">子项层级；0 = 母项，&gt; 0 = 子项产线。</param>
/// <param name="GroupId">拆解组号；0 = 不属于任何组。</param>
/// <param name="ComponentParentTypeId">父组件类型 ID（仅子项行有意义；0 = 无）。</param>
/// <remarks>
/// 对应 v1 dict 的 id / product_type_id / component_parent_type_id，再加上
/// <c>group_id or group_number</c> 与 <c>child_level or sub_level</c> 两组等价别名。
/// 别名合并的理由：v1 这两处写的是兜底链（前者 UI 层已映射、后者两种叫法并存），
/// 合并成单个 <see cref="GroupId"/> / <see cref="ChildLevel"/> 后调用方择一填入即可，
/// 不必在移植后的每个函数里重复 <c>a or b or 0</c>。
/// 本类型只承载数据，无副作用。
/// </remarks>
public readonly record struct PlanSnapshot(
    long Id,
    int ProductTypeId,
    int ChildLevel,
    int GroupId,
    int ComponentParentTypeId);

/// <summary>组聚合用的计划视图：只含按组挑选母项/子项时用到的字段。</summary>
/// <param name="Id">计划主键；去重键。</param>
/// <param name="GroupId">拆解组号；0 = 不属于任何组，会被跳过。</param>
/// <param name="ChildLevel">子项层级；0 进母项，&gt; 0 进子项。</param>
/// <remarks>对应 v1 <c>collect_group_members</c> 入参 dict 的 id / group_id / child_level。无副作用。</remarks>
public readonly record struct PlanGroupMember(
    long Id,
    int GroupId,
    int ChildLevel);

/// <summary>母项直接材料配方里的一行物料。</summary>
/// <param name="MaterialTypeId">材料类型 ID。</param>
/// <param name="BaseQuantity">蓝图基础材料量（SDE 值，已含 ME0 的浪费口径）。</param>
/// <remarks>对应 v1 <c>_get_materials</c> 返回的 <c>(mat_id, base_qty)</c> 元组。无副作用。</remarks>
public readonly record struct ParentNeedMaterial(
    int MaterialTypeId,
    int BaseQuantity);

/// <summary>一个母项参与需求计算所需的全部输入：轮数/并行/ME/直接材料。</summary>
/// <param name="Runs">轮数；缺省语义为 1（&lt; 1 一律按 1 计，与 v1 <c>runs or 1</c> 一致）。</param>
/// <param name="Parallels">并行产线数；&lt; 1 一律按 1 计。</param>
/// <param name="MeLevel">材料效率等级；由公式层夹到 0–10。</param>
/// <param name="ChildLevel">子项层级；只有 0（母项）参与需求聚合。</param>
/// <param name="Materials">该母项的直接材料配方；<c>null</c> 等同「查不到蓝图」，跳过该母项。</param>
/// <remarks>
/// 数据库读取（查蓝图、取材料）由调用方完成后再传进来：v1 <c>parent_needs</c> 里
/// <c>_find_blueprint_for_product</c> / <c>_get_materials</c> 两处 SQL 不在本层。
/// 无副作用。
/// </remarks>
public sealed record ParentNeedInput(
    int Runs,
    int Parallels,
    int MeLevel,
    int ChildLevel,
    IReadOnlyList<ParentNeedMaterial>? Materials);

/// <summary>
/// 生产计划拆解的纯计算：叶子判定、级联删除集、组件删除集、组内聚合、母项直接材料需求。
/// </summary>
/// <remarks>
/// <para>
/// 移植自 v1 <c>services/plan_decompose.py</c>，**只移植不依赖数据库/Qt 的部分**。
/// v1 的 <c>decompose_plan</c> / <c>best_inventory_blueprint</c> / <c>_existing_parallels</c>
/// 都直接执行 SQL，留在上层实现，本类不持连接、不读文件。
/// </para>
/// <para>
/// 入参由 dict 改为 record：v1 靠 <c>.get()</c> + <c>or</c> 容忍缺字段，C# 侧改成
/// 「字段显式声明 + 缺省值在构造处收敛」，缺字段从运行期静默兜底变成编译期报错。
/// </para>
/// <para>本类所有成员都是纯函数：不修改入参、无 IO、无隐藏状态。</para>
/// </remarks>
public static class PlanDecomposition
{
    /// <summary>该计划是否为叶子产线（组内没有更深的子项）。</summary>
    /// <param name="plan">待判定的计划行。</param>
    /// <param name="allPlans">用于比较的全量计划行；**必须传全量**，传筛选过的子集会误判。</param>
    /// <returns><c>true</c> = 叶子（组内无更深子项）；否则 <c>false</c>。</returns>
    /// <remarks>
    /// <para>
    /// 母项拆解后，母项的直接材料就是子项（自制件），不应再计入待采购；只有叶子产线的
    /// 原材料才需要采购。所以「叶子」是采购口径的判定，不是树的拓扑判定。
    /// </para>
    /// <para>
    /// 判定规则：组号为 0（不属于任何组）→ 叶子；否则组内存在 <see cref="PlanSnapshot.ChildLevel"/>
    /// 更大的行 → 非叶子。空组、组内只有自己一行、自己根本不在 <paramref name="allPlans"/> 里
    /// 三种情况都判为叶子，与 v1 的 <c>not any(...)</c> 一致。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static bool IsLeafPlan(PlanSnapshot plan, IEnumerable<PlanSnapshot> allPlans)
    {
        ArgumentNullException.ThrowIfNull(allPlans);

        var groupId = plan.GroupId;
        if (groupId == 0)
        {
            return true;
        }

        var level = plan.ChildLevel;
        foreach (var other in allPlans)
        {
            if (other.GroupId == groupId && other.ChildLevel > level)
            {
                return false;
            }
        }

        return true;
    }

    /// <summary>删除指定计划时，同组内被连带删除的更子项计划 id（含传递层级）。</summary>
    /// <param name="plans">全量计划行。</param>
    /// <param name="selectedIds">用户选中要删除的计划 id。</param>
    /// <returns>实际要删除的全部计划 id：入参选中集 ∪ 被级联带出的子项。</returns>
    /// <remarks>
    /// <para>
    /// 规则：计划 P 被删 → 同组内 <see cref="PlanSnapshot.ChildLevel"/> 比 P **更深**的子项一并删除
    /// （删母项 sub_level=0 即删该组全部子项）。迭代到不再新增为止，因此删 1 级会连带 2 级……
    /// </para>
    /// <para>
    /// 组号为 0 的行不参与级联：v1 的 <c>if not gid: continue</c> 就是这个意思
    /// —— 组号 0 表示「不属于任何组」，没有可级联的对象，但仍可被显式选中删除。
    /// 入参 <paramref name="selectedIds"/> 原样并入结果（v1 用副本，不改调用方的集合）。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static IReadOnlySet<long> CollectCascadeDeleteIds(
        IEnumerable<PlanSnapshot> plans,
        IEnumerable<long> selectedIds)
    {
        ArgumentNullException.ThrowIfNull(plans);
        ArgumentNullException.ThrowIfNull(selectedIds);

        var planList = plans as IList<PlanSnapshot> ?? new List<PlanSnapshot>(plans);
        var ids = new HashSet<long>(selectedIds);
        var changed = true;
        while (changed)
        {
            changed = false;
            foreach (var plan in planList)
            {
                if (plan.Id == 0 || ids.Contains(plan.Id))
                {
                    continue;
                }

                var groupId = plan.GroupId;
                if (groupId == 0)
                {
                    continue;
                }

                foreach (var selected in planList)
                {
                    if (selected.Id == 0 || !ids.Contains(selected.Id))
                    {
                        continue;
                    }

                    if (selected.GroupId == groupId && selected.ChildLevel < plan.ChildLevel)
                    {
                        ids.Add(plan.Id);
                        changed = true;
                        break;
                    }
                }
            }
        }

        return ids;
    }

    /// <summary>母项拆解要删除的子项 id 集：命中组件类型的合并子项行 + 其同组子孙。</summary>
    /// <param name="rows">全量计划行（母项会被忽略）。</param>
    /// <param name="removedTypeIds">被删掉的组件类型 id；0 与空值会被丢弃。</param>
    /// <returns>需要删除的子项计划 id 集；没有有效组件类型时返回空集。</returns>
    /// <remarks>
    /// <para>
    /// 子项按 <see cref="PlanSnapshot.ProductTypeId"/> **全局**合并：命中类型的所有子项行都作种子
    /// （含跨组共享的行），再在同组内沿 <see cref="PlanSnapshot.ComponentParentTypeId"/> 传递删除子孙。
    /// </para>
    /// <para>
    /// **不按 sub_level 比较**：v1 刻意不用层级做判据，避免兄弟组件因层级差被误连带删除。
    /// 只处理 <see cref="PlanSnapshot.ChildLevel"/> &gt; 0 的子项行，母项永不入集。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static IReadOnlySet<long> CollectRemovedChildIds(
        IEnumerable<PlanSnapshot> rows,
        IEnumerable<int> removedTypeIds)
    {
        ArgumentNullException.ThrowIfNull(rows);
        ArgumentNullException.ThrowIfNull(removedTypeIds);

        // v1: {int(t) for t in removed_type_ids if t} —— 假值（含 0）一并丢弃。
        var removed = new HashSet<int>();
        foreach (var typeId in removedTypeIds)
        {
            if (typeId != 0)
            {
                removed.Add(typeId);
            }
        }

        if (removed.Count == 0)
        {
            return new HashSet<long>();
        }

        // (组号, 父组件类型) -> 子孙行，按出现顺序累积。
        var childrenOf = new Dictionary<(int GroupId, int ParentTypeId), List<PlanSnapshot>>();
        var ids = new HashSet<long>();
        var frontier = new Stack<PlanSnapshot>();

        foreach (var row in rows)
        {
            if (row.ChildLevel <= 0)
            {
                continue;
            }

            if (row.ComponentParentTypeId != 0)
            {
                var key = (row.GroupId, row.ComponentParentTypeId);
                if (!childrenOf.TryGetValue(key, out var list))
                {
                    list = [];
                    childrenOf[key] = list;
                }

                list.Add(row);
            }

            if (removed.Contains(row.ProductTypeId))
            {
                ids.Add(row.Id);
                frontier.Push(row);
            }
        }

        while (frontier.Count > 0)
        {
            var row = frontier.Pop();
            if (!childrenOf.TryGetValue((row.GroupId, row.ProductTypeId), out var descendants))
            {
                continue;
            }

            foreach (var child in descendants)
            {
                if (ids.Add(child.Id))
                {
                    frontier.Push(child);
                }
            }
        }

        return ids;
    }

    /// <summary>跨选中行聚合相关组的母项与子项。</summary>
    /// <param name="allPlans">全量计划行。</param>
    /// <param name="selected">用户选中的计划行。</param>
    /// <returns>
    /// (<c>Parents</c>, <c>Children</c>)：组号取自选中行，按计划 id 去重、按遍历顺序保留。
    /// </returns>
    /// <remarks>
    /// <para>
    /// 组号取自 <paramref name="selected"/>（UI 层已把 DB 的 <c>group_number</c> 映射上来）；
    /// 遍历 <paramref name="allPlans"/> 把同组行按 <see cref="PlanGroupMember.ChildLevel"/> == 0
    /// 分入母项 / 子项，再把选中行里的游离母项并入母项
    /// （覆盖「选了游离母项但组号未落库、不在 allPlans 里」的情形）。
    /// </para>
    /// <para>
    /// 去重键是 <see cref="PlanGroupMember.Id"/>：与 v1 一致，**同 id 只保留先出现的那一行**。
    /// v1 对缺 id 的 dict 退化为对象身份去重，这在值类型 record 上无法等价表达，
    /// 因此要求调用方传入真实非 0 主键。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static (IReadOnlyList<PlanGroupMember> Parents, IReadOnlyList<PlanGroupMember> Children) CollectGroupMembers(
        IEnumerable<PlanGroupMember> allPlans,
        IEnumerable<PlanGroupMember> selected)
    {
        ArgumentNullException.ThrowIfNull(allPlans);
        ArgumentNullException.ThrowIfNull(selected);

        var selectedList = selected as IList<PlanGroupMember> ?? new List<PlanGroupMember>(selected);

        var groupIds = new HashSet<int>();
        foreach (var plan in selectedList)
        {
            if (plan.GroupId != 0)
            {
                groupIds.Add(plan.GroupId);
            }
        }

        var parents = new List<PlanGroupMember>();
        var children = new List<PlanGroupMember>();
        var seenParent = new HashSet<long>();
        var seenChild = new HashSet<long>();

        foreach (var plan in allPlans)
        {
            if (plan.GroupId == 0 || !groupIds.Contains(plan.GroupId))
            {
                continue;
            }

            if (plan.ChildLevel == 0)
            {
                if (seenParent.Add(plan.Id))
                {
                    parents.Add(plan);
                }
            }
            else if (seenChild.Add(plan.Id))
            {
                children.Add(plan);
            }
        }

        // 选中行中的游离母项并入：组号可能未落库，或因筛选不在 allPlans 里。
        foreach (var plan in selectedList)
        {
            if (plan.ChildLevel == 0 && seenParent.Add(plan.Id))
            {
                parents.Add(plan);
            }
        }

        return (parents, children);
    }

    /// <summary>组内全部母项（<see cref="ParentNeedInput.ChildLevel"/> == 0）对每个直接组件的总需求。</summary>
    /// <param name="groupPlans">组内计划（母项与子项混排即可，子项会被忽略）。</param>
    /// <returns>材料类型 ID → 需要的总量；没有母项或材料时返回空字典。</returns>
    /// <remarks>
    /// <para>
    /// 每个母项的总作业数 = <c>max(runs, 1) × max(parallels, 1)</c>（v1 口径：这里的 0 兜底成 1，
    /// 与 <see cref="PlanAggregation.TotalRuns"/> 的「runs=0 就是 0」不同源，移植时**保持 v1 原样**）。
    /// 每种材料的单母项需求量走
    /// <see cref="ManufacturingFormulas.CalcMaterialForRuns"/>（ME 的单一定义处，
    /// 含「整批取一次整」与「单件材料豁免 ME」），多个母项按材料累加。
    /// </para>
    /// <para>
    /// <see cref="ParentNeedInput.Materials"/> 为 <c>null</c> 或空等同「该母项查不到蓝图」，
    /// v1 在这种情况下 <c>continue</c>，这里同样跳过。
    /// </para>
    /// <para>
    /// 返回值累加用 <c>long</c> 而非 <c>int</c>：v1 的 Python int 无上限，用 int 会在多母项
    /// 累加时静默回绕。总作业数超过 int 上限时夹到 <c>int.MaxValue</c>，
    /// 因为公式层只接受 int 轮数。
    /// </para>
    /// <para>
    /// **与 <see cref="PlanAggregation.TotalRuns"/> 的口径不同，这是有意的。**
    /// v1 里 <c>parent_needs</c> 写 <c>runs or 1</c>（0 兜成 1），
    /// 而 <c>_plan_total_runs</c> 写 <c>runs or 0</c>（0 就是 0，为修「采购 7000 万但界面说已满足」）。
    /// 两处各自服务不同路径，从没被同一个 bug 报告过；统一成任一种都会偏离 v1 的另一处行为。
    /// 因此这里保留 v1 原样，并在两边互相引用，让分歧可见而不是悄悄存在。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static IReadOnlyDictionary<int, long> CollectParentNeeds(IEnumerable<ParentNeedInput> groupPlans)
    {
        ArgumentNullException.ThrowIfNull(groupPlans);

        var needs = new Dictionary<int, long>();
        foreach (var parent in groupPlans)
        {
            if (parent.ChildLevel != 0)
            {
                continue;
            }

            var totalRuns = (long)Math.Max(parent.Runs, 1) * Math.Max(parent.Parallels, 1);
            var runs = (int)Math.Min(totalRuns, int.MaxValue);

            var materials = parent.Materials;
            if (materials is null)
            {
                continue;
            }

            foreach (var material in materials)
            {
                // 显式传 wastefactor=10：v1 调用点写死了这个字面量，且该参数在公式里不参与计算。
                var quantity = (long)ManufacturingFormulas.CalcMaterialForRuns(
                    material.BaseQuantity,
                    parent.MeLevel,
                    runs,
                    1.0,
                    FormulaConstants.DefaultWastefactor);

                needs[material.MaterialTypeId] =
                    needs.TryGetValue(material.MaterialTypeId, out var sum) ? sum + quantity : quantity;
            }
        }

        return needs;
    }
}
