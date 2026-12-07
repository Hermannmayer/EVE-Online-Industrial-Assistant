using Eve.Domain.Market;

namespace Eve.Application.Queries;

/// <summary>物品的市场快照与卖价可信度，用于库存页的「按卖单总价值 / 估值可信」两列。</summary>
/// <param name="TypeId">物品类型 ID。</param>
/// <param name="Snapshot">订单簿快照（卖/买价与两侧挂单量）。</param>
/// <param name="SellPriceReliable">卖价三态可信度：null 无卖价、false 立不住、true 可信。</param>
public readonly record struct MarketValuation(
    int TypeId,
    MarketSnapshot Snapshot,
    bool? SellPriceReliable);

/// <summary>批量取市场估值的查询，用于库存页的「按卖单总价值 / 估值可信」两列。</summary>
public interface IMarketValuationQuery
{
    /// <summary>批量取估值。</summary>
    /// <param name="typeIds">要取估值的物品类型 id。</param>
    /// <param name="regionId">枢纽区域 id。</param>
    /// <returns>物品 id → 估值；库里没有该物品的行不会出现在结果里。</returns>
    /// <remarks>
    /// 可信度由 <see cref="MarketDepth.SellPriceReliable"/> 判定，**不在调用方另写一份**。
    /// 纯查询，无副作用。
    /// </remarks>
    IReadOnlyDictionary<int, MarketValuation> GetValuations(
        IEnumerable<int> typeIds,
        int regionId);
}
