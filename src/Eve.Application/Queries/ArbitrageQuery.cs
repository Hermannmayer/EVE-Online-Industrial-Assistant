namespace Eve.Application.Queries;

/// <summary>一条跨星域套利机会。</summary>
/// <param name="TypeId">物品类型 id。</param>
/// <param name="Name">物品名。</param>
/// <param name="BuyRegionId">买入星域。</param>
/// <param name="SellRegionId">卖出星域。</param>
/// <param name="BuyPrice">买入价（源星域的卖单价 —— 你去买别人的挂单）。</param>
/// <param name="SellPrice">卖出价（目标星域的买单价 —— 别人来买你的）。</param>
/// <param name="ProfitPerUnit">每件毛利。</param>
/// <param name="MarginPercent">毛利率（百分数）。</param>
/// <param name="Volume">可交易量（两侧挂单量的较小值）。</param>
/// <param name="ProfitTotal">总毛利 = 每件毛利 × 可交易量。</param>
public sealed record ArbitrageOpportunity(
    int TypeId,
    string Name,
    int BuyRegionId,
    int SellRegionId,
    double BuyPrice,
    double SellPrice,
    double ProfitPerUnit,
    double MarginPercent,
    long Volume,
    double ProfitTotal);

/// <summary>跨星域套利扫描。</summary>
/// <remarks>
/// <para>
/// 判定逻辑：在 A 星域**买**（吃别人的卖单，付 sell_price），到 B 星域**卖**
/// （卖给别人的买单，得 buy_price）。所以毛利 = B 的 buy_price − A 的 sell_price。
/// </para>
/// <para>
/// **方向搞反是最容易出的错**：用 A 的 sell 与 B 的 sell 比较是「同向比价」，
/// 算出来的「利润」根本拿不到手。这条口径写进接口注释，避免后人改错。
/// </para>
/// <para>
/// **可交易量取两侧挂单量的较小值**：只买得到源星域卖单那么多，也只卖得掉
/// 目标星域买单那么多。取较大值会给出做不到的利润估算。
/// </para>
/// </remarks>
public interface IArbitrageQuery
{
    /// <summary>扫描两个星域之间的套利机会。</summary>
    /// <param name="buyRegionId">买入星域。</param>
    /// <param name="sellRegionId">卖出星域。</param>
    /// <param name="minMarginPercent">最小毛利率（百分数），低于此值不返回。</param>
    /// <param name="limit">最多返回条数。</param>
    /// <returns>按总毛利降序的机会列表。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<ArbitrageOpportunity> Scan(
        int buyRegionId,
        int sellRegionId,
        double minMarginPercent = 5.0,
        int limit = 100);
}
