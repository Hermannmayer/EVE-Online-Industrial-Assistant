namespace Eve.Application.Commands;

/// <summary>一次库存写入的结果。</summary>
/// <param name="Ok">是否成功。</param>
/// <param name="ItemId">受影响的库存行 id（删除时为 0）。</param>
/// <param name="Error">失败原因；成功时为 null。</param>
public sealed record InventoryWriteResult(bool Ok, long ItemId, string? Error)
{
    /// <summary>成功。</summary>
    /// <param name="itemId">库存行 id。</param>
    /// <returns>结果。</returns>
    public static InventoryWriteResult Success(long itemId) => new(true, itemId, null);

    /// <summary>失败。</summary>
    /// <param name="error">原因。</param>
    /// <returns>结果。</returns>
    public static InventoryWriteResult Fail(string error) => new(false, 0, error);
}

/// <summary>库存的手工写路径。</summary>
/// <remarks>
/// <para>
/// **这是 v2 的基础缺口**：此前 <c>IInventoryQuery</c> 只有 `ListAll()`，
/// 用户不能自己录入库存 —— 所有数据只能靠 ESI 同步，而 ESI 只覆盖
/// 角色/军团机库，手工仓库、临时库存、还没同步的角色全都录不进来。
/// </para>
/// <para>
/// 口径照 v1 的 <c>inventory_manager</c>：
/// <list type="bullet">
/// <item><description><b>加物品</b>：同一机库同一物品已存在时**按加权平均更新成本**，
/// 而不是覆盖 —— 用户两次以不同价格买入，平均成本才是真实成本。</description></item>
/// <item><description><b>设数量</b>：绝对值语义（全量同步），数量 ≤ 0 时删行。</description></item>
/// </list>
/// </para>
/// <para>
/// 只写 user 库，每次调用一个显式事务。
/// </para>
/// </remarks>
public interface IInventoryCommand
{
    /// <summary>加物品到机库（按加权平均合并）。</summary>
    /// <param name="hangarId">机库 id。</param>
    /// <param name="typeId">物品类型 id。</param>
    /// <param name="quantity">数量（必须 &gt; 0）。</param>
    /// <param name="costPrice">单位成本，0 表示未提供。</param>
    /// <returns>结果。</returns>
    /// <remarks>副作用：写 user.inventory_items。</remarks>
    InventoryWriteResult AddItem(long hangarId, int typeId, long quantity, double costPrice = 0);

    /// <summary>把某机库里某物品的数量设为指定值。</summary>
    /// <param name="hangarId">机库 id。</param>
    /// <param name="typeId">物品类型 id。</param>
    /// <param name="quantity">目标数量；≤ 0 时删除该行。</param>
    /// <param name="costPrice">传入则覆盖单位成本，null 保留现值。</param>
    /// <returns>结果。</returns>
    /// <remarks>副作用：写 user.inventory_items。</remarks>
    InventoryWriteResult SetQuantity(long hangarId, int typeId, long quantity, double? costPrice = null);

    /// <summary>删除一行库存。</summary>
    /// <param name="itemId">库存行 id。</param>
    /// <returns>结果。</returns>
    /// <remarks>副作用：写 user.inventory_items。</remarks>
    InventoryWriteResult RemoveItem(long itemId);
}
