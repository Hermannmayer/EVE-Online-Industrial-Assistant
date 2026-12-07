// v1 `services/bom_expander.py::_expand` 的纯计算移植：给定「取配方」的端口，递归展开材料树。
// 数据库查询与行情查询都留在端口后面；本文件只做数量折算、层级守卫与成本汇总。
using Eve.Domain.Formulas;

namespace Eve.Domain.Planning;

/// <summary>
/// 一条制造配方 —— v1 里由 `_find_blueprint_for_product`（取蓝图与单轮产出）与
/// `_get_materials`（取每轮材料）两次查询拼成，移植后合成一个值。
/// </summary>
/// <param name="BlueprintTypeId">蓝图 type_id，原样写进 <see cref="BomNode.BlueprintTypeId"/>(唯一例外见 <see cref="BomTree.Expand"/> 的守卫说明)。</param>
/// <param name="OutputQuantity">
/// 单轮产出数量。为 0 时按 1 计（v1 `output_qty or 1` 的 Python 真值语义）；
/// **负数原样保留**，本层不擅自修正 —— 正常数据不会有负产出，这里不学
/// <see cref="Eve.Domain.Bom.BomExpander"/> 的「小于 1 一律按 1」，避免把两个口径混成一个。
/// </param>
/// <param name="Materials">
/// 每轮材料清单 `(材料 type_id, 每轮基础量)`。顺序即子节点顺序，实现不得重排。
/// **空清单不等于没有配方**：v1 会把「有蓝图但无材料记录」的节点降级为叶子，同时保留蓝图 id。
/// </param>
public sealed record BomRecipe(
    int BlueprintTypeId,
    int OutputQuantity,
    IReadOnlyList<(int TypeId, int QuantityPerRun)> Materials);

/// <summary>
/// 配方来源端口 —— v1 `_find_blueprint_for_product` + `_get_materials` 两次查库的领域化抽象。
/// </summary>
/// <remarks>
/// 实现方负责 SQL、蓝图选择（同一产物可能挂多张蓝图，v1 交给 `blueprint_reader` 统一裁决）与缓存；
/// 展开层只负责递归与算术。纯展开不拥有本端口。
/// </remarks>
public interface IRecipeSource
{
    /// <summary>查产出指定物品的制造配方。</summary>
    /// <param name="productTypeId">产物 type_id。</param>
    /// <returns>该产物没有可制造蓝图时返回 <see langword="null"/>；有蓝图但没材料时返回材料为空的配方。</returns>
    /// <remarks>副作用由实现定义（通常是一次只读查库）；同一产物挂多张蓝图时取哪一张也由实现决定。</remarks>
    BomRecipe? FindManufacturingRecipe(int productTypeId);
}

/// <summary>BOM 树节点 —— 描述一个材料/中间产品的层级信息（v1 `BomNode` 数据类）。</summary>
/// <param name="TypeId">物品 type_id。</param>
/// <param name="Name">物品名称，由调用方传入的名称解析器提供。</param>
/// <param name="Quantity">所需数量：根节点是调用方传入值，子节点是逐层折算后的材料量（已含 ME 与整批取整）。</param>
/// <param name="BaseQuantity">
/// 蓝图里的原始数量：中间产品是**单轮产出**，无法制造（或守卫拦下）的叶子是 0，
/// 「有蓝图但没材料」的叶子保留单轮产出。
/// </param>
/// <param name="IsIntermediate">
/// 是否「查到配方且有材料、因而递归展开了子节点」。
/// **不能用它判断叶子**：v1 里「有蓝图但无材料记录」的节点 `IsIntermediate=false` 且 `BlueprintTypeId` 非空，
/// 只有 `IsIntermediate=true` 的节点才一定有子节点。叶子请用 <see cref="Children"/> 或 <see cref="BomTree.Leaves"/> 判断。
/// </param>
/// <param name="Depth">当前递归深度，根为 0，每下钻一层加 1。</param>
/// <param name="UnitPrice">单价（行情端口给不出来时是 0）。缓存复用的叶子沿用首次查到的单价。</param>
/// <param name="Subtotal">
/// 该节点的小计：叶子 = 单价 × 需求量（四舍五入到 2 位），中间产品 = 所有子节点小计之和（同样舍到 2 位）。
/// 因此根节点的 <see cref="Subtotal"/> 就是整棵树的材料总成本。
/// </param>
/// <param name="BlueprintTypeId">
/// 命中的蓝图 type_id；无配方、环命中、深度封顶三种叶子为 <see langword="null"/>。
/// </param>
public sealed record BomNode(
    int TypeId,
    string Name,
    double Quantity,
    int BaseQuantity,
    bool IsIntermediate,
    int Depth,
    double UnitPrice,
    double Subtotal,
    int? BlueprintTypeId)
{
    /// <summary>
    /// 子节点，顺序与 <see cref="BomRecipe.Materials"/> 一致；为空表示叶子。
    /// 只有递归展开成功的中间产品会赋值（v1 的 `children=children`），其余形态保持空列表。
    /// </summary>
    public IReadOnlyList<BomNode> Children { get; init; } = Array.Empty<BomNode>();
}

/// <summary>
/// BOM 树递归展开 —— v1 `services/bom_expander.py::_expand` 的纯计算部分。
/// </summary>
/// <remarks>
/// <para>
/// **终止条件（四种，逐条对齐 v1 的守卫顺序）**：
/// <list type="number">
/// <item><description>`depth &gt; maxDepth`：深度封顶，不再查配方，产出叶子。</description></item>
/// <item><description>本物品在**当前递归路径**上已出现过（环）：产出叶子，不再查配方。</description></item>
/// <item><description>查不到配方：产出叶子（可直接购买的原材料）。</description></item>
/// <item><description>配方材料清单为空：产出叶子，但**保留蓝图 id 与单轮产出**。</description></item>
/// </list>
/// 注意守卫顺序：前两条在**查配方之前**判定，所以封顶/环命中的节点不会访问 <see cref="IRecipeSource"/>；
/// 名称与单价则在这两条之前就解析了（v1 也是先取名取价再判守卫）。
/// </para>
/// <para>
/// **ME（材料效率）**：全树共用调用方传入的一个 <paramref name="meLevel"/>，逐层原样下传 ——
/// v1 就是这样（注释写明「后续可扩展为每个子蓝图独立 ME」），本移植不自行扩展。
/// 折算完全交给 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/> 的单一定义处，本文件不重写公式：
/// 子材料量 = `ceil(每轮基础量 × 作业次数 × (100 − ME) / 100)`，`ME` 在那里夹到 0–10，
/// 「每轮基础量 ≤ 1」的单件料豁免 ME（按 `基础量 × 作业次数` 计）。结构减免在本层固定为 1.0（v1 也未传）。
/// </para>
/// <para>
/// **数量逐层相乘**：作业次数 `runs = ceil(上层需求量 ÷ 单轮产出)`（单轮产出为 0 按 1 计），
/// 再乘每轮基础量得到子层需求量，如此递归。**整批只取一次整**，不是逐轮取整再乘。
/// </para>
/// <para>
/// **环的防法**：`seen` 是**路径集**而不是全局已访问集 —— 下钻前 add，本节点子节点全部展开完就 discard，
/// 所以只有真环会被拦住；同一个中间产品出现在不同分支时会被各展开一次（v1 同此语义）。
/// `cache` 是**跨分支**的，但只复用「叶子」（`IsIntermediate=false`）且只在 `depth &gt; 0` 时复用，
/// 复用时会按本次需求量重算小计；展开过的中间产品即使进了 cache 也不会被读出来用。
/// </para>
/// <para>
/// 成本汇总：中间产品的小计 = 子节点小计之和，叶子的小计 = 单价 × 需求量；两者都四舍五入到 2 位小数。
/// 舍入走 <see cref="Rounding.ToDecimals"/> 并显式指定 <see cref="MidpointRounding.ToEven"/>，
/// 与 v1 的 Python `round()` 同为银行家舍入（v1 对拍曾因「四舍五入远离零」差过一笔，见项目卡 F29）。
/// </para>
/// </remarks>
public static class BomTree
{
    /// <summary>默认最大递归深度，与 v1 `expand_bom(max_depth=5)` 一致。</summary>
    public const int DefaultMaxDepth = 5;

    /// <summary>递归展开 BOM，返回根节点（子节点挂在 <see cref="BomNode.Children"/> 上）。</summary>
    /// <param name="recipes">配方来源端口。</param>
    /// <param name="rootTypeId">根产物 type_id。</param>
    /// <param name="quantity">
    /// 根产物所需数量，原样使用（v1 `float(quantity)` 不做夹取）。
    /// 只影响根节点的 <see cref="BomNode.Quantity"/> 与作业次数，不会向下重复相乘。
    /// </param>
    /// <param name="meLevel">材料效率等级（0–10），整棵树共用；越界值由公式层夹取，本层不校验。</param>
    /// <param name="maxDepth">
    /// 最大递归深度：`depth &gt; maxDepth` 才停止，因此 `depth == maxDepth` 的节点仍会展开一层。
    /// </param>
    /// <param name="resolveName">物品名称解析器；v1 委托给 `name_resolver`。</param>
    /// <param name="resolveUnitPrice">单价解析器；返回 <see langword="null"/> 表示查不到价格，按 0 计（v1 `... or 0.0`）。</param>
    /// <returns>BOM 树根节点；任何一路都返回节点，不会返回 <see langword="null"/>。</returns>
    /// <remarks>
    /// <para>
    /// 副作用：只来自四个端口 —— 每访问一个节点各调用一次 <paramref name="resolveName"/> 与
    /// <paramref name="resolveUnitPrice"/>，需要下钻时再调用一次 <see cref="IRecipeSource.FindManufacturingRecipe"/>。
    /// 展开顺序是**先序**：先针对本节点取名取价，再按材料清单顺序深度优先递归。
    /// </para>
    /// <para>
    /// 未做守护的继承差异：`runs` 是 `int`，当需求量或单轮产出异常（NaN、负数、超出 int 范围）时，
    /// v1 的 Python 大整数结果在 C# 无法表示，本移植沿用直接强转、不额外守卫 —— 正常 SDE 数据不会触发。
    /// </para>
    /// </remarks>
    /// <exception cref="ArgumentNullException">
    /// <paramref name="recipes"/>、<paramref name="resolveName"/> 或 <paramref name="resolveUnitPrice"/> 为 null。
    /// </exception>
    public static BomNode Expand(
        IRecipeSource recipes,
        int rootTypeId,
        double quantity,
        int meLevel = 0,
        int maxDepth = DefaultMaxDepth,
        Func<int, string>? resolveName = null,
        Func<int, double?>? resolveUnitPrice = null)
    {
        ArgumentNullException.ThrowIfNull(recipes);

        Func<int, string> nameOf = resolveName ?? new Func<int, string>(DefaultResolveName);
        Func<int, double?> priceOf = resolveUnitPrice ?? new Func<int, double?>(DefaultResolveUnitPrice);

        var seen = new HashSet<int>();
        var cache = new Dictionary<int, BomNode>();

        return Grow(rootTypeId, quantity, depth: 0);

        BomNode Grow(int typeId, double neededQty, int depth)
        {
            // v1 先取名取价，再判守卫 —— 封顶/环命中的节点也会调用这两个端口。
            var name = nameOf(typeId);
            var unitPrice = priceOf(typeId) ?? 0.0;

            // 守卫 1 + 2：深度封顶 / 当前路径上出现过（真环）→ 叶子，不查配方。
            if (depth > maxDepth || seen.Contains(typeId))
            {
                return new BomNode(
                    TypeId: typeId,
                    Name: name,
                    Quantity: neededQty,
                    BaseQuantity: 0,
                    IsIntermediate: false,
                    Depth: depth,
                    UnitPrice: unitPrice,
                    Subtotal: Round2(unitPrice * neededQty),
                    BlueprintTypeId: null);
            }

            // 缓存复用：只复用叶子，且根节点（depth 0）不参与；数量按本次需求重算。
            if (depth > 0 && cache.TryGetValue(typeId, out var cached) && !cached.IsIntermediate)
            {
                return new BomNode(
                    TypeId: typeId,
                    Name: cached.Name,
                    Quantity: neededQty,
                    BaseQuantity: cached.BaseQuantity,
                    IsIntermediate: false,
                    Depth: depth,
                    UnitPrice: cached.UnitPrice,
                    Subtotal: Round2(cached.UnitPrice * neededQty),
                    BlueprintTypeId: null);
            }

            var recipe = recipes.FindManufacturingRecipe(typeId);

            // 守卫 3：查不到配方 → 叶子（可直接购买的原材料）。
            if (recipe is null)
            {
                var leaf = new BomNode(
                    TypeId: typeId,
                    Name: name,
                    Quantity: neededQty,
                    BaseQuantity: 0,
                    IsIntermediate: false,
                    Depth: depth,
                    UnitPrice: unitPrice,
                    Subtotal: Round2(unitPrice * neededQty),
                    BlueprintTypeId: null);

                cache[typeId] = leaf;
                return leaf;
            }

            // v1 `output_qty or 1`：只把 0 兜成 1，负数原样保留。
            var outputQty = recipe.OutputQuantity == 0 ? 1 : recipe.OutputQuantity;
            var runs = (int)Math.Ceiling(neededQty / outputQty);

            // 守卫 4：有蓝图但没材料记录 → 降级为叶子，但保留蓝图 id 与单轮产出。
            if (recipe.Materials.Count == 0)
            {
                var degraded = new BomNode(
                    TypeId: typeId,
                    Name: name,
                    Quantity: neededQty,
                    BaseQuantity: outputQty,
                    IsIntermediate: false,
                    Depth: depth,
                    UnitPrice: unitPrice,
                    Subtotal: Round2(unitPrice * neededQty),
                    BlueprintTypeId: recipe.BlueprintTypeId);

                cache[typeId] = degraded;
                return degraded;
            }

            // 标记当前路径，防止环。
            seen.Add(typeId);

            var children = new List<BomNode>(recipe.Materials.Count);
            foreach (var (materialTypeId, quantityPerRun) in recipe.Materials)
            {
                var childQty = ManufacturingFormulas.CalcMaterialForRuns(
                    quantityPerRun,
                    meLevel: meLevel,
                    runs: runs,
                    wastefactor: FormulaConstants.DefaultWastefactor);

                children.Add(Grow(materialTypeId, childQty, depth + 1));
            }

            // 回溯即移除：同一中间产品在不同分支会被各展开一次。
            seen.Remove(typeId);

            var totalCost = 0.0;
            foreach (var child in children)
            {
                totalCost += child.Subtotal;
            }

            var node = new BomNode(
                TypeId: typeId,
                Name: name,
                Quantity: neededQty,
                BaseQuantity: outputQty,
                IsIntermediate: true,
                Depth: depth,
                UnitPrice: unitPrice,
                Subtotal: Round2(totalCost),
                BlueprintTypeId: recipe.BlueprintTypeId)
            {
                Children = children,
            };

            cache[typeId] = node;
            return node;
        }
    }

    /// <summary>整棵树的材料总成本 —— 就是根节点的小计（v1 返回字典的 `full_cost`）。</summary>
    /// <param name="root">展开结果根节点。</param>
    /// <returns>总成本；负数没有特殊含义，原样返回。</returns>
    /// <remarks>纯函数，无副作用。只需 <see cref="BomNode.Subtotal"/>，不遍历。</remarks>
    public static double FullCost(BomNode root)
    {
        ArgumentNullException.ThrowIfNull(root);
        return root.Subtotal;
    }

    /// <summary>按先序（父在子前）枚举整棵树。</summary>
    /// <param name="root">展开结果根节点。</param>
    /// <returns>惰性序列，根节点最先。</returns>
    /// <remarks>纯函数，无副作用；只读节点，不改树。</remarks>
    public static IEnumerable<BomNode> PreOrder(BomNode root)
    {
        ArgumentNullException.ThrowIfNull(root);
        return Walk(root);

        static IEnumerable<BomNode> Walk(BomNode node)
        {
            yield return node;

            foreach (var child in node.Children)
            {
                foreach (var descendant in Walk(child))
                {
                    yield return descendant;
                }
            }
        }
    }

    /// <summary>枚举叶子（可直接采购的原材料，即没有子节点的节点）。</summary>
    /// <param name="root">展开结果根节点。</param>
    /// <returns>先序的叶子序列；根节点无子节点时它就自己一个。</returns>
    /// <remarks>纯函数，无副作用。对应 v1 返回字典里 `raw_materials` 的节点来源。</remarks>
    public static IEnumerable<BomNode> Leaves(BomNode root)
        => PreOrder(root).Where(node => node.Children.Count == 0);

    /// <summary>只看叶子的成本合计（v1 返回字典的 `leaf_only_cost`）。</summary>
    /// <param name="root">展开结果根节点。</param>
    /// <returns>所有叶子小计之和；差额即「自制中间产品」的自报成本。</returns>
    /// <remarks>纯函数，无副作用。v1 的展开字典组装在 DB 包装层，本方法只保留其算术定义。</remarks>
    public static double LeafOnlyCost(BomNode root)
    {
        var total = 0.0;
        foreach (var leaf in Leaves(root))
        {
            total += leaf.Subtotal;
        }

        return total;
    }

    /// <summary>默认名称解析：未注入解析器时退回占位名，不抛异常（v1 由 `name_resolver` 兜底）。</summary>
    private static string DefaultResolveName(int typeId)
        => typeId.ToString(System.Globalization.CultureInfo.InvariantCulture);

    /// <summary>默认单价解析：未注入行情时统一返回 <see langword="null"/>（按 0 计）。</summary>
    private static double? DefaultResolveUnitPrice(int typeId)
    {
        _ = typeId;
        return null;
    }

    /// <summary>
    /// 保留 2 位小数，**必须用银行家舍入**：v1 的 Python `round()` 就是舍入到偶数，
    /// 用 AwayFromZero 会在中点值上差一笔（0.125 → 0.12 vs 0.13）。
    /// </summary>
    private static double Round2(double value)
        => (double)Rounding.ToDecimals((decimal)value, 2, MidpointRounding.ToEven);
}

