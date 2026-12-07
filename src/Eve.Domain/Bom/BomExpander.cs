// BOM 递归展开：单一守卫的 DFS，把「查蓝图 → 查材料 → 算材料量 → 环/深度守卫」收敛为唯一来源。
using Eve.Domain.Formulas;

namespace Eve.Domain.Bom;

/// <summary>
/// 蓝图数据访问端口（v1 `domain/bom.py` 的 `BlueprintReader` Protocol）：
/// 领域层只依赖本端口取配方与材料，SQLite 适配由 Infrastructure 层实现。
/// </summary>
/// <remarks>
/// 两个方法的 `activity` 默认值与 v1 Protocol 一致；<see cref="BomExpander.WalkBom"/> 调用时一律不传，
/// 展开只走制造活动。
/// </remarks>
public interface IBlueprintReader
{
    /// <summary>查产出指定物品的蓝图配方（v1 `product`）。</summary>
    /// <param name="productTypeId">产物 type_id。</param>
    /// <param name="activity">活动类型，默认 `"manufacturing"`。</param>
    /// <returns>
    /// `(蓝图 type_id, 单轮产出)`；该产物没有蓝图时返回 `null`。
    /// 单轮产出可以是 0 或负数，由 <see cref="BomExpander.WalkBom"/> 按 1 兜底。
    /// </returns>
    /// <remarks>副作用由实现定义（通常是一次查库）；同一产物挂多张蓝图时取哪一张也由实现决定。</remarks>
    (int BlueprintTypeId, int PerRunOutput)? Product(int productTypeId, string activity = "manufacturing");

    /// <summary>查蓝图每轮所需材料清单（v1 `materials`）。</summary>
    /// <param name="blueprintTypeId">蓝图 type_id。</param>
    /// <param name="activity">活动类型，默认 `"manufacturing"`。</param>
    /// <returns>
    /// `[(材料 type_id, 每轮数量, wastefactor)]`；空列表表示该蓝图没有材料记录。
    /// </returns>
    /// <remarks>返回顺序即递归顺序：<see cref="BomExpander.WalkBom"/> 按此顺序逐个展开，实现不得重排。副作用由实现定义。</remarks>
    IReadOnlyList<(int MaterialTypeId, int Quantity, int Wastefactor)> Materials(int blueprintTypeId, string activity = "manufacturing");
}

/// <summary>环与重复命中的处理方式（v1 `seen_mode` 的两个字符串取值）。</summary>
public enum BomSeenMode
{
    /// <summary>
    /// 路径集（v1 `"path"`）：只记录当前递归路径，下钻 add、回溯 discard，因此只有真环会命中；
    /// 命中时该节点作为叶子产出。取值为 0，`default(BomSeenMode)` 即此模式。
    /// </summary>
    Path = 0,

    /// <summary>
    /// 全局集（v1 `"global"`）：记录所有展开过的节点与无配方的叶子，
    /// 重复命中时整棵子树跳过（既不产出也不递归）。
    /// </summary>
    Global = 1,
}

/// <summary>
/// DFS 遍历的一个节点事件（v1 `BomStep`）。
/// <see cref="Blueprint"/> 为 `null` 表示叶子，三种成因都走这一形态：无配方、环命中、深度封顶。
/// </summary>
/// <param name="TypeId">物品 type_id。</param>
/// <param name="Qty">该节点所需数量：根节点是调用方传入值，子节点是逐层折算后的材料量。</param>
/// <param name="Depth">根为 0，每下钻一层加 1。</param>
/// <param name="Blueprint">
/// `(蓝图 type_id, 单轮产出)`，单轮产出已按「小于 1 按 1」夹过；叶子为 `null`。
/// </param>
/// <param name="Runs">中间产品的作业次数 `ceil(qty / 单轮产出)`；叶子为 0。</param>
public readonly record struct BomStep(
    int TypeId,
    double Qty,
    int Depth,
    (int BlueprintTypeId, int PerRunOutput)? Blueprint,
    int Runs);

/// <summary>
/// BOM 递归展开的唯一实现（v1 `domain/bom.py::walk_bom`）：树、扁平材料总表、溢出清单等
/// 不同投影共用这一次遍历，不各自重写递归。
/// </summary>
public static class BomExpander
{
    /// <summary>
    /// 按前序 DFS 展开 BOM，逐个产出节点事件（v1 `walk_bom`）。
    /// </summary>
    /// <param name="reader">蓝图数据访问端口；每个展开节点各调用 1 次 <see cref="IBlueprintReader.Product"/> 与 1 次 <see cref="IBlueprintReader.Materials"/>。</param>
    /// <param name="rootTypeId">根物品 type_id。</param>
    /// <param name="quantity">根物品所需数量，原样作为根节点的 <see cref="BomStep.Qty"/> 产出，不参与折算。</param>
    /// <param name="meLevel">材料效率等级，逐层套用到子材料量；v1 只有一个全局 ME，不按蓝图分别取值。</param>
    /// <param name="maxDepth">
    /// 深度上限：`depth &gt; maxDepth` 的节点不再展开，直接作为叶子产出；`depth == maxDepth` 的节点仍会展开。
    /// </param>
    /// <param name="seenMode">环与重复命中的处理方式。</param>
    /// <returns>惰性序列：根节点最先，随后按材料清单顺序深度优先展开。</returns>
    /// <remarks>
    /// 口径（与 v1 逐条一致）：
    /// <list type="number">
    /// <item><description>
    /// 顺序是**前序**：父节点先产出，再按 <see cref="IBlueprintReader.Materials"/> 的返回顺序递归，
    /// 因此中间产品出现在其材料之前。
    /// </description></item>
    /// <item><description>
    /// 守卫顺序是「深度 → 环/重复 → 查配方」：深度封顶与环命中的节点**不查配方**，
    /// 产出的 <see cref="BomStep.Blueprint"/> 恒为 `null`、<see cref="BomStep.Runs"/> 恒为 0。
    /// </description></item>
    /// <item><description>
    /// 子材料量 = <c>ceil(每轮数量 × 作业次数 × (100 − ME) / 100)</c>，
    /// 作业次数 = <c>ceil(qty / 单轮产出)</c>，单轮产出小于 1 时按 1 计；
    /// `wastefactor` 为 0 时按 10 兜底（v1 的 `wastefactor or DEFAULT_WASTE`，
    /// 该参数在 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/> 里不参与计算）。
    /// </description></item>
    /// <item><description>
    /// <see cref="BomSeenMode.Path"/> 下 `seen` 只含当前路径，回溯即移除，同一中间产品在不同分支会被各展开一次；
    /// <see cref="BomSeenMode.Global"/> 下无配方的叶子也会入集，同一叶子第二次出现时整条跳过。
    /// </description></item>
    /// <item><description>
    /// 有配方但材料清单为空的节点，仍产出带 <see cref="BomStep.Blueprint"/> 的中间产品事件
    /// （v1 不把它改判为叶子）。
    /// </description></item>
    /// <item><description>
    /// <see cref="BomStep.Runs"/> 是 `int`：`qty / 单轮产出` 超出 int 范围或为 NaN 时，
    /// v1 的 Python int 结果无法表示，本移植沿用直接转换，不加额外守卫。
    /// </description></item>
    /// </list>
    /// 惰性：调用本方法不会触碰 <paramref name="reader"/>，首次枚举才开始遍历；副作用只来自 <paramref name="reader"/> 实现。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="reader"/> 为 null（v1 会在首次取数时抛 AttributeError）。</exception>
    public static IEnumerable<BomStep> WalkBom(
        IBlueprintReader reader,
        int rootTypeId,
        double quantity,
        int meLevel = 0,
        int maxDepth = 5,
        BomSeenMode seenMode = BomSeenMode.Path)
    {
        ArgumentNullException.ThrowIfNull(reader);

        var seen = new HashSet<int>();
        return Walk(rootTypeId, quantity, 0);

        IEnumerable<BomStep> Walk(int typeId, double qty, int depth)
        {
            if (depth > maxDepth)
            {
                yield return new BomStep(typeId, qty, depth, null, 0);
                yield break;
            }

            if (seen.Contains(typeId))
            {
                if (seenMode == BomSeenMode.Path)
                {
                    yield return new BomStep(typeId, qty, depth, null, 0);
                }

                yield break;
            }

            var product = reader.Product(typeId);
            if (product is null)
            {
                if (seenMode == BomSeenMode.Global)
                {
                    seen.Add(typeId);
                }

                yield return new BomStep(typeId, qty, depth, null, 0);
                yield break;
            }

            var blueprintTypeId = product.Value.BlueprintTypeId;
            var perRunOutput = product.Value.PerRunOutput < 1 ? 1 : product.Value.PerRunOutput;
            var runs = (int)Math.Ceiling(qty / perRunOutput);

            seen.Add(typeId);
            yield return new BomStep(typeId, qty, depth, (blueprintTypeId, perRunOutput), runs);

            foreach (var (materialTypeId, quantityPerRun, wastefactor) in reader.Materials(blueprintTypeId))
            {
                var childQty = ManufacturingFormulas.CalcMaterialForRuns(
                    quantityPerRun,
                    meLevel: meLevel,
                    runs: runs,
                    wastefactor: wastefactor == 0 ? FormulaConstants.DefaultWastefactor : wastefactor);

                foreach (var step in Walk(materialTypeId, childQty, depth + 1))
                {
                    yield return step;
                }
            }

            if (seenMode == BomSeenMode.Path)
            {
                seen.Remove(typeId);
            }
        }
    }
}
