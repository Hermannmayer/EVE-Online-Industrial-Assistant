namespace Eve.Domain.Planning;

/// <summary>库存行在「规划占用 / 缺口 / 占用资金 / 估值可信」四列上的派生值。</summary>
/// <remarks>
/// 这些是纯函数，展示、排序、染色共用同一套口径 —— v1 就是把它们单独抽出来的，
/// 避免表格模型与导出各写一份。
/// </remarks>
public static class InventoryDerived
{
    /// <summary>缺口 = max(0, 规划占用 − 库存数量)。</summary>
    /// <param name="plannedUsage">规划占用（待启动计划预留的量）。</param>
    /// <param name="quantity">库存数量。</param>
    /// <returns>缺口；库存足够时为 0。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static long Gap(long plannedUsage, long quantity)
        => Math.Max(0, plannedUsage - quantity);

    /// <summary>占用资金 = 单个成本记录 × 库存数量。</summary>
    /// <param name="costPrice">单个成本记录；缺失为 null。</param>
    /// <param name="quantity">库存数量。</param>
    /// <returns>占用资金；成本价缺失或为 0 时返回 0。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static double LockedIsk(double? costPrice, long quantity)
        => (costPrice ?? 0) * quantity;

    /// <summary>「估值可信」列的显示串。</summary>
    /// <param name="priceCredible">卖价可信度三态：null 无价、false 不可信、true 可信。</param>
    /// <returns>无价「-」、不可信「⚠ 市价不可信」、可信「可」。</returns>
    /// <remarks>
    /// 警示语**不带「卖单」二字**：判据里「没有买盘」与「卖侧太薄」是同一档，
    /// 写成「卖单离群」会把前者描述错（v1 实测全市场 1,531 行属「无买盘」那支）。
    /// 纯函数，无副作用。
    /// </remarks>
    public static string PriceCredibleText(bool? priceCredible) => priceCredible switch
    {
        null => "-",
        true => "可",
        false => "⚠ 市价不可信",
    };

    /// <summary>卖价不可信时给用户看的完整说明，两处表格共用同一句话。</summary>
    /// <remarks>
    /// 判据有两个成因（见 <see cref="Eve.Domain.Market.MarketDepth.SellPriceReliable"/>）：
    /// 卖侧盘口太薄、或根本没有买盘。文案必须同时覆盖两者 ——
    /// 只写「卖侧挂单量极小」会把「无买盘」那类说错。
    /// </remarks>
    public const string PriceUnreliableTip =
        "该物品的市场深度立不住价：卖侧挂单量极小（或根本没有买盘），" +
        "「最低卖单价」不代表能卖到的价；本行按卖单价的估值已不计入总额。";
}
